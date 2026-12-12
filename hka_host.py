"""HKA Terminal & Background Hosting.

Modul opsional untuk hka_server.py. Taruh file ini sejajar dengan hka_server.py.
Tanpa file ini, server berjalan normal dan fitur hosting tidak ada.

Env:
  HKA_ADMIN         email / username / id:<n> yang boleh memakai fitur ini, pisah koma. Kosong = fitur mati.
  HKA_HOST_DIR      folder data (default ./hostdata). Taruh di disk persisten kalau ada.
  HKA_HOST_MEM_MB, HKA_HOST_CPU_PCT, HKA_HOST_PROCS, HKA_HOST_DISK_MB, HKA_HOST_APPS, HKA_HOST_LOG_KB
  Darurat dari konsol server: buat file <HKA_HOST_DIR>/STOP untuk menghentikan semua program.

Batas keamanan yang jujur:
  - Terminal bukan shell asli: hanya perintah terkontrol, tanpa root, tanpa pipe/redirect bebas.
  - Isolasi kuat (pid/mount namespace) hanya aktif kalau `bwrap` tersedia dan lolos uji.
    Tanpa itu, program berjalan sebagai user OS yang sama dengan server (env server tidak
    diteruskan, tapi /proc dan file server masih bisa dibaca program). Karena itu fitur ini hanya
    untuk admin dan kode tepercaya, dan butuh persetujuan eksplisit saat diaktifkan.
  - CPU dibatasi lewat pemantauan (program dihentikan jika terus melewati batas), bukan throttling kernel.
"""
import base64, codecs, fcntl, io, json, os, platform, posixpath, queue, re, resource, select, shlex, shutil, signal, socket, subprocess, sys, threading, time, zipfile
from collections import deque
from functools import wraps

from flask import Response, jsonify, request

E = os.environ.get
HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.abspath(E('HKA_HOST_DIR') or os.path.join(HERE, 'hostdata'))
ADMINS = {x.strip().lower() for x in E('HKA_ADMIN', '').split(',') if x.strip()}


def _i(k, d):
    try:
        return int(E(k, d))
    except Exception:
        return d


LIM = {'mem': _i('HKA_HOST_MEM_MB', 96), 'cpu': _i('HKA_HOST_CPU_PCT', 80), 'procs': _i('HKA_HOST_PROCS', 32),
       'disk': _i('HKA_HOST_DISK_MB', 100), 'apps': _i('HKA_HOST_APPS', 2), 'log': _i('HKA_HOST_LOG_KB', 1024)}
MB = 1024 * 1024
CLK = os.sysconf('SC_CLK_TCK') if hasattr(os, 'sysconf') else 100
PAGE = os.sysconf('SC_PAGE_SIZE') if hasattr(os, 'sysconf') else 4096
BOOT = time.time()
NAME_RE = re.compile(r'^[a-z0-9][a-z0-9_-]{0,31}$')
ENV_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,63}$')
ENV_BAN = re.compile(r'^(PATH|HOME|PYTHONPATH|PYTHONHOME|PYTHONSTARTUP|NODE_OPTIONS|LD_.*|DYLD_.*|npm_config_.*)$', re.I)
PKG_PY = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._\-\[\],=<>!~]*$')
PKG_JS = re.compile(r'^(@[a-z0-9._-]+/)?[a-z0-9._-]+(@[A-Za-z0-9._^~<>=*-]+)?$')
_L = threading.RLock()
_P = {}   # (uid,name) -> Popen (hanya proses yang dijalankan boot ini; untuk reap zombie)
_S = {}   # (uid,name) -> sampel cpu terakhir
_C = {}   # (uid,name) -> deque cpu
_D = {}   # cache ukuran disk
_RL = {}  # rate limit
HB = {'last': time.time(), 'maxgap': 0.0, 'gaps': 0}
PRES_GRACE = max(30, _i('HKA_PRESENCE_GRACE', 90))  # detik tanpa ping dari web = dianggap ditutup
_BOOT = time.time()
_ISO = {}


# ---------- util file ----------
def _rj(p, d):
    try:
        with open(p) as f:
            return json.load(f)
    except Exception:
        return d


