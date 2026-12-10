"""Terminal interaktif (PTY) untuk HKA Host. Dipasang oleh hka_host.attach().

Transport: HTTP streaming (NDJSON) untuk output + POST untuk input/resize/tutup.
Tanpa WebSocket dan tanpa dependensi baru; jalan di Flask threaded/gthread.

Keamanan:
- Hanya admin (auth milik hka_host), sesi terikat ke uid pemilik, id sesi acak 128 bit.
- Shell berjalan di dalam bwrap (hanya workspace pengguna yang terlihat).
- Tanpa bwrap, shell HANYA jalan bila pemilik server set HKA_TERM_UNSAFE=1
  (shell memakai hak akses proses server, tanpa isolasi antar pengguna).
- Batas: sesi per pengguna, sesi total, memori, jumlah proses, idle, umur sesi.
"""
import base64
import errno
import fcntl
import json
import os
import secrets
import select
import shutil
import struct
import sys
import termios
import threading
import time
import signal
import subprocess

from flask import Response, jsonify, request

import hka_host as H

MAXU = H._i('HKA_TERM_MAX', 3)
MAXA = H._i('HKA_TERM_MAX_ALL', 8)
IDLE = H._i('HKA_TERM_IDLE_MIN', 30) * 60
LIFE = H._i('HKA_TERM_LIFE_H', 12) * 3600
MEM = H._i('HKA_TERM_MEM_MB', 384) * H.MB
PROCS = H._i('HKA_TERM_PROCS', 64)
RING = 262144
UNSAFE = H.E('HKA_TERM_UNSAFE') == '1'

LAUNCH = 'import os,fcntl,termios,sys\nos.setsid()\nfcntl.ioctl(0,termios.TIOCSCTTY,0)\nos.execvp(sys.argv[1],sys.argv[1:])'
PS1 = '\\[\\e[32m\\]\\w\\[\\e[0m\\] \\$ '
PCMD = "alias ls='ls --color=auto' grep='grep --color=auto' ll='ls -la --color=auto' 2>/dev/null"

_S = {}
_L = threading.Lock()
_R = {'t': None}


class Sess:
    def __init__(s, uid, sid, p, fd, cwd):
        s.uid, s.sid, s.p, s.pid, s.fd, s.cwd = uid, sid, p, p.pid, fd, cwd
        s.buf, s.base = bytearray(), 0
        s.cv = threading.Condition()
        s.fdl = threading.Lock()
        s.t0 = s.last = time.time()
        s.dead, s.code, s.dead_at = False, None, 0
        s.sids = set() if H._iso() == 'bwrap' else {p.pid}
        s.cols = s.rows = 0

    def put(s, b):
        with s.cv:
            s.buf += b
            if len(s.buf) > RING:
                d = len(s.buf) - RING
                del s.buf[:d]
                s.base += d
            s.cv.notify_all()

    def write(s, data):
        t0, v = time.time(), memoryview(data)
        while v:
            with s.fdl:
                if s.fd < 0:
                    return False
                try:
                    n = os.write(s.fd, v)
                    v = v[n:]
                except OSError as ex:
                    if ex.errno not in (errno.EAGAIN, errno.EWOULDBLOCK):
                        return False
            if v:
                if time.time() - t0 > 3:
                    return False
                time.sleep(0.02)
        return True

    def resize(s, cols, rows):
        with s.fdl:
            if s.fd < 0:
                return
            try:
                fcntl.ioctl(s.fd, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))
                s.cols, s.rows = cols, rows
            except OSError:
                pass


def state():
    iso = H._iso()
    if iso == 'bwrap':
        return {'ok': True, 'iso': 'bwrap', 'why': ''}
    if UNSAFE:
        return {'ok': True, 'iso': 'none', 'why': 'Tanpa isolasi (HKA_TERM_UNSAFE=1): shell memakai hak akses proses server dan bisa membaca berkas server dan pengguna lain.'}
    return {'ok': False, 'iso': iso, 'why': 'Terminal penuh butuh isolasi bwrap, tidak tersedia di server ini. Jika server hanya dipakai pemilik tepercaya, set HKA_TERM_UNSAFE=1.'}


def _rd(pid):
    try:
        d = open('/proc/%d/stat' % pid).read()
        f = d[d.rindex(')') + 2:].split()
        return (f[0], int(f[1]), int(f[3]), int(f[21]) * H.PAGE)
    except Exception:
        return None


def _procs(s):
    rows = {}
    for x in os.listdir('/proc'):
        if x.isdigit():
            r = _rd(int(x))
            if r:
                rows[int(x)] = r
    ch = {}
    for pid, r in rows.items():
        ch.setdefault(r[1], []).append(pid)
    keep, st = set(), ([s.pid] if s.pid in rows else [])
    while st:
        p = st.pop()
        if p not in keep:
            keep.add(p)
            st += ch.get(p, [])
    for p in keep:
        if rows[p][2] in keep:
            s.sids.add(rows[p][2])
    me = os.getpid()
    return {p: rows[p] for p, r in rows.items() if p != me and r[0] != 'Z' and (p in keep or (r[2] in s.sids and r[2] > 1))}


def _killtree(s):
    for _ in range(4):
        ms = _procs(s)
        if not ms:
            return
        for p in ms:
            try:
                os.kill(p, signal.SIGKILL)
            except Exception:
                pass
        time.sleep(0.05)


def _finish(s):
    _killtree(s)
    try:
        s.p.wait(timeout=3)
    except Exception:
        pass
    with s.fdl:
        try:
            os.close(s.fd)
        except OSError:
            pass
        s.fd = -1
    with s.cv:
        s.code, s.dead, s.dead_at = s.p.returncode, True, time.time()
        s.cv.notify_all()


def _reader(s):
    try:
        while True:
            if select.select([s.fd], [], [], 0.3)[0]:
                try:
                    b = os.read(s.fd, 65536)
                except OSError as ex:
                    if ex.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                        continue
                    b = b''
                if not b:
                    break
                s.put(b)
            elif s.p.poll() is not None:
                break
    finally:
        _finish(s)


def _close(s, msg=''):
    if msg:
        s.put(('\r\n[hka] %s\r\n' % msg).encode())
    _killtree(s)