def _wj(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    t = p + '.tmp%d' % os.getpid()
    with open(t, 'w') as f:
        json.dump(o, f)
    os.chmod(t, 0o600)
    os.replace(t, p)


def _root(uid):
    p = os.path.join(HOME, 'u%d' % int(uid))
    for d in ('run', 'env', 'logs', 'npm'):
        os.makedirs(os.path.join(p, '.hka', d), exist_ok=True)
    os.makedirs(os.path.join(p, 'workspace'), exist_ok=True)
    try:
        os.chmod(HOME, 0o700)
        os.chmod(p, 0o700)
    except Exception:
        pass
    return p


def _safe(uid, rel):
    root = os.path.realpath(_root(uid))
    rel = (rel or '').replace('\\', '/').strip('/')
    if '\x00' in rel:
        return None
    parts = [x for x in rel.split('/') if x not in ('', '.')]
    if '..' in parts or '.hka' in parts:
        return None
    p = os.path.realpath(os.path.join(root, *parts))
    if p != root and not p.startswith(root + os.sep):
        return None
    if p != root and os.path.relpath(p, root).split(os.sep)[0] == '.hka':
        return None
    return p


def _rel(uid, p):
    r = os.path.relpath(p, os.path.realpath(_root(uid)))
    return '' if r == '.' else r.replace(os.sep, '/')


def _vp(cwd, a):
    return posixpath.normpath(posixpath.join('/' + cwd, a.replace('\\', '/'))).lstrip('/')


class _lk:
    def __init__(s, uid):
        s.p = os.path.join(_root(uid), '.hka', 'lock')

    def __enter__(s):
        s.f = open(s.p, 'a+')
        fcntl.flock(s.f, fcntl.LOCK_EX)
        return s

    def __exit__(s, *a):
        fcntl.flock(s.f, fcntl.LOCK_UN)
        s.f.close()


def _apps(uid):
    return _rj(os.path.join(_root(uid), '.hka', 'apps.json'), {})


def _sapps(uid, d):
    _wj(os.path.join(_root(uid), '.hka', 'apps.json'), d)


def _run(uid, n):
    return _rj(os.path.join(_root(uid), '.hka', 'run', n + '.json'), {})


def _srun(uid, n, d):
    _wj(os.path.join(_root(uid), '.hka', 'run', n + '.json'), d)


def _renv(uid, n):
    return _rj(os.path.join(_root(uid), '.hka', 'env', n + '.json'), {})


def _senv(uid, n, d):
    _wj(os.path.join(_root(uid), '.hka', 'env', n + '.json'), d)


def _logp(uid, n):
    return os.path.join(_root(uid), '.hka', 'logs', n + '.log')


def _state():
    return _rj(os.path.join(HOME, 'state.json'), {})


def _setstate(**kw):
    with _L:
        s = _state()
        s.update(kw)
        os.makedirs(HOME, exist_ok=True)
        _wj(os.path.join(HOME, 'state.json'), s)
        return s


def _dsize(p, cap=300000):
    t = n = 0
    for r, ds, fs in os.walk(p):
        for f in fs:
            try:
                t += os.lstat(os.path.join(r, f)).st_size
            except Exception:
                pass
            n += 1
            if n > cap:
                return t
    return t


def _udisk(uid):
    k = ('u', uid)
    c = _D.get(k)
    if c and time.time() - c[0] < 30:
        return c[1]
    v = _dsize(_root(uid))
    _D[k] = (time.time(), v)
    return v


def _audit(uid, act, info=''):
    try:
        os.makedirs(HOME, exist_ok=True)
        p = os.path.join(HOME, 'audit.log')
        if os.path.exists(p) and os.path.getsize(p) > 1024 * 1024:
            os.replace(p, p + '.1')
        with open(p, 'a') as f:
            f.write(json.dumps({'t': int(time.time()), 'u': uid, 'a': act, 'i': str(info)[:300]}) + '\n')
        os.chmod(p, 0o600)
    except Exception:
        pass


def _rl(uid, key, n, per):
    q = _RL.setdefault((uid, key), deque())
    now = time.time()
    while q and now - q[0] > per:
        q.popleft()
    if len(q) >= n:
        return False
    q.append(now)
    return True


# ---------- /proc ----------
def _stat(pid):
    try:
        d = open('/proc/%d/stat' % pid).read()
        s = d[d.rindex(')') + 2:].split()
        return {'state': s[0], 'ppid': int(s[1]), 'pgrp': int(s[2]), 'ut': int(s[11]) + int(s[12]), 'st': int(s[19]), 'rss': int(s[21]) * PAGE}
    except Exception:
        return None


def _members(pgid):
    al = {}
    try:
        for x in os.listdir('/proc'):
            if x.isdigit():
                s = _stat(int(x))
                if s and s['state'] != 'Z':
                    s['pid'] = int(x)
                    al[s['pid']] = s
    except Exception:
        pass
    ids = {i for i, s in al.items() if s['pgrp'] == pgid}
    while True:   # keturunan yang pindah sesi/grup tetap dihitung
        more = {i for i, s in al.items() if s['ppid'] in ids and i not in ids}
        if not more:
            return [al[i] for i in ids]
        ids |= more


def _alive(run):
    pid = run.get('pid') or 0
    if pid <= 1:
        return False
    s = _stat(pid)
    return bool(s and s['st'] == run.get('ticks') and s['state'] != 'Z')


def _killgrp(run, sig):
    pg = run.get('pgid') or 0
    if pg <= 1 or pg == os.getpgid(0) or not _alive(run):
        return False
    try:
        os.killpg(pg, sig)
        return True
    except Exception:
        return False


# ---------- isolasi & eksekusi ----------
def _paths_env():
    ds = []
    for t in ('python3', 'node', 'npm'):
        w = shutil.which(t)
        if w:
            ds.append(os.path.dirname(w))
    return ':'.join(dict.fromkeys(ds + ['/usr/local/bin', '/usr/bin', '/bin']))


def _env_for(uid, cwd, extra=None):
    e = {'PATH': _paths_env(), 'HOME': cwd, 'LANG': 'C.UTF-8', 'PYTHONUNBUFFERED': '1', 'PYTHONDONTWRITEBYTECODE': '1',
         'PYTHONPATH': os.path.join(cwd, '.pylibs'), 'npm_config_cache': os.path.join(_root(uid), '.hka', 'npm'),
         'npm_config_update_notifier': 'false'}
    for k, v in (extra or {}).items():
        if ENV_RE.match(k) and not ENV_BAN.match(k):
            e[k] = str(v)[:4096]
    return e


class SandboxError(ValueError):
    """Isolasi tidak tersedia: tidak ada eksekusi (fail closed, tanpa fallback)."""


FG_MEM = _i('HKA_HOST_FG_MEM_MB', 256)
FG_PROCS = _i('HKA_HOST_FG_PROCS', 64)
RO_SYS = ('/lib', '/lib64', '/bin', '/sbin', '/etc/ssl', '/etc/ca-certificates', '/etc/resolv.conf', '/etc/hosts', '/etc/alternatives')


def _exposed():
    """True bila folder server/data berada di dalam path sistem yang di-mount ke sandbox."""
    for d in (HERE, HOME, os.environ.get('HKA_DATA') or HERE):
        d = os.path.realpath(d) + os.sep
        if any(d.startswith(os.path.realpath(r) + os.sep) for r in ('/usr',) + RO_SYS if os.path.isdir(r)):
            return True
    return False


def _bw(argv, cwd, env, net, root=None, tty=False, die=False, cpu=0, size=False):
    b = ['bwrap', '--unshare-pid', '--unshare-ipc', '--unshare-uts', '--unshare-cgroup-try', '--cap-drop', 'ALL']
    if die:   # jangan untuk PTY: PDEATHSIG ikut thread request yang segera selesai
        b += ['--die-with-parent']
    b += ['--ro-bind', '/usr', '/usr']
    for p in RO_SYS:
        if os.path.exists(p):
            b += ['--ro-bind', p, p]
    if os.path.isdir('/etc/ssl/private'):
        b += ['--tmpfs', '/etc/ssl/private']
    b += ['--proc', '/proc', '--dev', '/dev'] + (['--size', str(64 * MB)] if size else []) + ['--tmpfs', '/tmp', '--bind', cwd, cwd]
    if os.path.isdir(os.path.join(cwd, '.hka')):
        b += ['--tmpfs', os.path.join(cwd, '.hka')]   # state/env/log hosting tidak boleh terlihat
    if root:
        b += ['--bind', os.path.join(root, '.hka', 'npm'), os.path.join(root, '.hka', 'npm')]
    b += ['--chdir', cwd, '--clearenv']
    if not net:
        b += ['--unshare-net']
    for k, v in env.items():
        b += ['--setenv', k, v]
    # batas per proses; RAM total & jumlah proses diawasi dari luar (_watch / _check)
    lim = 'ulimit -c 0; ulimit -n 1024; ulimit -f %d; ' % (LIM['disk'] * 2048)
    if cpu:
        lim += 'ulimit -t %d; ' % cpu
    return b + ['/bin/sh', '-c', '{ ' + lim + '} 2>/dev/null; exec "$@"', 'sh'] + argv


def _wrap(argv, cwd, env, net=False, root=None, tty=False, die=False, cpu=0):
    if _iso() != 'bwrap':
        raise SandboxError('Eksekusi ditolak: sandbox bubblewrap (bwrap) tidak tersedia atau gagal uji di server ini.')
    return _bw(argv, cwd, env, net, root, tty, die, cpu, _ISO.get('size', False)), {'PATH': env['PATH']}


def _iso():
    if 'm' in _ISO:
        return _ISO['m']
    m = 'none'
    try:
        if shutil.which('bwrap') and not _exposed():
            td = os.path.join(HOME, '.probe')
            os.makedirs(td, exist_ok=True)
            env = {'PATH': _paths_env(), 'HOME': td}
            for size in (True, False):   # --size butuh bwrap baru
                a = _bw([shutil.which('python3') or sys.executable, '-c', 'print(1)'], td, env, False, size=size)
                r = subprocess.run(a, env={'PATH': env['PATH']}, capture_output=True, timeout=10, cwd=td)
                if r.returncode == 0 and r.stdout.strip() == b'1':
                    m, _ISO['size'] = 'bwrap', size
                    break
    except Exception:
        m = 'none'
    _ISO['m'] = m
    return m


def _watch(p):
    """Batas RAM total & jumlah proses untuk perintah foreground."""
    while p.poll() is None:
        ms = _members(p.pid)
        if sum(x['rss'] for x in ms) > FG_MEM * MB or len(ms) > FG_PROCS:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except Exception:
                pass
            return
        time.sleep(0.3)


def _limits(pid):
    try:
        resource.prlimit(pid, resource.RLIMIT_CORE, (0, 0))
        resource.prlimit(pid, resource.RLIMIT_NOFILE, (1024, 1024))
        d = LIM['disk'] * MB
        resource.prlimit(pid, resource.RLIMIT_FSIZE, (d, d))
    except Exception:
        pass


def _mkcmd(cfg):
    c = cfg['cmd']
    t = c[0]
    if t in ('python', 'python3'):
        return [shutil.which('python3') or sys.executable, '-u'] + c[1:]
    if t == 'node':
        return [shutil.which('node') or 'node'] + c[1:]
    if t == 'npm':
        return [shutil.which('npm') or 'npm'] + c[1:]
    raise ValueError('runtime tidak didukung')


def _spawn(uid, name, cfg):
    cwd = _safe(uid, cfg.get('cwd', ''))
    if not cwd or not os.path.isdir(cwd):
        raise ValueError('folder program tidak ada')
    if _udisk(uid) > LIM['disk'] * MB:
        raise ValueError('kuota disk habis')
    argv = _mkcmd(cfg)
    env = _env_for(uid, cwd, _renv(uid, name))
    a, e = _wrap(argv, cwd, env, cfg.get('net', True), _root(uid))   # SandboxError bila tak terisolasi
    lf = open(_logp(uid, name), 'ab')
    lf.write(('\n[hka] mulai %s: %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), ' '.join(cfg['cmd']))).encode())
    lf.flush()
    p = subprocess.Popen(a, cwd=cwd, env=e, stdin=subprocess.DEVNULL, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
    lf.close()
    _limits(p.pid)
    _P[(uid, name)] = p
    time.sleep(0.15)
    s = _stat(p.pid)
    return {'pid': p.pid, 'pgid': p.pid, 'ticks': s['st'] if s else 0, 'started': time.time()}


def _start(uid, name, why='user'):
    with _lk(uid):
        cfg = _apps(uid).get(name)
        if not cfg:
            raise ValueError('program tidak terdaftar')
        run = _run(uid, name)
        if run.get('status') == 'running' and _alive(run):
            raise ValueError('sudah berjalan')
        r = _spawn(uid, name, cfg)
        old = run.get('restarts', [])
        r.update(status='running', user_stop=False, restarts=old, reason='', exit=None, m={})
        _srun(uid, name, r)
    _audit(uid, 'start', '%s (%s)' % (name, why))
    return r


def _stop(uid, name, force=False, why='user'):
    with _lk(uid):
        run = _run(uid, name)
        if not run:
            raise ValueError('program belum pernah jalan')
        run['user_stop'] = True
        _srun(uid, name, run)
    ok = _killgrp(run, signal.SIGKILL if force else signal.SIGTERM)
    t0 = time.time()
    while ok and _alive(run) and time.time() - t0 < (1 if force else 6):
        p = _P.get((uid, name))
        if p:
            p.poll()
        time.sleep(0.2)
    if _alive(run):
        _killgrp(run, signal.SIGKILL)
        time.sleep(0.3)
    p = _P.pop((uid, name), None)
    code = p.poll() if p else None
    with _lk(uid):
        run = _run(uid, name)
        run.update(status='stopped', exit=code, ended=time.time(), reason='dihentikan (%s)' % why, m={})
        _srun(uid, name, run)
    _S.pop((uid, name), None)
    _C.pop((uid, name), None)
    _audit(uid, 'kill' if force else 'stop', '%s (%s)' % (name, why))


def _stop_all(why):
    n = 0
    for d in os.listdir(HOME) if os.path.isdir(HOME) else []:
        if re.match(r'^u\d+$', d):
            uid = int(d[1:])
            for name in _apps(uid):
                r = _run(uid, name)
                if r.get('status') in ('running', 'backoff'):
                    try:
                        _stop(uid, name, True, why)
                        n += 1
                    except Exception:
                        pass
    try:
        import hka_pty
        n += hka_pty.kill_all(why)
    except Exception:
        pass
    return n


# ---------- monitor ----------
def _sys():
    o = {'cpus': os.cpu_count() or 1, 'uptime': int(time.time() - BOOT)}
    try:
        o['load'] = round(os.getloadavg()[0], 2)
    except Exception:
        o['load'] = 0
    mt = mu = None
    try:
        cm = open('/sys/fs/cgroup/memory.max').read().strip()
        if cm != 'max':
            mt = int(cm)
            mu = int(open('/sys/fs/cgroup/memory.current').read())
    except Exception:
        pass
    if mt is None:
        try:
            m = {}
            for ln in open('/proc/meminfo'):
                k, v = ln.split(':')
                m[k] = int(v.split()[0]) * 1024
            mt = m['MemTotal']
            mu = mt - m.get('MemAvailable', m.get('MemFree', 0))
        except Exception:
            mt = mu = 0
    o['mem_total'], o['mem_used'] = mt, mu
    try:
        du = shutil.disk_usage(HOME if os.path.isdir(HOME) else HERE)
        o['disk_total'], o['disk_used'], o['disk_free'] = du.total, du.used, du.free
    except Exception:
        pass
    return o


def _check(uid, name, cfg, st, boot, now):
    run = _run(uid, name)
    s = run.get('status')
    en = st.get('enabled') and not st.get('halted')
    if s == 'running':
        p = _P.get((uid, name))
        a = _alive(run)
        if p and p.poll() is not None:
            a = False
        if a:
            ms = _members(run['pgid'])
            rss = sum(x['rss'] for x in ms)
            ut = sum(x['ut'] for x in ms)
            k = (uid, name)
            pv = _S.get(k)
            cpu = max(0.0, (ut - pv[0]) / CLK / max(now - pv[1], 0.1) * 100) if pv else 0.0
            _S[k] = (ut, now)
            dq = _C.setdefault(k, deque(maxlen=36))
            dq.append(cpu)
            dk = ('a', uid, name)
            c = _D.get(dk)
            if not c or now - c[0] > 60:
                cw = _safe(uid, cfg.get('cwd', ''))
                c = (now, _dsize(cw) if cw else 0)
                _D[dk] = c
            lm = min(int(cfg.get('mem') or LIM['mem']), LIM['mem'])
            why = ''
            if rss > lm * MB:
                why = 'melebihi batas RAM %dMB' % lm
            elif len(ms) > LIM['procs']:
                why = 'melebihi batas %d proses' % LIM['procs']
            elif len(dq) == dq.maxlen and sum(dq) / len(dq) > LIM['cpu']:
                why = 'CPU rata-rata di atas %d%% selama 3 menit' % LIM['cpu']
            elif c[1] > LIM['disk'] * MB:
                why = 'melebihi batas disk %dMB' % LIM['disk']
            elif _udisk(uid) > LIM['disk'] * MB:
                why = 'kuota disk akun habis'
            if why:
                _killgrp(run, signal.SIGKILL)
                with _lk(uid):
                    r2 = _run(uid, name)
                    r2.update(status='failed', reason=why, ended=now, m={}, user_stop=True)
                    _srun(uid, name, r2)
                _audit(uid, 'limit', '%s: %s' % (name, why))
                return
            try:
                lp = _logp(uid, name)
                if os.path.getsize(lp) > LIM['log'] * 1024:
                    with open(lp, 'rb') as f:
                        f.seek(-LIM['log'] * 512, 2)
                        tail = f.read()
                    os.truncate(lp, 0)
                    with open(lp, 'ab') as f:
                        f.write(b'[hka] log dipangkas\n' + tail)
            except Exception:
                pass
            with _lk(uid):
                r2 = _run(uid, name)
                if r2.get('status') == 'running' and r2.get('pid') == run.get('pid'):
                    r2['m'] = {'cpu': round(cpu, 1), 'rss': rss, 'n': len(ms), 'disk': c[1], 't': now}
                    _srun(uid, name, r2)
            return
        code = p.returncode if p else None
        _P.pop((uid, name), None)
        _S.pop((uid, name), None)
        _C.pop((uid, name), None)
        with _lk(uid):
            run = _run(uid, name)
            if run.get('status') != 'running':
                return
            run.update(exit=code, ended=now, m={})
            if run.get('user_stop'):
                run.update(status='stopped')
            elif boot and p is None:
                run.update(status='stopped', reason='server restart')
            else:
                run.update(status='crashed', reason='berhenti sendiri (kode %s)' % code)
            _srun(uid, name, run)
        _audit(uid, 'exit', '%s status=%s kode=%s' % (name, run['status'], code))
        if not en:
            return
        run = _run(uid, name)
        if run['status'] == 'stopped' and boot and cfg.get('autostart') and not run.get('user_stop'):
            try:
                _start(uid, name, 'autostart')
            except Exception as ex:
                _audit(uid, 'autostart-gagal', '%s: %s' % (name, ex))
        elif run['status'] == 'crashed' and cfg.get('autorestart', True):
            _schedule(uid, name, now)
        return
    if s == 'backoff' and en and now >= _run(uid, name).get('next', 0):
        try:
            _start(uid, name, 'auto-restart')
        except Exception as ex:
            _audit(uid, 'restart-gagal', '%s: %s' % (name, ex))
        return
    if boot and en and cfg.get('autostart') and s in (None, 'stopped', 'crashed', 'failed') and not run.get('user_stop'):
        try:
            _start(uid, name, 'autostart')
        except Exception as ex:
            _audit(uid, 'autostart-gagal', '%s: %s' % (name, ex))


def _schedule(uid, name, now):
    with _lk(uid):
        run = _run(uid, name)
        rs = [t for t in run.get('restarts', []) if now - t < 600]
        if len(rs) >= 5:
            run.update(status='failed', reason='crash berulang (5x dalam 10 menit)', restarts=rs)
        else:
            rs.append(now)
            run.update(status='backoff', next=now + min(60, 2 ** len(rs)), restarts=rs)
        _srun(uid, name, run)


# ---------- presence: web ditutup = program berhenti, dibuka lagi = lanjut ----------
def _seen_path(uid):
    return os.path.join(HOME, 'u%d' % uid, 'seen.json')


def _resume_path(uid):
    return os.path.join(HOME, 'u%d' % uid, 'resume.json')


def _present(uid, now):
    last = max(_rj(_seen_path(uid), {}).get('t', 0), _BOOT)
    return now - last <= PRES_GRACE


def _sleep_apps(uid, now):
    names = [n for n in _apps(uid) if _run(uid, n).get('status') in ('running', 'backoff')]
    if not names:
        return
    old = _rj(_resume_path(uid), {}).get('names', [])
    _wj(_resume_path(uid), {'names': sorted(set(old) | set(names)), 'at': int(now)})
    for n in names:
        try:
            _stop(uid, n, False, 'web ditutup')
        except Exception:
            pass


def _wake_apps(uid):
    st = _state()
    if not st.get('enabled') or st.get('halted'):
        return []
    names = _rj(_resume_path(uid), {}).get('names', [])
    if not names:
        return []
    try:
        os.remove(_resume_path(uid))
    except OSError:
        pass
    ok = []
    for n in names:
        if n in _apps(uid):
            try:
                _start(uid, n, 'web dibuka')
                ok.append(n)
            except Exception:
                pass
    return ok


def _ping(uid, off=False):
    os.makedirs(os.path.join(HOME, 'u%d' % uid), exist_ok=True)
    # off: web ditutup. Beri 15 dtk agar reload halaman tidak mematikan program
    _wj(_seen_path(uid), {'t': time.time() - PRES_GRACE + 15 if off else time.time()})
    return [] if off else _wake_apps(uid)


def _presence_tick(now):
    st = _state()
    if not st.get('enabled') or st.get('halted'):
        return
    for d in os.listdir(HOME):
        m = re.match(r'^u(\d+)$', d)
        if m and not _present(int(m.group(1)), now):
            _sleep_apps(int(m.group(1)), now)


def _tick(boot):
    st = _state()
    now = time.time()
    if os.path.exists(os.path.join(HOME, 'STOP')) and not st.get('halted'):
        _stop_all('file STOP')
        st = _setstate(halted=True)
        _audit(0, 'panic', 'file STOP')
    try:
        _presence_tick(now)
    except Exception as ex:
        _audit(0, 'presence-error', str(ex))
    for d in os.listdir(HOME):
        if not re.match(r'^u\d+$', d):
            continue
        uid = int(d[1:])
        for name, cfg in list(_apps(uid).items()):
            try:
                _check(uid, name, cfg, st, boot, now)
            except Exception as ex:
                _audit(uid, 'monitor-error', '%s: %s' % (name, ex))


def _monitor():
    os.makedirs(HOME, exist_ok=True)
    lf = None
    boot = True
    while True:
        try:
            if lf is None:
                f = open(os.path.join(HOME, '.monitor.lock'), 'a+')
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    lf = f
                    boot = True
                except OSError:
                    f.close()
            if lf is not None:
                _tick(boot)
                boot = False
        except Exception:
            pass
        time.sleep(5)


def _heartbeat():
    while True:
        time.sleep(15)
        now = time.time()
        g = now - HB['last'] - 15
        if g > 60:
            HB['gaps'] += 1
        HB['maxgap'] = max(HB['maxgap'], g)
        HB['last'] = now


# ---------- kemampuan ----------
def _ver(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return (r.stdout or r.stderr).strip().splitlines()[0][:60] if r.returncode == 0 else ''
    except Exception:
        return ''


_CC = {'t': 0, 'v': None}


def caps(force=False):
    if not force and _CC['v'] and time.time() - _CC['t'] < 20:
        return _CC['v']
    items = []

    def add(k, label, ok, detail, must=False):
        items.append({'k': k, 'label': label, 'ok': ok, 'detail': detail, 'must': must})
    add('admin', 'Admin terdaftar (HKA_ADMIN)', bool(ADMINS), 'Terisi %d akun' % len(ADMINS) if ADMINS else 'Env HKA_ADMIN kosong', True)
    add('proc', 'Akses /proc (monitoring)', os.path.exists('/proc/self/stat'), platform.system(), True)
    sp = False
    try:
        p = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(2)'], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.3)
        sp = p.poll() is None
        p.kill()
        p.wait()
    except Exception:
        pass
    add('spawn', 'Proses background bisa dijalankan', sp, 'Popen + sesi baru' if sp else 'Gagal menjalankan proses anak', True)
    wr = False
    free = 0
    try:
        os.makedirs(HOME, exist_ok=True)
        t = os.path.join(HOME, '.w')
        open(t, 'w').write('x')
        wr = open(t).read() == 'x'
        os.remove(t)
        free = shutil.disk_usage(HOME).free
    except Exception:
        pass
    add('storage', 'Penyimpanan bisa ditulis', wr, '%d MB bebas' % (free // MB) if wr else 'Tidak bisa menulis ke ' + HOME, True)
    py = shutil.which('python3')
    nd = shutil.which('node')
    add('python', 'Python', bool(py), _ver([py, '--version']) if py else 'tidak ditemukan')
    pipv = _ver([py, '-m', 'pip', '--version']) if py else ''
    add('pip', 'pip', bool(pipv), pipv or 'tidak ada (pip install tidak bisa)')
    add('node', 'Node.js', bool(nd), _ver([nd, '--version']) if nd else 'tidak ditemukan')
    npv = _ver([shutil.which('npm'), '--version']) if shutil.which('npm') else ''
    add('npm', 'npm', bool(npv), npv or 'tidak ada (npm install tidak bisa)')
    add('runtime', 'Minimal satu runtime (Python atau Node.js)', bool(py or nd), '', True)
    add('rlimit', 'Batas file/core per program (rlimit)', hasattr(resource, 'prlimit'), 'resource.prlimit', True)
    cg = ''
    try:
        cg = 'RAM %s, CPU %s' % (open('/sys/fs/cgroup/memory.max').read().strip(), open('/sys/fs/cgroup/cpu.max').read().strip())
    except Exception:
        pass
    add('cgroup', 'Batas resource dari platform (cgroup)', bool(cg), cg or 'tidak terbaca; batas hanya lewat pemantauan')
    iso = _iso()
    add('iso', 'Isolasi kuat (bwrap: pid/mount namespace)', iso == 'bwrap', 'aktif' if iso == 'bwrap' else 'tidak tersedia: semua eksekusi kode ditolak', True)
    mp = os.path.join(HOME, '.hka_probe.json')
    pr = _rj(mp, {'boots': []})
    bid = '%s-%d' % (socket.gethostname(), int(BOOT))
    if bid not in pr['boots']:
        pr['boots'] = (pr['boots'] + [bid])[-20:]
        try:
            _wj(mp, pr)
        except Exception:
            pass
    pers = len(pr['boots']) > 1
    add('persist', 'Penyimpanan bertahan setelah server restart', True if pers else None, 'terbukti (%d boot terlihat)' % len(pr['boots']) if pers else 'belum terbukti: server belum pernah restart sejak fitur ini ada')
    up = time.time() - BOOT
    add('sleep', 'Server tidak tertidur / dibekukan platform', (HB['gaps'] == 0) if up > 120 else None,
        'tidak ada jeda ditemukan (maks %.0fs)' % HB['maxgap'] if HB['gaps'] == 0 and up > 120 else ('%d jeda >60s terdeteksi: platform membekukan proses' % HB['gaps'] if HB['gaps'] else 'belum cukup lama diamati'))
    blockers = [x['label'] for x in items if x['must'] and not x['ok']]
    warn = [x['label'] for x in items if not x['must'] and x['ok'] is not True and x['k'] in ('iso', 'persist', 'sleep', 'cgroup')]
    if blockers:
        v, msg = 'tidak', 'Tidak bisa diaktifkan: ' + '; '.join(blockers)
    elif pers and HB['gaps'] == 0 and up >= 3600:
        v, msg = 'mungkin', 'Tanda-tanda mendukung 24/7, tetapi tidak dijamin: platform bisa menghentikan atau membekukan server kapan saja.'
    else:
        v, msg = 'belum_terbukti', '24/7 belum bisa dipastikan. Program jalan di background selama server hidup, tetapi bisa berhenti kalau platform menidurkan atau me-restart server.'
    _CC['v'] = {'items': items, 'blockers': blockers, 'warn': warn, 'verdict': v, 'message': msg, 'iso': iso, 'limits': LIM, 'uptime': int(up)}
    _CC['t'] = time.time()
    return _CC['v']


# ---------- zip & sinkron ----------
SKIP_DIRS = {'node_modules', '.pylibs', '.git', '__pycache__', '.venv'}


def _unzip(uid, dest, data):
    n = tot = 0
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for zi in z.infolist():
            nm = zi.filename.replace('\\', '/').lstrip('/')
            if zi.is_dir() or not nm:
                continue
            tot += zi.file_size
            if n > 5000 or tot > 200 * MB or not _quota_ok(uid, tot):
                raise ValueError('ZIP terlalu besar atau kuota disk habis')
            parts = [x for x in nm.split('/') if x not in ('', '.')]
            if '..' in parts or '.hka' in parts:
                continue
            t = _safe(uid, _rel(uid, dest) + '/' + '/'.join(parts))
            if not t:
                continue
            os.makedirs(os.path.dirname(t), exist_ok=True)
            with z.open(zi) as src, open(t, 'wb') as dst:
                shutil.copyfileobj(src, dst)
            n += 1
    _D.pop(('u', uid), None)
    return n


def _mkzip(uid, base, dest_name=None):
    buf = io.BytesIO()
    tot = 0
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        if os.path.isfile(base):
            z.write(base, os.path.basename(base))
        else:
            for r, ds, fs in os.walk(base):
                ds[:] = [d for d in ds if d not in SKIP_DIRS and d != '.hka']
                for f in fs:
                    fp = os.path.join(r, f)
                    if os.path.islink(fp):
                        continue
                    tot += os.path.getsize(fp)
                    if tot > 60 * MB:
                        raise ValueError('Isi terlalu besar untuk ZIP (maks 60MB)')
                    z.write(fp, os.path.relpath(fp, base))
    return buf.getvalue()


def _pull(uid, root):
    base = _safe(uid, root)
    out = {}
    tot = skipped = 0
    if not base or not os.path.isdir(base):
        return out, 0
    for r, ds, fs in os.walk(base):
        ds[:] = [d for d in ds if d not in SKIP_DIRS and d != '.hka']
        for f in fs:
            fp = os.path.join(r, f)
            try:
                if os.path.islink(fp) or os.path.getsize(fp) > MB or len(out) >= 2000 or tot > 20 * MB:
                    skipped += 1
                    continue
                b = open(fp, 'rb').read()
                if b'\x00' in b:
                    skipped += 1
                    continue
                out[os.path.relpath(fp, base).replace(os.sep, '/')] = b.decode('utf-8', 'replace')
                tot += len(b)
            except Exception:
                skipped += 1
    return out, skipped


# ---------- terminal ----------
def _cap(s, n=60000):
    return s if len(s) <= n else s[:n] + '\n…(dipotong)'


_TL = threading.local()


class _Sink:
    def __init__(s):
        s.q = queue.Queue()
        s.stop = threading.Event()
        s.rc = 0


def _fg_live(p, sk, timeout):
    """Baca stdout dan stderr terpisah secara realtime. Item antrean: str (stdout) atau ('e', str) (stderr)."""
    fds = {p.stdout.fileno(): ('o', codecs.getincrementaldecoder('utf-8')('replace'))}
    if p.stderr is not None:
        fds[p.stderr.fileno()] = ('e', codecs.getincrementaldecoder('utf-8')('replace'))
    t0, tot, note, stopped = time.time(), 0, '', False

    def emit(kind, t):
        if t:
            sk.q.put(t if kind == 'o' else ('e', t))
    while fds:
        if sk.stop.is_set():
            note, stopped = '\n^C', True
            break
        left = timeout - (time.time() - t0)
        if left <= 0:
            note, stopped = '\n[dihentikan: melewati %ds. Untuk proses panjang pakai: host start]' % timeout, True
            sk.rc = 124
            break
        r = select.select(list(fds), [], [], min(left, 0.2))[0]
        for fd in r:
            b = os.read(fd, 4096)
            kind, dec = fds[fd]
            if not b:
                emit(kind, dec.decode(b'', True))
                del fds[fd]
                continue
            tot += len(b)
            if tot <= 600000:
                emit(kind, dec.decode(b))
            elif tot - len(b) <= 600000:
                emit('e', '\n…(dipotong)')
        if not r and p.poll() is not None:
            break
    if stopped:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except Exception:
            pass
    try:
        p.wait(timeout=5)
    except Exception:
        pass
    if stopped:
        sk.rc = 130 if sk.rc != 124 else 124
    elif p.returncode is not None:
        sk.rc = p.returncode if p.returncode >= 0 else 128 - p.returncode
    if note:
        sk.q.put(('e', note))
    for f in (p.stdout, p.stderr):
        try:
            if f:
                f.close()
        except Exception:
            pass
    return ''


def _fg(uid, cwd, argv, timeout=30, extra=None):
    cw = _safe(uid, cwd)
    env = _env_for(uid, cw, extra)
    # agent: tanpa network, kecuali paket/git yang disetujui pengguna
    net = not getattr(_TL, 'agent', False) or getattr(_TL, 'netok', False)
    a, e = _wrap(argv, cw, env, net, _root(uid), die=True, cpu=timeout + 5)
    sk = getattr(_TL, 'sk', None)
    try:
        p = subprocess.Popen(a, cwd=cw, env=e, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE if sk is not None else subprocess.STDOUT, start_new_session=True)
        _limits(p.pid)
        threading.Thread(target=_watch, args=(p,), daemon=True).start()
        if sk is not None:
            return _fg_live(p, sk, timeout)
        try:
            out, _ = p.communicate(timeout=timeout)
            return _cap(out.decode('utf-8', 'replace')) + ('' if p.returncode == 0 else '\n[kode keluar %s]' % p.returncode)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except Exception:
                pass
            out, _ = p.communicate()
            return _cap(out.decode('utf-8', 'replace')) + '\n[dihentikan: melewati %ds. Untuk proses panjang pakai: host start]' % timeout
    except Exception as ex:
        return 'Gagal menjalankan: %s' % ex


def _fmt(n):
    for u in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or u == 'GB':
            return ('%d%s' % (n, u)) if u == 'B' else ('%.1f%s' % (n, u))
        n /= 1024.0


def _dur(s):
    s = int(s)
    return '%dd%dj' % (s // 86400, s % 86400 // 3600) if s >= 86400 else ('%dj%dm' % (s // 3600, s % 3600 // 60) if s >= 3600 else '%dm%ds' % (s // 60, s % 60))


def ps_data(uid):
    out = []
    for name, cfg in sorted(_apps(uid).items()):
        r = _run(uid, name)
        st = r.get('status', 'stopped')
        if st == 'running' and not _alive(r):
            st = 'berhenti?'
        m = r.get('m') or {}
        out.append({'name': name, 'cmd': ' '.join(cfg['cmd']), 'cwd': cfg.get('cwd', ''), 'status': st, 'pid': r.get('pid') if st == 'running' else None,
                    'up': int(time.time() - r['started']) if st == 'running' and r.get('started') else 0, 'cpu': m.get('cpu', 0), 'rss': m.get('rss', 0),
                    'n': m.get('n', 0), 'disk': m.get('disk', 0), 'restarts': len([t for t in r.get('restarts', []) if time.time() - t < 3600]),
                    'autorestart': cfg.get('autorestart', True), 'autostart': bool(cfg.get('autostart')), 'net': cfg.get('net', True),
                    'exit': r.get('exit'), 'reason': r.get('reason', ''), 'next': max(0, int(r.get('next', 0) - time.time())) if st == 'backoff' else 0})
    return {'apps': out, 'sys': _sys(), 'user_disk': _udisk(uid), 'quota': LIM['disk'] * MB, 'limits': LIM}


def _logs(uid, name, n=80):
    try:
        with open(_logp(uid, name), 'rb') as f:
            f.seek(0, 2)
            sz = f.tell()
            f.seek(max(0, sz - 131072))
            t = f.read().decode('utf-8', 'replace')
        return '\n'.join(t.splitlines()[-n:])
    except Exception:
        return ''


def _need_app(uid, name):
    if not name or name not in _apps(uid):
        raise ValueError('program "%s" tidak ada. Lihat: host ps' % name)


def _host(uid, cwd, a, user):
    if not a:
        return HELP_HOST
    c, r = a[0], a[1:]
    st = _state()
    if c == 'caps':
        d = caps(True)
        return '\n'.join(('[ok] ' if x['ok'] else '[--] ' if x['ok'] is None else '[X ] ') + x['label'] + (' - ' + x['detail'] if x['detail'] else '') for x in d['items']) + '\n\nVonis 24/7: ' + d['verdict'] + '\n' + d['message']
    if c == 'perms':
        try:
            import hka_perm
        except ImportError:
            return 'hka_perm.py tidak dimuat. Unggah berkasnya ke folder yang sama dengan hka_host.py.'
        if not r:
            return hka_perm.table()
        if r[0] in ('grant', 'revoke') and len(r) == 2:
            try:
                return hka_perm.set_perm(uid, r[1], r[0] == 'grant')
            except ValueError as ex:
                return str(ex)
        return 'Pakai: host perms | host perms grant <fitur> | host perms revoke <fitur>'
    if c == 'enable':
        return enable(uid, '--accept-risk' in r)[1]
    if not st.get('enabled'):
        return 'Hosting belum aktif. Jalankan: host caps, lalu host enable'
    if st.get('halted') and c in ('start', 'restart'):
        return 'Hosting dihentikan darurat. Aktifkan lagi: host enable'
    if c == 'disable':
        n = _stop_all('disable')
        _setstate(enabled=False)
        _audit(uid, 'disable', 'stop %d' % n)
        return 'Hosting dimatikan. %d program dihentikan. File tetap tersimpan.' % n
    if c == 'panic':
        return panic(uid)
    if c == 'ps':
        d = ps_data(uid)
        rows = [('NAMA', 'STATUS', 'PID', 'CPU%', 'RAM', 'UP', 'RS')]
        for x in d['apps']:
            rows.append((x['name'], x['status'], str(x['pid'] or '-'), '%.1f' % x['cpu'], _fmt(x['rss']), _dur(x['up']) if x['up'] else '-', str(x['restarts'])))
        w = [max(len(z[i]) for z in rows) for i in range(7)]
        s = d['sys']
        return '\n'.join('  '.join(z[i].ljust(w[i]) for i in range(7)) for z in rows) + '\n\nSistem: load %.2f, RAM %s/%s, disk bebas %s. Disk akun: %s/%s' % (
            s['load'], _fmt(s['mem_used']), _fmt(s['mem_total']), _fmt(s.get('disk_free', 0)), _fmt(d['user_disk']), _fmt(d['quota']))
    if c in ('stop', 'kill', 'restart', 'logs', 'rm', 'status'):
        if not r:
            return 'Pakai: host %s <nama>' % c
        _need_app(uid, r[0])
        n = r[0]
        if c == 'stop':
            _stop(uid, n)
            return '%s dihentikan. RAM dan CPU dilepas.' % n
        if c == 'kill':
            _stop(uid, n, True)
            return '%s dimatikan paksa.' % n
        if c == 'restart':
            try:
                _stop(uid, n, why='restart')
            except ValueError:
                pass
            _start(uid, n, 'restart')
            return '%s dijalankan ulang.' % n
        if c == 'logs':
            k = 80
            if '-n' in r:
                try:
                    k = max(1, min(500, int(r[r.index('-n') + 1])))
                except Exception:
                    pass
            return _logs(uid, n, k) or '(log kosong)'
        if c == 'status':
            x = [z for z in ps_data(uid)['apps'] if z['name'] == n][0]
            return '\n'.join('%s: %s' % (k, v) for k, v in x.items())
        if c == 'rm':
            r0 = _run(uid, n)
            if r0.get('status') in ('running', 'backoff'):
                _stop(uid, n, True, 'rm')
            with _lk(uid):
                ap = _apps(uid)
                ap.pop(n, None)
                _sapps(uid, ap)
            for p in (os.path.join(_root(uid), '.hka', 'run', n + '.json'), os.path.join(_root(uid), '.hka', 'env', n + '.json'), _logp(uid, n)):
                try:
                    os.remove(p)
                except Exception:
                    pass
            _audit(uid, 'host-rm', n)
            return 'Pendaftaran %s dihapus. File program tidak dihapus.' % n
    if c == 'set':
        if len(r) != 3 or r[1] not in ('autorestart', 'autostart', 'net') or r[2] not in ('on', 'off'):
            return 'Pakai: host set <nama> autorestart|autostart|net on|off'
        _need_app(uid, r[0])
        if r[1] == 'net' and r[2] == 'off' and _iso() != 'bwrap':
            return 'Batasan network butuh isolasi bwrap, tidak tersedia di server ini.'
        with _lk(uid):
            ap = _apps(uid)
            ap[r[0]][r[1]] = r[2] == 'on'
            _sapps(uid, ap)
        _audit(uid, 'host-set', ' '.join(r))
        return '%s.%s = %s' % (r[0], r[1], r[2])
    if c == 'env':
        if len(r) < 2:
            return 'Pakai: host env <nama> list | set KEY=VALUE | unset KEY'
        _need_app(uid, r[0])
        n, op = r[0], r[1]
        e = _renv(uid, n)
        if op == 'list':
            return '\n'.join('%s=%s' % (k, '*' * min(len(v), 8)) for k, v in sorted(e.items())) or '(kosong)'
        if op == 'set' and len(r) >= 3 and '=' in r[2]:
            k, v = r[2].split('=', 1)
            if not ENV_RE.match(k) or ENV_BAN.match(k):
                return 'Nama variabel tidak boleh: %s' % k
            e[k] = v[:4096]
            _senv(uid, n, e)
            _audit(uid, 'env-set', '%s %s' % (n, k))
            return '%s diset. Nilai tidak ditampilkan. Jalankan ulang program agar berlaku.' % k
        if op == 'unset' and len(r) >= 3:
            e.pop(r[2], None)
            _senv(uid, n, e)
            _audit(uid, 'env-unset', '%s %s' % (n, r[2]))
            return '%s dihapus.' % r[2]
        return 'Pakai: host env <nama> list | set KEY=VALUE | unset KEY'
    if c == 'start':
        return _host_start(uid, cwd, r)
    return HELP_HOST


def _host_start(uid, cwd, r):
    flags = [x for x in r if x.startswith('--')]
    pos = [x for x in r if not x.startswith('--')]
    nm = None
    if '--name' in r:
        i = r.index('--name')
        nm = r[i + 1] if i + 1 < len(r) else None
        pos = [x for x in pos if x != nm]
    if not pos:
        return 'Pakai: host start <bot.py|server.js|npm start> [--name nama] [--no-restart] [--autostart]'
    if pos[0] == 'npm':
        sub = pos[1:] or ['start']
        if sub[0] not in ('start', 'run') or (sub[0] == 'run' and len(sub) < 2):
            return 'Hanya: npm start atau npm run <skrip>'
        cmd, cd, base = ['npm'] + sub, cwd, 'npm-app'
    else:
        f = _safe(uid, _vp(cwd, pos[0]))
        if not f or not os.path.isfile(f):
            return 'File tidak ditemukan: %s' % pos[0]
        ext = os.path.splitext(f)[1].lower()
        rt = {'.py': 'python', '.js': 'node', '.mjs': 'node', '.cjs': 'node'}.get(ext)
        if not rt:
            return 'Hanya file .py, .js, .mjs, .cjs'
        cd = _rel(uid, os.path.dirname(f))
        cmd, base = [rt, os.path.basename(f)] + pos[1:], os.path.splitext(os.path.basename(f))[0]
    nm = (nm or base).lower().replace('.', '-').replace(' ', '-')
    if not NAME_RE.match(nm):
        return 'Nama program tidak valid (a-z, 0-9, - atau _, maks 32)'
    for t in cmd[1:]:
        if len(t) > 200 or '\x00' in t:
            return 'Argumen tidak valid'
    with _lk(uid):
        ap = _apps(uid)
        if nm not in ap and len(ap) >= LIM['apps']:
            return 'Batas %d program per akun tercapai' % LIM['apps']
        old = ap.get(nm, {})
        ap[nm] = {'name': nm, 'cwd': cd, 'cmd': cmd, 'autorestart': '--no-restart' not in flags and old.get('autorestart', True),
                  'autostart': '--autostart' in flags or bool(old.get('autostart')), 'net': old.get('net', True), 'created': old.get('created', int(time.time()))}
        _sapps(uid, ap)
    try:
        _stop(uid, nm, why='start ulang')
    except ValueError:
        pass
    x = _start(uid, nm)
    return 'Program "%s" berjalan di background (PID %d). Lihat: host logs %s' % (nm, x['pid'], nm)


def enable(uid, ack):
    d = caps(True)
    if d['blockers']:
        return False, 'Tidak bisa diaktifkan.\n' + d['message']
    if d['iso'] != 'bwrap' and not ack:
        return False, ('Isolasi kuat tidak tersedia di server ini. Program berjalan sebagai user OS yang sama dengan server, '
                       'jadi hanya jalankan kode yang kamu percaya. Untuk melanjutkan: host enable --accept-risk')
    _setstate(enabled=True, halted=False, risk_ack=bool(ack), enabled_at=int(time.time()), verdict=d['verdict'])
    _audit(uid, 'enable', 'iso=%s verdict=%s' % (d['iso'], d['verdict']))
    return True, 'Hosting aktif. ' + d['message']


def panic(uid):
    n = _stop_all('panic')
    _setstate(halted=True)
    _audit(uid, 'panic', 'stop %d' % n)
    return 'DARURAT: %d program dihentikan, auto-restart dan auto-start dimatikan. Aktifkan lagi: host enable' % n


HELP_HOST = '''host caps                       cek kemampuan server
host enable [--accept-risk]     aktifkan (wajib lolos cek)
host start <file|npm start> [--name N] [--no-restart] [--autostart]
host stop|restart|kill|logs|status <nama>   (logs: -n 100)
host ps                         daftar program + resource
host set <nama> autorestart|autostart|net on|off
host env <nama> list|set K=V|unset K
host rm <nama>                  hapus pendaftaran (file tetap)
host panic                      hentikan semua (darurat)
host disable                    matikan hosting'''

HELP = '''Perintah: help, pwd, cd, ls [-l], cat, head, tail [-n N], mkdir, touch, rm [-r], mv, cp [-r],
echo teks [> file], python file.py, node file.js (maks 30 dtk), pip install|list, npm install|ls,
zip, unzip, df, free, whoami, date, clear, host ...
Ketik "host" untuk bantuan hosting. Ini terminal terkontrol, bukan shell root.'''


def _quota_ok(uid, add=0):
    return _udisk(uid) + add <= LIM['disk'] * MB


def exec_line(uid, cwd, line, user):
    try:
        a = shlex.split(line)
    except ValueError as ex:
        return 'Sintaks salah: %s' % ex, cwd, False
    if not a:
        return '', cwd, False
    c, r = a[0], a[1:]
    if c == 'pip3':
        c = 'pip'
    try:
        import hka_perm
        dn = hka_perm.deny_cmd(c, r)
    except ImportError:
        dn = 'Modul hak akses tidak bisa dimuat.' if _state().get('perms_off') and c != 'help' else None
    if dn:
        raise ValueError(dn)
    if c in ('python', 'python3') and r[:1] in (['--version'], ['-V']):
        return 'Python ' + platform.python_version(), cwd, False
    st = _state()
    if c in ('help', '?'):
        return HELP, cwd, False
    if c == 'clear':
        return '', cwd, True
    if getattr(_TL, 'agent', False):
        if c == 'host' and r[:1] not in ([], ['caps'], ['ps'], ['logs'], ['help']):
            raise ValueError('AI Agent tidak boleh mengubah hosting. Jalankan sendiri lewat terminal.')
        _TL.netok = _TL.netok and c in ('pip', 'npm', 'git')
    if c == 'host':
        return _host(uid, cwd, r, user), cwd, False
    if not st.get('enabled'):
        return 'Hosting belum aktif. Jalankan: host caps, lalu host enable', cwd, False
    if st.get('halted'):
        return 'Hosting dihentikan darurat. Aktifkan lagi: host enable', cwd, False
    if c == 'pwd':
        return '~/' + cwd if cwd else '~', cwd, False
    if c == 'whoami':
        return (user['username'] or user['email'] or 'admin'), cwd, False
    if c == 'date':
        return time.strftime('%Y-%m-%d %H:%M:%S %Z'), cwd, False
    if c == 'uname':
        return '%s %s' % (platform.system(), platform.machine()), cwd, False
    if c == 'df':
        s = _sys()
        return 'Server: %s dipakai dari %s (bebas %s)\nAkun  : %s dari kuota %s' % (_fmt(s.get('disk_used', 0)), _fmt(s.get('disk_total', 0)), _fmt(s.get('disk_free', 0)), _fmt(_udisk(uid)), _fmt(LIM['disk'] * MB)), cwd, False
    if c == 'free':
        s = _sys()
        return 'RAM %s dipakai dari %s' % (_fmt(s['mem_used']), _fmt(s['mem_total'])), cwd, False
    if c == 'cd':
        n = _vp(cwd, r[0]) if r else ''
        p = _safe(uid, n)
        if not p or not os.path.isdir(p):
            return 'cd: folder tidak ada: %s' % (r[0] if r else ''), cwd, False
        return '', _rel(uid, p), False
    if c == 'ls':
        lg = any(x.startswith('-') and 'l' in x for x in r)
        tg = [x for x in r if not x.startswith('-')] or ['.']
        o = []
        for t in tg:
            p = _safe(uid, _vp(cwd, t))
            if not p or not os.path.exists(p):
                o.append('ls: tidak ada: %s' % t)
                continue
            if os.path.isfile(p):
                o.append(os.path.basename(p))
                continue
            for n in sorted(os.listdir(p)):
                if n == '.hka':
                    continue
                fp = os.path.join(p, n)
                isd = os.path.isdir(fp)
                o.append(('%8s  %s' % ('<dir>' if isd else _fmt(os.path.getsize(fp)), n + ('/' if isd else ''))) if lg else n + ('/' if isd else ''))
        return '\n'.join(o), cwd, False
    if c in ('cat', 'head', 'tail'):
        k = 10
        if '-n' in r:
            try:
                i = r.index('-n')
                k = max(1, min(2000, int(r[i + 1])))
                r = r[:i] + r[i + 2:]
            except Exception:
                return 'Pakai: %s [-n N] file' % c, cwd, False
        if not r:
            return 'Pakai: %s file' % c, cwd, False
        p = _safe(uid, _vp(cwd, r[0]))
        if not p or not os.path.isfile(p):
            return '%s: file tidak ada: %s' % (c, r[0]), cwd, False
        if os.path.getsize(p) > 262144 and c == 'cat':
            return 'File >256KB. Pakai head/tail.', cwd, False
        t = open(p, 'rb').read(262144)
        if b'\x00' in t:
            return 'File biner, tidak ditampilkan.', cwd, False
        ln = t.decode('utf-8', 'replace').splitlines()
        return '\n'.join(ln if c == 'cat' else (ln[:k] if c == 'head' else ln[-k:])), cwd, False
    if c == 'mkdir':
        for t in [x for x in r if not x.startswith('-')]:
            p = _safe(uid, _vp(cwd, t))
            if not p:
                return 'mkdir: path tidak valid', cwd, False
            os.makedirs(p, exist_ok=True)
        return '', cwd, False
    if c == 'touch':
        for t in r:
            p = _safe(uid, _vp(cwd, t))
            if not p:
                return 'touch: path tidak valid', cwd, False
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, 'a').close()
        return '', cwd, False
    if c == 'rm':
        rec = any(x.startswith('-') and 'r' in x for x in r)
        for t in [x for x in r if not x.startswith('-')]:
            p = _safe(uid, _vp(cwd, t))
            if not p or p == os.path.realpath(_root(uid)):
                return 'rm: tidak boleh: %s' % t, cwd, False
            if os.path.isdir(p):
                if not rec:
                    return 'rm: %s adalah folder. Pakai rm -r' % t, cwd, False
                shutil.rmtree(p, ignore_errors=True)
            elif os.path.exists(p):
                os.remove(p)
        _D.pop(('u', uid), None)
        _audit(uid, 'rm', line)
        return '', cwd, False
    if c in ('mv', 'cp'):
        t = [x for x in r if not x.startswith('-')]
        if len(t) != 2:
            return 'Pakai: %s sumber tujuan' % c, cwd, False
        s, d = _safe(uid, _vp(cwd, t[0])), _safe(uid, _vp(cwd, t[1]))
        if not s or not d or not os.path.exists(s) or s == os.path.realpath(_root(uid)):
            return '%s: path tidak valid' % c, cwd, False
        if os.path.isdir(d):
            d = os.path.join(d, os.path.basename(s))
        if c == 'cp' and not _quota_ok(uid, _dsize(s) if os.path.isdir(s) else os.path.getsize(s)):
            return 'Kuota disk habis', cwd, False
        os.makedirs(os.path.dirname(d), exist_ok=True)
        if c == 'mv':
            shutil.move(s, d)
        elif os.path.isdir(s):
            shutil.copytree(s, d)
        else:
            shutil.copy2(s, d)
        _D.pop(('u', uid), None)
        _audit(uid, c, line)
        return '', cwd, False
    if c == 'echo':
        for op in ('>>', '>'):
            if op in r:
                i = r.index(op)
                if i != len(r) - 2:
                    return 'Pakai: echo teks %s file' % op, cwd, False
                p = _safe(uid, _vp(cwd, r[i + 1]))
                if not p:
                    return 'echo: path tidak valid', cwd, False
                if not _quota_ok(uid):
                    return 'Kuota disk habis', cwd, False
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, 'a' if op == '>>' else 'w') as f:
                    f.write(' '.join(r[:i]) + '\n')
                return '', cwd, False
        return ' '.join(r), cwd, False
    if c == 'git':
        subs = ('init', 'clone', 'status', 'add', 'commit', 'branch', 'checkout', 'switch', 'merge', 'log', 'diff', 'show', 'push', 'pull', 'fetch', 'remote', 'config',
                'tag', 'stash', 'reset', 'restore', 'rm', 'mv', 'rebase', 'cherry-pick', 'revert', 'blame', 'describe', 'rev-parse', 'ls-files', 'shortlog', 'grep', 'version', '--version')
        exe = shutil.which('git')
        if not exe:
            raise ValueError('git tidak terpasang di server ini (lihat: host perms)')
        if not r or r[0] not in subs:
            raise ValueError('Pakai: git <%s> ... (opsi global seperti -c tidak diterima)' % '|'.join(subs[:12] + ('...',)))
        envx = {'GIT_TERMINAL_PROMPT': '0', 'GIT_EDITOR': 'true', 'GIT_PAGER': 'cat', 'GIT_SSH_COMMAND': 'ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new'}
        if r[0] in ('commit', 'merge', 'rebase', 'cherry-pick', 'stash', 'tag', 'pull', 'revert'):
            cw = _safe(uid, cwd)
            for key, val, ev in (('user.name', (user.get('username') or 'hka'), 'NAME'), ('user.email', '%s@hka.local' % (user.get('username') or 'hka'), 'EMAIL')):
                try:
                    ga, ge = _wrap([exe, 'config', '--get', key], cw, _env_for(uid, cw), False, _root(uid), die=True)
                    have = subprocess.run(ga, env=ge, cwd=cw, capture_output=True, text=True, timeout=5).stdout.strip()
                except Exception:
                    have = ''
                if not have:
                    envx['GIT_AUTHOR_' + ev] = envx['GIT_COMMITTER_' + ev] = val
        _audit(uid, 'run-fg', line)
        return _fg(uid, cwd, [exe] + r, 180, envx), cwd, False
    if c in ('pnpm', 'yarn', 'npx', 'cargo'):
        exe = shutil.which(c)
        if not exe:
            raise ValueError('%s tidak terpasang di server ini (lihat: host perms). Pasang di server, lalu coba lagi.' % c)
        _audit(uid, 'run-fg', line)
        return _fg(uid, cwd, [exe] + r, 300, {'YARN_CACHE_FOLDER': os.path.join(_root(uid), '.hka', 'yarn'), 'PNPM_HOME': os.path.join(_root(uid), '.hka', 'pnpm')}), cwd, False
    if c in ('python', 'python3', 'node'):
        py = c != 'node'
        okf = ('-u', '-B', '-O', '-OO', '-E', '-s', '-S', '-I', '-b', '-q') if py else ('--no-warnings', '--trace-warnings', '--enable-source-maps')
        i, pre = 0, []
        while i < len(r) and r[i] in okf:
            pre.append(r[i])
            i += 1
        if i >= len(r):
            raise ValueError('Pakai: %s [opsi] file [argumen] | %s %s' % (c, c, '-c "kode" | -m modul | --version' if py else '-e "kode" | -p "kode" | --version'))
        a0 = r[i]
        if a0 in (('-V', '--version') if py else ('-v', '--version')):
            argv = [c, a0]
        elif a0 in (('-c', '-m') if py else ('-e', '--eval', '-p', '--print')):
            if i + 1 >= len(r):
                raise ValueError('%s: opsi %s butuh argumen' % (c, a0))
            argv = [c] + pre + [a0, r[i + 1]] + r[i + 2:]
        elif a0.startswith('-'):
            raise ValueError('%s: opsi tidak didukung: %s' % (c, a0))
        else:
            f = _safe(uid, _vp(cwd, a0))
            if not f or not os.path.isfile(f):
                raise ValueError('File tidak ditemukan: %s' % a0)
            argv = [c] + pre + [os.path.relpath(f, _safe(uid, cwd))] + r[i + 1:]
        _audit(uid, 'run-fg', line)
        return _fg(uid, cwd, _mkcmd({'cmd': argv}), 30), cwd, False
    if c == 'zip':
        t = [x for x in r if not x.startswith('-')]
        if len(t) != 2:
            return 'Pakai: zip hasil.zip folder_atau_file', cwd, False
        s, d = _safe(uid, _vp(cwd, t[1])), _safe(uid, _vp(cwd, t[0]))
        if not s or not d or not os.path.exists(s):
            return 'zip: path tidak valid', cwd, False
        try:
            data = _mkzip(uid, s)
        except ValueError as ex:
            return str(ex), cwd, False
        if not _quota_ok(uid, len(data)):
            return 'Kuota disk habis', cwd, False
        os.makedirs(os.path.dirname(d), exist_ok=True)
        open(d, 'wb').write(data)
        _D.pop(('u', uid), None)
        _audit(uid, 'zip', line)
        return 'Dibuat %s (%s)' % (t[0], _fmt(len(data))), cwd, False
    if c == 'unzip':
        t = [x for x in r if x != '-d']
        if not t:
            return 'Pakai: unzip file.zip [-d folder]', cwd, False
        f = _safe(uid, _vp(cwd, t[0]))
        dest = _safe(uid, _vp(cwd, t[1])) if len(t) > 1 else _safe(uid, cwd)
        if not f or not os.path.isfile(f) or not dest:
            return 'unzip: file atau tujuan tidak valid', cwd, False
        os.makedirs(dest, exist_ok=True)
        try:
            n = _unzip(uid, dest, open(f, 'rb').read())
        except Exception as ex:
            return 'unzip gagal: %s' % ex, cwd, False
        _audit(uid, 'unzip', line)
        return '%d berkas diekstrak' % n, cwd, False
    if c == 'pip':
        py = shutil.which('python3')
        if not py:
            return 'Python tidak ada di server.', cwd, False
        tg = '.pylibs'
        if r and r[0] == 'install':
            pk = r[1:]
            if not pk:
                return 'Pakai: pip install paket... | pip install -r requirements.txt', cwd, False
            if pk[0] == '-r' and len(pk) == 2:
                p = _safe(uid, _vp(cwd, pk[1]))
                if not p or not os.path.isfile(p):
                    return 'requirements tidak ditemukan', cwd, False
                args = ['-r', os.path.relpath(p, _safe(uid, cwd))]
            elif all(PKG_PY.match(x) for x in pk):
                args = pk
            else:
                return 'Nama paket tidak valid (opsi tambahan tidak diizinkan)', cwd, False
            if not _quota_ok(uid):
                return 'Kuota disk habis', cwd, False
            _audit(uid, 'pip', line)
            return _fg(uid, cwd, [py, '-m', 'pip', 'install', '--no-cache-dir', '--disable-pip-version-check', '--target', tg] + args, 240), cwd, False
        if r and r[0] in ('list', 'freeze'):
            return _fg(uid, cwd, [py, '-m', 'pip', 'list', '--disable-pip-version-check', '--path', tg], 60), cwd, False
        return 'Pakai: pip install ... | pip list. Hapus paket: rm -r .pylibs/<nama>', cwd, False
    if c == 'npm':
        nb = shutil.which('npm')
        if not nb:
            return 'npm tidak ada di server.', cwd, False
        if r and r[0] in ('install', 'i'):
            pk = r[1:]
            if not all(PKG_JS.match(x) for x in pk):
                return 'Nama paket tidak valid (opsi tambahan tidak diizinkan)', cwd, False
            if not _quota_ok(uid):
                return 'Kuota disk habis', cwd, False
            _audit(uid, 'npm', line)
            return _fg(uid, cwd, [nb, 'install', '--no-audit', '--no-fund'] + pk, 300), cwd, False
        if r and r[0] in ('ls', 'list'):
            return _fg(uid, cwd, [nb, 'ls', '--depth=0'], 60), cwd, False
        return 'Pakai: npm install [paket...] | npm ls. Menjalankan: host start npm start', cwd, False
    return '%s: perintah tidak dikenal. Ketik help' % c, cwd, False


# ---------- Flask ----------
def _pdeny(key):
    try:
        import hka_perm
        return hka_perm.deny(key)
    except ImportError:   # modul hilang: pencabutan yang sudah ada tetap ditegakkan
        return 'Modul hak akses tidak bisa dimuat.' if key in (_state().get('perms_off') or {}) else None


def _pty_state():
    try:
        import hka_pty
        return hka_pty.state()
    except Exception:
        return {'ok': False, 'why': 'hka_pty.py tidak dimuat. Unggah berkasnya ke folder yang sama dengan hka_host.py.'}


def is_admin(u):
    if not ADMINS:
        return False
    def f(k):
        try:
            return u[k]
        except Exception:
            return None
    # username dipilih sendiri oleh pengguna => TIDAK boleh jadi dasar hak admin; email hanya bila sudah terverifikasi provider
    ks = ['id:%s' % u['id']] + ([f('email')] if f('email_ok') else [])
    return any(k and str(k).lower() in ADMINS for k in ks)


def attach(bp, user_fn, err):
    os.makedirs(HOME, exist_ok=True)
    threading.Thread(target=_heartbeat, daemon=True).start()
    threading.Thread(target=_monitor, daemon=True).start()

    def auth(need_enabled=True, rate='api', n=120, per=60, perm=None):
        def deco(f):
            @wraps(f)
            def w(*a, **k):
                u = user_fn()
                if not u:
                    return err('Belum masuk', 401)
                if not is_admin(u):
                    return err('Fitur ini hanya untuk pemilik/admin.', 403)
                if not _rl(u['id'], rate, n, per):
                    return err('Terlalu banyak permintaan. Tunggu sebentar.', 429)
                if need_enabled and not _state().get('enabled'):
                    return err('Hosting belum aktif. Jalankan cek kompatibilitas dan aktifkan.', 409)
                if perm:
                    dn = _pdeny(perm)
                    if dn:
                        return err(dn, 403)
                return f(u, *a, **k)
            return w
        return deco

    try:
        import hka_pty
        hka_pty.attach(bp, auth, err)
    except Exception as ex:
        print('hka_pty tidak dimuat:', ex)
    try:
        import hka_perm
        hka_perm.attach(bp, auth, err)
    except Exception as ex:
        print('hka_perm tidak dimuat:', ex)

    @bp.route('/api/host/caps')
    def h_caps():
        u = user_fn()
        if not u:
            return err('Belum masuk', 401)
        if not is_admin(u):
            return jsonify(admin=False, reason='Hanya pemilik/admin. Atur env HKA_ADMIN di server.' if ADMINS else 'HKA_ADMIN belum diisi di server, fitur nonaktif.')
        if not _rl(u['id'], 'caps', 20, 60):
            return err('Terlalu banyak permintaan.', 429)
        s = _state()
        import hka_perm
        return jsonify(admin=True, enabled=bool(s.get('enabled')), halted=bool(s.get('halted')), caps=caps(request.args.get('fresh') == '1'), pty=_pty_state(), policy=hka_perm.policy())

    @bp.route('/api/host/enable', methods=['POST'])
    @auth(False, 'ctl', 10, 60)
    def h_enable(u):
        d = request.get_json(silent=True) or {}
        ok, msg = enable(u['id'], bool(d.get('ack')))
        return (jsonify(ok=True, message=msg) if ok else (jsonify(error=msg, needs_ack='accept-risk' in msg), 409))

    @bp.route('/api/host/panic', methods=['POST'])
    @auth(False, 'ctl', 10, 60)
    def h_panic(u):
        return jsonify(ok=True, message=panic(u['id']))

    @bp.route('/api/host/disable', methods=['POST'])
    @auth(False, 'ctl', 10, 60)
    def h_disable(u):
        n = _stop_all('disable')
        _setstate(enabled=False)
        _audit(u['id'], 'disable', 'stop %d' % n)
        return jsonify(ok=True, message='Hosting dimatikan. %d program dihentikan.' % n)

    @bp.route('/api/host/presence', methods=['POST'])
    @auth(True, 'pres', 30, 60)
    def h_presence(u):
        d = request.get_json(silent=True) or {}
        return jsonify(ok=True, resumed=_ping(u['id'], bool(d.get('off'))))

    @bp.route('/api/host/ps')
    @auth(perm='diagnostics')
    def h_ps(u):
        return jsonify(ps_data(u['id']))

    @bp.route('/api/host/exec', methods=['POST'])
    @auth(False, 'exec', 60, 60, perm='terminal')
    def h_exec(u):
        d = request.get_json(silent=True) or {}
        line = str(d.get('line') or '')[:2000]
        cwd = str(d.get('cwd') or '')
        if _safe(u['id'], cwd) is None:
            cwd = ''
        _TL.agent = bool(d.get('agent'))
        _TL.netok = _TL.agent and d.get('approved') is True
        try:
            out, ncwd, clr = exec_line(u['id'], cwd, line, u)
        except ValueError as ex:
            out, ncwd, clr = str(ex), cwd, False
        except Exception as ex:
            out, ncwd, clr = 'Error: %s' % ex, cwd, False
        finally:
            _TL.agent = _TL.netok = False
        if line.split()[:1] and line.split()[0] == 'host' and 'env' in line.split()[:3] and ' set ' in line:
            line = re.sub(r'(set\s+\S+?=).*', r'\1***', line)
        _audit(u['id'], 'exec', line)
        return jsonify(out=_cap(out), cwd=ncwd, clear=clr)

    @bp.route('/api/host/exec_stream', methods=['POST'])
    @auth(False, 'exec', 60, 60, perm='terminal')
    def h_exec_stream(u):
        d = request.get_json(silent=True) or {}
        line = str(d.get('line') or '')[:2000]
        cwd = str(d.get('cwd') or '')
        if _safe(u['id'], cwd) is None:
            cwd = ''
        sk, res, uid = _Sink(), {}, u['id']

        def work():
            _TL.sk = sk
            _TL.agent = bool(d.get('agent'))
            _TL.netok = _TL.agent and d.get('approved') is True
            try:
                res['r'] = exec_line(uid, cwd, line, u)
            except ValueError as ex:
                res['r'], res['bad'] = (str(ex), cwd, False), 1
            except Exception as ex:
                res['r'], res['bad'] = ('Error: %s' % ex, cwd, False), 1
            finally:
                _TL.sk = None
                sk.q.put(None)

        al = line
        if al.split()[:1] and al.split()[0] == 'host' and 'env' in al.split()[:3] and ' set ' in al:
            al = re.sub(r'(set\s+\S+?=).*', r'\1***', al)
        _audit(uid, 'exec', al)
        threading.Thread(target=work, daemon=True).start()

        def gen():
            try:
                while True:
                    try:
                        t = sk.q.get(timeout=2)
                    except queue.Empty:
                        yield '{"k":1}\n'
                        continue
                    if t is None:
                        break
                    yield json.dumps({'e': t[1]} if isinstance(t, tuple) else {'o': t}) + '\n'
                out, ncwd, clr = res.get('r', ('', cwd, False))
                rc = sk.rc or (1 if res.get('bad') else (127 if 'perintah tidak dikenal' in out else 0))
                yield json.dumps({'o': _cap(out), 'cwd': ncwd, 'clear': clr, 'rc': rc, 'done': 1}) + '\n'
            finally:
                sk.stop.set()
        return Response(gen(), mimetype='application/x-ndjson', headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})

    @bp.route('/api/host/fs')
    @auth(perm='file_explorer')
    def h_fs(u):
        p = _safe(u['id'], request.args.get('path', ''))
        if not p or not os.path.isdir(p):
            return err('Folder tidak ada', 404)
        o = []
        for n in sorted(os.listdir(p), key=lambda z: (not os.path.isdir(os.path.join(p, z)), z.lower())):
            if n == '.hka':
                continue
            fp = os.path.join(p, n)
            o.append({'n': n, 'd': os.path.isdir(fp), 's': 0 if os.path.isdir(fp) else os.path.getsize(fp)})
        return jsonify(path=_rel(u['id'], p), items=o)

    @bp.route('/api/host/file', methods=['GET', 'PUT'])
    @auth(perm='file_explorer')
    def h_file(u):
        if request.method == 'GET':
            p = _safe(u['id'], request.args.get('path', ''))
            if not p or not os.path.isfile(p):
                return err('File tidak ada', 404)
            if os.path.getsize(p) > 1048576:
                return err('File >1MB tidak bisa dibuka di editor', 413)
            b = open(p, 'rb').read()
            if b'\x00' in b:
                return err('File biner', 415)
            return jsonify(content=b.decode('utf-8', 'replace'))
        d = request.get_json(silent=True) or {}
        p = _safe(u['id'], d.get('path', ''))
        c = d.get('content')
        if not p or p == os.path.realpath(_root(u['id'])) or not isinstance(c, str):
            return err('Path atau isi tidak valid')
        if len(c.encode()) > 2 * MB:
            return err('File terlalu besar (maks 2MB lewat editor)', 413)
        if not _quota_ok(u['id'], len(c.encode())):
            return err('Kuota disk habis', 413)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', newline='') as f:
            f.write(c)
        _D.pop(('u', u['id']), None)
        _audit(u['id'], 'write', _rel(u['id'], p))
        return jsonify(ok=True)

    @bp.route('/api/host/fsop', methods=['POST'])
    @auth(perm='file_explorer')
    def h_fsop(u):
        d = request.get_json(silent=True) or {}
        op = d.get('op')
        p = _safe(u['id'], d.get('path', ''))
        root = os.path.realpath(_root(u['id']))
        if not p or p == root:
            return err('Path tidak valid')
        if op == 'mkdir':
            os.makedirs(p, exist_ok=True)
        elif op == 'rm':
            if os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
            elif os.path.exists(p):
                os.remove(p)
        elif op == 'mv':
            t = _safe(u['id'], d.get('to', ''))
            if not t or t == root or not os.path.exists(p):
                return err('Tujuan tidak valid')
            os.makedirs(os.path.dirname(t), exist_ok=True)
            shutil.move(p, t)
        else:
            return err('Operasi tidak dikenal')
        _D.pop(('u', u['id']), None)
        _audit(u['id'], 'fs-' + str(op), _rel(u['id'], p))
        return jsonify(ok=True)

    @bp.route('/api/host/sync', methods=['POST'])
    @auth(True, 'sync', 60, 60, perm='file_explorer')
    def h_sync(u):
        d = request.get_json(silent=True) or {}
        root = str(d.get('root') or 'workspace')
        fl = d.get('files') or {}
        dl = d.get('delete') or []
        if not isinstance(fl, dict) or len(fl) > 2000 or not isinstance(dl, list):
            return err('Data sinkron tidak valid')
        tot = sum(len(v.encode()) for v in fl.values() if isinstance(v, str))
        if tot > 30 * MB or not _quota_ok(u['id'], tot):
            return err('Terlalu besar atau kuota disk habis', 413)
        w = sk = 0
        for rp, c in fl.items():
            p = _safe(u['id'], root + '/' + str(rp))
            if not p or not isinstance(c, str) or len(c) > 2 * MB or p == os.path.realpath(_root(u['id'])):
                sk += 1
                continue
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, 'w', newline='') as f:
                f.write(c)
            w += 1
        for rp in dl[:2000]:
            p = _safe(u['id'], root + '/' + str(rp))
            if p and os.path.isfile(p):
                os.remove(p)
        _D.pop(('u', u['id']), None)
        _audit(u['id'], 'sync', 'tulis %d, hapus %d' % (w, len(dl)))
        return jsonify(ok=True, written=w, skipped=sk)

    @bp.route('/api/host/pull')
    @auth(perm='file_explorer')
    def h_pull(u):
        files, sk = _pull(u['id'], request.args.get('path', 'workspace'))
        return jsonify(files=files, skipped=sk)

    @bp.route('/api/host/upload', methods=['POST'])
    @auth(True, 'upl', 20, 60, perm='upload')
    def h_upload(u):
        d = request.get_json(silent=True) or {}
        try:
            data = base64.b64decode(d.get('b64') or '', validate=False)
        except Exception:
            return err('Data tidak valid')
        name = os.path.basename(str(d.get('name') or 'berkas')).replace('\x00', '')[:100]
        dest = _safe(u['id'], d.get('path', ''))
        if not dest or not name or len(data) > 48 * MB:
            return err('Path atau ukuran tidak valid', 413)
        os.makedirs(dest, exist_ok=True)
        if d.get('extract') and name.lower().endswith('.zip'):
            try:
                n = _unzip(u['id'], dest, data)
            except (ValueError, zipfile.BadZipFile) as ex:
                return err('ZIP gagal: %s' % ex)
            except Exception as ex:   # detail internal (path/OS) tidak dikirim ke klien
                print('[host] unzip gagal: %s' % type(ex).__name__, flush=True)
                return err('ZIP gagal diproses.')
            _audit(u['id'], 'upload-zip', '%s -> %d berkas' % (name, n))
            return jsonify(ok=True, message='%d berkas diekstrak' % n)
        t = _safe(u['id'], _rel(u['id'], dest) + '/' + name)
        if not t or not _quota_ok(u['id'], len(data)):
            return err('Path tidak valid atau kuota habis', 413)
        open(t, 'wb').write(data)
        _D.pop(('u', u['id']), None)
        _audit(u['id'], 'upload', name)
        return jsonify(ok=True, message='Terunggah: ' + name)

    @bp.route('/api/host/zip')
    @auth(True, 'zip', 20, 60, perm='upload')
    def h_zip(u):
        p = _safe(u['id'], request.args.get('path', ''))
        if not p or not os.path.exists(p):
            return err('Path tidak ada', 404)
        try:
            data = _mkzip(u['id'], p)
        except ValueError as ex:
            return err(str(ex), 413)
        nm = (os.path.basename(p) or 'host') + '.zip'
        _audit(u['id'], 'zip-unduh', nm)
        return jsonify(name=nm, b64=base64.b64encode(data).decode())

    @bp.route('/api/host/env', methods=['GET', 'PUT'])
    @auth(perm='server')
    def h_env(u):
        n = (request.args.get('name') if request.method == 'GET' else (request.get_json(silent=True) or {}).get('name')) or ''
        if n not in _apps(u['id']):
            return err('Program tidak ada', 404)
        e = _renv(u['id'], n)
        if request.method == 'PUT':
            d = request.get_json(silent=True) or {}
            for k, v in (d.get('set') or {}).items():
                if not ENV_RE.match(k) or ENV_BAN.match(k):
                    return err('Nama variabel tidak boleh: %s' % k)
                e[k] = str(v)[:4096]
            for k in d.get('unset') or []:
                e.pop(k, None)
            _senv(u['id'], n, e)
            _audit(u['id'], 'env', '%s set=%s unset=%s' % (n, list((d.get('set') or {}).keys()), d.get('unset')))
        return jsonify(keys=sorted(e.keys()))

    @bp.route('/api/host/logs')
    @auth(perm='diagnostics')
    def h_logs(u):
        n = request.args.get('name', '')
        if n not in _apps(u['id']):
            return err('Program tidak ada', 404)
        try:
            k = max(1, min(500, int(request.args.get('n', 120))))
        except Exception:
            k = 120
        return jsonify(log=_logs(u['id'], n, k))

    @bp.route('/api/host/audit')
    @auth(False, 'audit', 20, 60, perm='diagnostics')
    def h_audit(u):
        o = []
        try:
            for ln in open(os.path.join(HOME, 'audit.log')).read().splitlines()[-150:]:
                o.append(json.loads(ln))
        except Exception:
            pass
        return jsonify(items=o[::-1])