def _tick():
    now = time.time()
    with _L:
        ss = list(_S.values())
    for s in ss:
        if s.dead:
            if now - s.dead_at > 60:
                with _L:
                    _S.pop(s.sid, None)
            continue
        if now - s.last > IDLE:
            _close(s, 'sesi ditutup: tidak aktif %d menit' % (IDLE // 60))
        elif now - s.t0 > LIFE:
            _close(s, 'sesi ditutup: melewati batas umur %d jam' % (LIFE // 3600))
        else:
            ms = _procs(s)
            rss = sum(r[3] for r in ms.values())
            if rss > MEM:
                _close(s, 'sesi dihentikan: memori %d MB melewati batas %d MB' % (rss // H.MB, MEM // H.MB))
            elif len(ms) > PROCS:
                _close(s, 'sesi dihentikan: %d proses melewati batas %d' % (len(ms), PROCS))


def _loop():
    while True:
        time.sleep(1)
        try:
            _tick()
        except Exception:
            pass


def kill_all(why='stop'):
    with _L:
        ss = [s for s in _S.values() if not s.dead]
    for s in ss:
        _close(s, 'sesi dihentikan: %s' % why)
    return len(ss)


def _spawn(uid, rel, cols, rows):
    cw = H._safe(uid, rel or 'workspace')
    if not cw or not os.path.isdir(cw):
        cw = H._safe(uid, 'workspace')
    py = shutil.which('python3') or sys.executable
    sh = shutil.which('bash') or shutil.which('sh')
    if not sh:
        raise ValueError('shell tidak ada di server')
    env = H._env_for(uid, cw)
    try:
        import hka_perm
        gc = hka_perm.guard_cmd()
    except Exception:
        gc = ''
    env.update(TERM='xterm-256color', COLORTERM='truecolor', SHELL=sh, HISTFILE='/dev/null', PS1=PS1, PROMPT_COMMAND=PCMD + ('; ' + gc if gc else ''),
               PIP_TARGET=os.path.join(cw, '.pylibs'), PIP_DISABLE_PIP_VERSION_CHECK='1', PIP_NO_CACHE_DIR='1')
    argv = [py, '-c', LAUNCH, sh] + (['--noprofile', '--norc', '-i'] if os.path.basename(sh) == 'bash' else ['-i'])
    a, e = H._wrap(argv, cw, env, True, H._root(uid), tty=True)
    m, sl = os.openpty()
    try:
        fcntl.ioctl(sl, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))
        p = subprocess.Popen(a, cwd=cw, env=e, stdin=sl, stdout=sl, stderr=sl, close_fds=True)
    except Exception:
        os.close(m)
        raise
    finally:
        os.close(sl)
    H._limits(p.pid)
    fcntl.fcntl(m, fcntl.F_SETFL, fcntl.fcntl(m, fcntl.F_GETFL) | os.O_NONBLOCK)
    return p, m, cw


def _info(s):
    return {'sid': s.sid, 'dead': s.dead, 'code': s.code, 'cwd': H._rel(s.uid, s.cwd), 'age': int(time.time() - s.t0)}


def attach(bp, auth, err):
    def own(u, sid):
        s = _S.get(sid)
        return s if s and s.uid == u['id'] else None

    def num(v, lo, hi, d):
        try:
            return max(lo, min(hi, int(v)))
        except Exception:
            return d

    @bp.route('/api/host/pty', methods=['GET'])
    @auth(False, 'ptyl', 120, 60)
    def p_list(u):
        return jsonify(state=state(), sessions=[_info(s) for s in list(_S.values()) if s.uid == u['id']])

    @bp.route('/api/host/pty', methods=['POST'])
    @auth(True, 'ptyo', 10, 60)
    def p_open(u):
        if H._state().get('halted'):
            return err('Hosting dihentikan darurat. Aktifkan lagi: host enable', 409)
        dn = H._pdeny('terminal')
        if dn:
            return err(dn, 403)
        st = state()
        if not st['ok']:
            return err(st['why'], 409)
        if H._udisk(u['id']) > H.LIM['disk'] * H.MB:
            return err('Kuota disk habis', 409)
        d = request.get_json(silent=True) or {}
        cols, rows = num(d.get('cols'), 10, 400, 80), num(d.get('rows'), 3, 200, 24)
        with _L:
            live = [s for s in _S.values() if not s.dead]
            if len([s for s in live if s.uid == u['id']]) >= MAXU:
                return err('Maksimal %d sesi terminal. Tutup salah satu dulu.' % MAXU, 429)
            if len(live) >= MAXA:
                return err('Server sedang penuh (%d sesi terminal). Coba lagi nanti.' % MAXA, 429)
            try:
                p, m, cw = _spawn(u['id'], str(d.get('cwd') or ''), cols, rows)
            except Exception as ex:
                return err('Gagal membuka terminal: %s' % ex, 500)
            s = Sess(u['id'], secrets.token_urlsafe(16), p, m, cw)
            s.cols, s.rows = cols, rows
            _S[s.sid] = s
            if not _R['t']:
                _R['t'] = threading.Thread(target=_loop, daemon=True)
                _R['t'].start()
        threading.Thread(target=_reader, args=(s,), daemon=True).start()
        H._audit(u['id'], 'pty-open', 'iso=%s' % st['iso'])
        return jsonify(sid=s.sid, cwd=H._rel(u['id'], cw), iso=st['iso'])

    @bp.route('/api/host/pty/<sid>/out')
    @auth(False, 'ptyr', 120, 60)
    def p_out(u, sid):
        s = own(u, sid)
        if not s:
            return err('Sesi tidak ada', 404)
        pos = num(request.args.get('from'), 0, 1 << 60, 0)

        def gen():
            nonlocal pos
            while True:
                s.last = time.time()
                chunk, fin = None, False
                with s.cv:
                    if pos < s.base:
                        pos = s.base
                    if pos >= s.base + len(s.buf):
                        if s.dead:
                            fin = True
                        else:
                            s.cv.wait(2)
                            if pos >= s.base + len(s.buf) and not s.dead:
                                chunk = b''
                    if not fin and chunk is None:
                        o = pos - s.base
                        chunk = bytes(s.buf[o:o + 65536])
                if fin:
                    yield json.dumps({'x': s.code if s.code is not None else -1, 'n': pos}) + '\n'
                    return
                if chunk:
                    pos += len(chunk)
                    yield json.dumps({'d': base64.b64encode(chunk).decode(), 'n': pos}) + '\n'
                elif chunk == b'':
                    yield '{"k":1}\n'
        return Response(gen(), mimetype='application/x-ndjson', headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})

    @bp.route('/api/host/pty/<sid>/in', methods=['POST'])
    @auth(False, 'ptyi', 3000, 60)
    def p_in(u, sid):
        s = own(u, sid)
        if not s:
            return err('Sesi tidak ada', 404)
        if s.dead:
            return err('Sesi sudah berakhir', 410)
        d = request.get_json(silent=True) or {}
        s.last = time.time()
        return jsonify(ok=s.write(str(d.get('d') or '')[:65536].encode('utf-8', 'replace')))

    @bp.route('/api/host/pty/<sid>/resize', methods=['POST'])
    @auth(False, 'ptyz', 300, 60)
    def p_resize(u, sid):
        s = own(u, sid)
        if not s:
            return err('Sesi tidak ada', 404)
        d = request.get_json(silent=True) or {}
        s.last = time.time()
        s.resize(num(d.get('cols'), 10, 400, 80), num(d.get('rows'), 3, 200, 24))
        return jsonify(ok=True)

    @bp.route('/api/host/pty/<sid>/close', methods=['POST'])
    @auth(False, 'ptyc', 60, 60)
    def p_close(u, sid):
        s = own(u, sid)
        if not s:
            return err('Sesi tidak ada', 404)
        if not s.dead:
            _close(s)
            H._audit(u['id'], 'pty-close', '')
        return jsonify(ok=True)
