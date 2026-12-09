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
import fnmatch, html as html_mod, http.client, ipaddress, ssl, urllib.parse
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
    o = []
    try:
        for x in os.listdir('/proc'):
            if x.isdigit():
                s = _stat(int(x))
                if s and s['pgrp'] == pgid and s['state'] != 'Z':
                    s['pid'] = int(x)
                    o.append(s)
    except Exception:
        pass
    return o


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


def _wrap(argv, cwd, env, net=True, root=None, tty=False):
    if _iso() == 'bwrap':
        b = ['bwrap', '--unshare-pid', '--unshare-ipc', '--unshare-uts'] + (['--die-with-parent'] if tty else ['--new-session']) + ['--ro-bind', '/usr', '/usr']
        for p in ('/lib', '/lib64', '/bin', '/sbin', '/etc/ssl', '/etc/ca-certificates', '/etc/resolv.conf', '/etc/hosts', '/etc/alternatives'):
            if os.path.exists(p):
                b += ['--ro-bind', p, p]
        b += ['--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp', '--bind', cwd, cwd, '--chdir', cwd, '--clearenv']
        if root:
            b += ['--bind', os.path.join(root, '.hka', 'npm'), os.path.join(root, '.hka', 'npm')]
        if not net:
            b += ['--unshare-net']
        for k, v in env.items():
            b += ['--setenv', k, v]
        return b + argv, {'PATH': env['PATH']}
    return argv, env


def _iso():
    if 'm' in _ISO:
        return _ISO['m']
    m = 'rlimit'
    try:
        if shutil.which('bwrap'):
            _ISO['m'] = 'rlimit'
            td = os.path.join(HOME, '.probe')
            os.makedirs(td, exist_ok=True)
            env = {'PATH': _paths_env(), 'HOME': td}
            _ISO['m'] = 'bwrap'
            a, e = _wrap([sys.executable, '-c', 'print(1)'], td, env, True)
            r = subprocess.run(a, env=e, capture_output=True, timeout=10, cwd=td)
            m = 'bwrap' if r.returncode == 0 and r.stdout.strip() == b'1' else 'rlimit'
    except Exception:
        m = 'rlimit'
    _ISO['m'] = m
    return m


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
    a, e = _wrap(argv, cwd, env, cfg.get('net', True), _root(uid))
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
    add('iso', 'Isolasi kuat (bwrap: pid/mount namespace)', iso == 'bwrap', 'aktif' if iso == 'bwrap' else 'tidak tersedia: program berjalan sebagai user OS yang sama dengan server')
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


def _fg_live(p, sk, timeout):
    dec = codecs.getincrementaldecoder('utf-8')('replace')
    fd = p.stdout.fileno()
    t0, tot, note = time.time(), 0, ''
    while True:
        if sk.stop.is_set():
            note = '\n^C'
            break
        left = timeout - (time.time() - t0)
        if left <= 0:
            note = '\n[dihentikan: melewati %ds. Untuk proses panjang pakai: host start]' % timeout
            break
        if select.select([fd], [], [], min(left, 0.2))[0]:
            b = os.read(fd, 4096)
            if not b:
                break
            tot += len(b)
            if tot <= 600000:
                t = dec.decode(b)
                if t:
                    sk.q.put(t)
            elif tot - len(b) <= 600000:
                sk.q.put('\n…(dipotong)')
        elif p.poll() is not None:
            break
    if note:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except Exception:
            pass
    try:
        p.wait(timeout=5)
    except Exception:
        pass
    if not note and p.returncode not in (0, None):
        note = '\n[kode keluar %s]' % p.returncode
    if note:
        sk.q.put(note)
    try:
        p.stdout.close()
    except Exception:
        pass
    return ''


def _fg(uid, cwd, argv, timeout=30, extra=None):
    cw = _safe(uid, cwd)
    env = _env_for(uid, cw, extra)
    a, e = _wrap(argv, cw, env, True, _root(uid))
    try:
        sd = getattr(_TL, 'stdin', None)
        p = subprocess.Popen(a, cwd=cw, env=e, stdin=subprocess.PIPE if sd else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        _limits(p.pid)
        sk = getattr(_TL, 'sk', None)
        if sk is not None:
            if sd:
                def _wr():
                    try:
                        p.stdin.write(sd)
                        p.stdin.close()
                    except Exception:
                        pass
                threading.Thread(target=_wr, daemon=True).start()
            return _fg_live(p, sk, timeout)
        try:
            out, _ = p.communicate(input=sd or None, timeout=timeout)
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


# ---------- Agent: kebijakan izin, klasifikasi perintah, alat dev ----------
# Dipakai hanya bila permintaan membawa agent=true (dari loop Agent di editor).
# Terminal biasa milik admin tidak berubah.
POL_DEF = {'ws': 'ok', 'dep': 'ask', 'srv': 'ask', 'cfg': 'ask', 'net': 'ask', 'del': 'ask',
           'out': 'no', 'sec': 'no', 'acc': 'no', 'db': 'no'}
POL_LBL = {'ws': 'Workspace proyek', 'dep': 'Instal dependencies', 'srv': 'Menjalankan server',
           'cfg': 'Edit konfigurasi proyek', 'net': 'Akses internet', 'del': 'Hapus file proyek',
           'out': 'File di luar workspace', 'sec': 'API key dan secrets', 'acc': 'Akun dan layanan eksternal',
           'db': 'Hapus database'}
SEC_RE = re.compile(r'(^|/)(\.env(\..*)?|[^/]*\.(pem|key|p12|pfx|jks|keystore)|id_(rsa|ed25519|ecdsa|dsa)(\.pub)?|\.npmrc|\.netrc|\.pypirc|\.git-credentials|credentials(\.json)?|secrets?(\.[A-Za-z]+)?|service-?account[^/]*\.json|\.git(/.*)?)$', re.I)
CFG_RE = re.compile(r'(^|/)(package(-lock)?\.json|pnpm-lock\.yaml|yarn\.lock|tsconfig[^/]*\.json|jsconfig\.json|pyproject\.toml|requirements[^/]*\.txt|setup\.(py|cfg)|Pipfile(\.lock)?|Dockerfile[^/]*|docker-compose[^/]*\.ya?ml|[^/]*\.config\.(js|cjs|mjs|ts)|\.eslintrc[^/]*|\.prettierrc[^/]*|\.babelrc|\.gitignore|\.gitattributes|Makefile|\.github/.*)$', re.I)
DB_FILE_RE = re.compile(r'(\.(db|sqlite|sqlite3|sql|rdb)$|(^|/)prisma/(migrations|schema\.prisma)(/|$)|(^|/)migrations(/|$))', re.I)
DB_CMD_RE = re.compile(r'\b(drop\s+(database|table|schema)|truncate\s+table|delete\s+from|flushall|flushdb|dropdb|migrate\s+reset|db\s+push|db\s+execute)\b', re.I)
INST_SUB = ('install', 'i', 'add', 'ci', 'update')
NPX_OK = ('prettier', 'eslint', 'tsc', 'jest', 'vitest', 'mocha', 'playwright', 'stylelint')
GIT_OK = {'status', 'diff', 'log', 'show', 'branch', 'checkout', 'switch', 'add', 'commit', 'merge', 'init', 'restore',
          'stash', 'rev-parse', 'blame', 'remote', 'clone', 'pull', 'fetch', 'push', 'tag', 'reset', 'rm', 'mv', 'ls-files'}
GIT_BAD = {'-c', '-C', '--exec-path', '--git-dir', '--work-tree', '--upload-pack', '--receive-pack', '--exec', '--ext-diff',
           '--textconv', '--output', '--open-files-in-pager', '--config', '--template', '--separate-git-dir', '--reference',
           '--reference-if-able', '--recurse-submodules', '--recursive', '--no-index', '-F', '--file', '--bundle-uri',
           '--server-option', '--push-option', '-O', '--super-prefix', '--namespace', '--paginate'}
GIT_INTER = {'-p', '--patch', '-i', '--interactive', '-e', '--edit'}
GIT_CFG_BAD = re.compile(r'(?im)^\s*(\[\s*(filter|alias|include|includeif|credential|difftool|mergetool|url|diff\s|merge\s)|(fsmonitor|sshcommand|hookspath|pager|editor|askpass|gitproxy|textconv|external|helper|program|command|cmd|smudge|clean|process|uploadpack|receivepack|insteadof|pushinsteadof|driver|proxy|sslcainfo|templatedir)\s*=)')
HELP_AGENT = '''Alat tambahan:
grep [-rniwFEclv] [-A/-B/-C N] [-m N] pola [path...]   cari teks (berkas rahasia dilewati)
find [path] [-name pola] [-type f|d] [-maxdepth N]
symbol NAMA [path]   cari definisi (pencarian teks, bukan LSP)   refs NAMA [path]   cari pemakaian
check berkas...      diagnostik sintaks: .js (node --check), .py (compile), .json
fmt [--check] berkas...   .py (black bila terpasang), .json, .js/.ts/.css/.html/.md (prettier lokal)
test [path]          npm test, atau pytest / unittest
npx prettier|eslint|tsc|jest|vitest|mocha|playwright|stylelint ...   hanya yang terpasang lokal
npm test | npm run NAMA | npm ci
fetch URL [--raw]    ambil halaman web (hanya publik, atau localhost port programmu yang berjalan)
git status|diff|log|show|branch|checkout|switch|add|commit|merge|init|restore|stash|reset|rm|mv|tag|blame|remote|clone|pull|fetch|push'''


def _er(m):
    return str(m) + '\n[kode keluar 1]'


def _policy():
    p = dict(POL_DEF)
    try:
        for k, v in (_state().get('policy') or {}).items():
            if k in p and v in ('ok', 'ask', 'no'):
                p[k] = v
    except Exception:
        pass
    return p


def _agent_exec_ok():
    return _iso() == 'bwrap' or E('HKA_AGENT_ALLOW_NOISO') == '1'


def _in_ws(uid, p):
    w = os.path.realpath(os.path.join(_root(uid), 'workspace'))
    return p == w or p.startswith(w + os.sep)


def _flag(t):
    return t.startswith('-') and len(t) > 1


_GREP_CL = set('rnilwFEcvHhIs')


def _grep_args(r):
    opts, pat, paths, i = [], None, [], 0
    while i < len(r):
        t = r[i]
        if t == '--':
            rest = r[i + 1:]
            if pat is None and rest:
                pat, rest = rest[0], rest[1:]
            paths += rest
            break
        if _flag(t):
            if t in ('-A', '-B', '-C', '-m') and i + 1 < len(r) and re.match(r'^\d{1,3}$', r[i + 1]):
                opts += [t, r[i + 1]]
                i += 2
                continue
            if re.match(r'^-[ABCm]\d{1,3}$', t) or re.match(r'^--(include|exclude)=[A-Za-z0-9_.*?\[\]-]{1,60}$', t):
                opts.append(t)
            elif not t.startswith('--') and all(ch in _GREP_CL for ch in t[1:]):
                opts.append(t)
            else:
                raise ValueError('grep: opsi tidak didukung: %s' % t[:30])
        elif pat is None:
            pat = t
        else:
            paths.append(t)
        i += 1
    if pat is None:
        raise ValueError('Pakai: grep [-rniwFE] pola [path...]')
    return opts, pat, paths


def _ftoks(c, r):
    pos = [t for t in r if not _flag(t)]
    if c in ('ls', 'cat', 'head', 'tail', 'mkdir', 'touch', 'rm', 'cd', 'zip', 'unzip', 'mv', 'cp', 'check', 'fmt', 'python', 'python3', 'node', 'test'):
        return pos
    if c == 'npx':
        return pos[1:]
    if c == 'echo':
        for op in ('>>', '>'):
            if op in r:
                i = r.index(op)
                return r[i + 1:i + 2]
        return []
    if c == 'grep':
        try:
            return _grep_args(r)[2]
        except ValueError:
            return []
    if c == 'find':
        return r[:1] if r and not _flag(r[0]) else []
    if c in ('symbol', 'refs'):
        return pos[1:]
    if c == 'git':
        o = list(r[r.index('--') + 1:]) if '--' in r else []
        o += [t for t in pos if t.startswith(('/', '~'))]
        if r[:1] == ['clone']:
            o += pos[2:3]
        return o
    return []


def _git_vals(r):
    """Token git yang nilai pesan (-m) dan bukan berkas."""
    pos, i = [], 0
    while i < len(r):
        t = r[i]
        if t in ('-m', '--message') or (re.match(r'^-[A-Za-z]+m$', t)):
            i += 2
            continue
        if not _flag(t):
            pos.append(t)
        i += 1
    return pos


def _classify(uid, cwd, line):
    """Kembalikan (kategori->alasan, perlu_iso)."""
    cats = {}

    def add(k, why):
        cats.setdefault(k, why)
    try:
        a = shlex.split(line)
    except ValueError:
        return {'out': 'sintaks tidak valid'}, False
    if not a:
        return {}, False
    c, r = a[0], a[1:]
    if c == 'pip3':
        c = 'pip'
    pos = [t for t in r if not _flag(t)]
    ft = _ftoks(c, r)
    for t in ft:
        bad = t.startswith(('/', '~')) or '\x00' in t
        if not bad:
            p = _safe(uid, _vp(cwd, t))
            bad = p is None or not _in_ws(uid, p)
        if bad:
            add('out', 'path di luar workspace: %s' % t[:60])
    st = _git_vals(r) if c == 'git' else ft
    for t in st:
        for piece in re.split(r'[:=]', t):
            if SEC_RE.search(piece.replace('\\', '/')):
                add('sec', 'berkas rahasia: %s' % t[:60])
    if c == 'rm':
        add('del', 'hapus file')
    if c in ('mv', 'cp', 'touch', 'rm', 'echo', 'unzip'):
        for t in ft:
            tt = t.replace('\\', '/')
            if CFG_RE.search(tt):
                add('cfg', 'ubah konfigurasi: %s' % t[:60])
            if DB_FILE_RE.search(tt) and c in ('mv', 'rm'):
                add('db', 'berkas database: %s' % t[:60])
        if c == 'unzip':
            add('cfg', 'unzip dapat menimpa berkas konfigurasi')
    if c in ('pip', 'npm') and r[:1] and r[0] in INST_SUB:
        add('dep', 'instal dependencies')
        add('net', 'unduh paket dari internet')
    if c == 'fetch':
        add('net', 'akses internet')
    if c == 'host':
        s = r[0] if r else ''
        if s in ('start', 'restart', 'stop', 'kill'):
            add('srv', 'host %s' % s)
        elif s == 'rm':
            add('del', 'hapus pendaftaran program')
        elif s == 'set':
            add('cfg', 'ubah pengaturan program')
        elif s == 'env':
            add('sec', 'variabel lingkungan program')
        elif s in ('enable', 'disable', 'panic'):
            add('acc', 'kontrol layanan hosting')
    if c == 'git':
        s = pos[0] if pos else ''
        if s in ('clone', 'pull', 'fetch'):
            add('net', 'git %s' % s)
        if s == 'push':
            add('net', 'git push')
            add('acc', 'git push mengubah layanan eksternal')
        if s == 'remote' and any(x in r for x in ('add', 'set-url', 'remove', 'rename')):
            add('cfg', 'ubah remote git')
        if (s in ('reset', 'restore', 'rm') or (s == 'checkout' and ('--' in r or '.' in pos or '-f' in r or '--force' in r))
                or (s == 'switch' and ('-f' in r or '--force' in r or '--discard-changes' in r))
                or (s == 'branch' and any(x in r for x in ('-d', '-D', '--delete')))
                or (s == 'stash' and any(x in r for x in ('drop', 'clear')))):
            add('del', 'git %s dapat membuang perubahan' % s)
    if c in ('npm', 'npx', 'host', 'pip', 'node', 'python', 'python3', 'test', 'fmt') and DB_CMD_RE.search(' '.join(r)):
        add('db', 'perintah database destruktif')
    iso = (c in ('python', 'python3', 'node', 'npx', 'test', 'fmt')
           or (c == 'npm' and r[:1] and r[0] in INST_SUB + ('run', 'run-script', 'test'))
           or (c == 'pip' and r[:1] == ['install'])
           or (c == 'host' and r[:1] and r[0] in ('start', 'restart')))
    return cats, bool(iso)


def _agent_gate(uid, cwd, line, approved):
    cats, iso = _classify(uid, cwd, line)
    pol = _policy()
    if iso and not _agent_exec_ok():
        return {'blocked': True, 'cats': ['iso'], 'msg': 'Diblokir: server tanpa isolasi bwrap tidak boleh menjalankan kode proyek dari agent. Jalankan manual di terminal Host, atau pasang bwrap.'}
    bl = [k for k in cats if pol.get(k) == 'no']
    if bl:
        return {'blocked': True, 'cats': bl, 'msg': 'Diblokir kebijakan izin (%s): %s. Operasi ini tidak bisa dijalankan agent, meski disetujui.' % (', '.join(POL_LBL[k] for k in bl), '; '.join(cats[k] for k in bl))}
    ak = [k for k in cats if pol.get(k) == 'ask']
    if ak and not approved:
        return {'ask': True, 'cats': ak, 'msg': 'Perlu persetujuan (%s): %s' % (', '.join(POL_LBL[k] for k in ak), '; '.join(cats[k] for k in ak))}
    return None


# ---- util jaringan aman (SSRF) ----
def _is_pub(ip):
    try:
        a = ipaddress.ip_address(ip.split('%')[0])
    except ValueError:
        return False
    if getattr(a, 'ipv4_mapped', None):
        a = a.ipv4_mapped
    return a.is_global and not a.is_multicast


def _ips(host, port=443):
    try:
        return sorted({x[4][0] for x in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})
    except Exception:
        return []


def _pub_host(host):
    ips = _ips(host)
    return bool(ips) and all(_is_pub(i) for i in ips)


def _app_ports(uid):
    inodes = set()
    try:
        for n in list(_apps(uid)):
            run = _run(uid, n) or {}
            if not _alive(run):
                continue
            for m in _members(run.get('pgid') or 0):
                d = '/proc/%d/fd' % m['pid']
                for fd in os.listdir(d):
                    try:
                        lk = os.readlink(os.path.join(d, fd))
                    except OSError:
                        continue
                    if lk.startswith('socket:['):
                        inodes.add(lk[8:-1])
    except Exception:
        return set()
    ports = set()
    for f in ('/proc/net/tcp', '/proc/net/tcp6'):
        try:
            lines = open(f).read().split('\n')[1:]
        except OSError:
            continue
        for ln in lines:
            x = ln.split()
            if len(x) > 9 and x[3] == '0A' and x[9] in inodes:
                try:
                    ports.add(int(x[1].rsplit(':', 1)[1], 16))
                except ValueError:
                    pass
    return ports


def _http_get(uid, url, raw=False, maxb=400000):
    hops = 0
    while True:
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ('http', 'https') or not u.hostname or u.username or u.password:
            return _er('fetch: URL tidak valid (hanya http/https, tanpa user:pass)')
        host, https = u.hostname, u.scheme == 'https'
        try:
            port = u.port or (443 if https else 80)
        except ValueError:
            return _er('fetch: port tidak valid')
        if host in ('localhost', '127.0.0.1', '::1'):
            ap = _app_ports(uid)
            if https or port not in ap:
                return _er('fetch: localhost hanya untuk port programmu yang sedang berjalan (http). Port aktif: %s' % (', '.join(map(str, sorted(ap))) or 'tidak ada'))
            ip = '127.0.0.1'
        else:
            ips = _ips(host, port)
            if not ips or not all(_is_pub(i) for i in ips):
                return _er('fetch: host ditolak (bukan alamat internet publik)')
            ip = ips[0]
        try:
            sock = socket.create_connection((ip, port), timeout=15)
            if https:
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
            cn = (http.client.HTTPSConnection if https else http.client.HTTPConnection)(host, port, timeout=15)
            cn.sock = sock
            cn.request('GET', (u.path or '/') + ('?' + u.query if u.query else ''), headers={'User-Agent': 'HKA-Agent/1', 'Accept': 'text/*,application/json;q=0.9,*/*;q=0.1', 'Accept-Encoding': 'identity'})
            resp = cn.getresponse()
            if resp.status in (301, 302, 303, 307, 308) and resp.getheader('Location'):
                url = urllib.parse.urljoin(url, resp.getheader('Location'))
                cn.close()
                hops += 1
                if hops > 3:
                    return _er('fetch: terlalu banyak pengalihan')
                continue
            ct = (resp.getheader('Content-Type') or '').lower()
            head = 'HTTP %d %s\n' % (resp.status, url[:200])
            if ct and not re.match(r'(text/|application/(json|xml|javascript|x-javascript|xhtml\+xml|ld\+json)|image/svg\+xml)', ct):
                cn.close()
                return head + '[tipe konten %s tidak ditampilkan]' % ct.split(';')[0][:60]
            buf, t0 = b'', time.time()
            while len(buf) <= maxb and time.time() - t0 < 20:
                b = resp.read(16384)
                if not b:
                    break
                buf += b
            cn.close()
            cut = len(buf) > maxb
            m = re.search(r'charset=([\w-]+)', ct)
            try:
                txt = buf[:maxb].decode(m.group(1) if m else 'utf-8', 'replace')
            except LookupError:
                txt = buf[:maxb].decode('utf-8', 'replace')
            if 'html' in ct and not raw:
                txt = re.sub(r'(?is)<(script|style|noscript|svg)\b.*?</\1>', ' ', txt)
                txt = re.sub(r'(?s)<!--.*?-->', ' ', txt)
                txt = re.sub(r'(?s)<[^>]+>', ' ', txt)
                txt = html_mod.unescape(txt)
                txt = re.sub(r'[ \t\r\f\v]+', ' ', txt)
                txt = re.sub(r'\n\s*\n+', '\n', txt).strip()
            return head + _cap(txt, 20000) + ('\n…(dipotong)' if cut else '')
        except Exception as ex:
            return _er('fetch gagal: %s' % str(ex)[:150])


# ---- util berkas ----
_WALK_SKIP = {'node_modules', '.git', '.hka', '__pycache__', '.pylibs', '.venv'}


def _walk_files(base, limit=4000, depth=12):
    n = 0
    b0 = base.rstrip(os.sep).count(os.sep)
    for r, ds, fs in os.walk(base, followlinks=False):
        ds[:] = sorted(d for d in ds if d not in _WALK_SKIP and not os.path.islink(os.path.join(r, d)))
        if r.count(os.sep) - b0 >= depth:
            ds[:] = []
        for f in sorted(fs):
            fp = os.path.join(r, f)
            if os.path.islink(fp) or SEC_RE.search(f):
                continue
            n += 1
            if n > limit:
                return
            yield fp


def _lines_of(fp):
    try:
        if os.path.getsize(fp) > 1048576:
            return []
        b = open(fp, 'rb').read()
    except OSError:
        return []
    if b'\x00' in b[:2048]:
        return []
    return b.decode('utf-8', 'replace').splitlines()


def _scan(uid, cwd, name, arg, rx, cap=200):
    cw = _safe(uid, cwd)
    base = _safe(uid, _vp(cwd, arg or '.'))
    if not base or not os.path.exists(base) or os.path.relpath(base, cw).startswith('..'):
        return _er('path tidak valid atau di luar folder aktif')
    fl = [base] if os.path.isfile(base) else _walk_files(base)
    out = []
    for fp in fl:
        if os.path.isfile(fp) and SEC_RE.search(os.path.basename(fp)):
            continue
        for i, ln in enumerate(_lines_of(fp), 1):
            if rx.search(ln):
                out.append('%s:%d: %s' % (os.path.relpath(fp, cw), i, ln.strip()[:200]))
                if len(out) >= cap:
                    return '\n'.join(out) + '\n…(dipotong di %d hasil)' % cap
    return '\n'.join(out) or '(tidak ada hasil)'


def _cap_run(uid, cwd, argv, extra=None, timeout=15):
    cw = _safe(uid, cwd)
    a, e = _wrap(argv, cw, _env_for(uid, cw, extra), True, _root(uid))
    try:
        p = subprocess.run(a, cwd=cw, env=e, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).decode('utf-8', 'replace')
    except Exception as ex:
        return 1, str(ex)


# ---- git ----
def _git_url_ok(u):
    m = re.match(r'^https://([A-Za-z0-9.-]{1,253})(:\d{1,5})?/[A-Za-z0-9._~/%+-]{1,300}$', u)
    return bool(m) and _pub_host(m.group(1))


def _git_cfg_ok(top):
    """Tolak konfigurasi repo yang bisa menjalankan perintah atau mengalihkan jaringan."""
    g = os.path.join(top, '.git')
    if os.path.islink(g) or not os.path.isdir(g):
        return 'bukan repo git di folder ini (jalankan git init, atau cd ke folder repo)'
    cf = os.path.join(g, 'config')
    try:
        if os.path.islink(cf):
            return '.git/config tidak valid'
        t = open(cf, errors='replace').read() if os.path.exists(cf) else ''
    except OSError:
        return '.git/config tidak terbaca'
    if GIT_CFG_BAD.search(t):
        return '.git/config berisi pengaturan yang ditolak (filter, alias, hook, credential, perintah luar). Buat repo baru dengan git init atau git clone.'
    for m in re.finditer(r'(?im)^\s*(url|pushurl)\s*=\s*(\S+)', t):
        if not _git_url_ok(m.group(2)):
            return 'remote .git/config harus https:// ke host publik'
    return None


def _git(uid, cwd, r, user):
    gb = shutil.which('git')
    if not gb:
        return _er('git tidak ada di server.')
    if not r:
        return _er('Pakai: git status|diff|log|show|branch|checkout|switch|add|commit|merge|init|restore|stash|reset|rm|mv|tag|blame|remote|clone|pull|fetch|push')
    s, args = r[0], r[1:]
    if s not in GIT_OK:
        return _er('git %s: tidak didukung. Didukung: %s' % (s[:20], ', '.join(sorted(GIT_OK))))
    cw = _safe(uid, cwd)
    pos, i, dd, vals = [], 0, False, 0
    deny_inter = s in ('add', 'commit', 'checkout', 'restore', 'reset', 'stash', 'merge', 'tag')
    while i < len(args):
        t = args[i]
        if '\x00' in t or len(t) > 2000:
            return _er('git: argumen tidak valid')
        if dd:
            pos.append(t)
        elif t == '--':
            dd = True
        elif _flag(t):
            k = t.split('=', 1)[0]
            if k in GIT_BAD or (s == 'clone' and k == '-u') or (s == 'push' and k == '-o') or (deny_inter and k in GIT_INTER):
                return _er('git: opsi tidak diizinkan: %s' % k)
            if re.match(r'^-[A-Za-z]{2,}$', t) and any(ch in 'cCFOox' for ch in t[1:]):
                return _er('git: gabungan opsi tidak diizinkan: %s' % t)
            if k in ('-m', '--message') and '=' not in t or (re.match(r'^-[A-Za-z]+m$', t) and s == 'commit'):
                if i + 1 >= len(args):
                    return _er('git: -m butuh pesan')
                vals += 1
                i += 1
                if len(args[i]) > 2000:
                    return _er('git: pesan terlalu panjang')
        else:
            pos.append(t)
        i += 1
    for t in pos:
        if '::' in t or t.startswith('-'):
            return _er('git: argumen tidak diizinkan: %s' % t[:60])
        if '://' in t and not (s in ('clone', 'remote', 'pull', 'fetch', 'push') and _git_url_ok(t)):
            return _er('git: hanya URL https:// ke host publik (tanpa user:pass) yang diizinkan')
    cfg = ['-c', 'core.hooksPath=/dev/null', '-c', 'core.fsmonitor=false', '-c', 'core.pager=cat', '-c', 'core.editor=true',
           '-c', 'protocol.allow=never', '-c', 'protocol.https.allow=always', '-c', 'http.followRedirects=false',
           '-c', 'credential.helper=', '-c', 'gc.auto=0', '-c', 'commit.gpgsign=false', '-c', 'core.askPass=']
    nm = re.sub(r'[^\w .@-]', '', str((user or {}).get('username') or 'HKA'))[:40] or 'HKA'
    env = {'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_TERMINAL_PROMPT': '0', 'GIT_PAGER': 'cat',
           'PAGER': 'cat', 'GIT_EDITOR': 'true', 'GIT_ASKPASS': '/bin/false', 'GIT_AUTHOR_NAME': nm,
           'GIT_AUTHOR_EMAIL': 'u%d@hka.local' % uid, 'GIT_COMMITTER_NAME': nm, 'GIT_COMMITTER_EMAIL': 'u%d@hka.local' % uid,
           'GIT_CEILING_DIRECTORIES': os.path.dirname(cw)}
    if s == 'init':
        if os.path.exists(os.path.join(cw, '.git')):
            return _er('Repo git sudah ada di folder ini.')
        return _fg(uid, cwd, [gb] + cfg + ['init'] + [x for x in args if _flag(x)], 30, env)
    if s == 'clone':
        if not pos or not _git_url_ok(pos[0]):
            return _er('Pakai: git clone https://host/pemilik/repo [folder]')
        name = pos[1] if len(pos) > 1 else re.sub(r'\.git$', '', pos[0].rstrip('/').rsplit('/', 1)[-1])
        if not re.match(r'^[A-Za-z0-9._-]{1,80}$', name) or name.startswith('.'):
            return _er('git clone: nama folder tidak valid')
        d = _safe(uid, _vp(cwd, name))
        if not d or os.path.exists(d) or os.path.relpath(d, cw).startswith('..'):
            return _er('git clone: folder tujuan sudah ada atau tidak valid')
        if not _quota_ok(uid):
            return _er('Kuota disk habis')
        return _fg(uid, cwd, [gb] + cfg + ['clone', '--no-tags'] + [x for x in args if _flag(x)] + ['--', pos[0], name], 180, env)
    bad = _git_cfg_ok(cw)
    if bad:
        return _er('git: ' + bad)
    if s == 'remote':
        sub = pos[0] if pos else ''
        if sub and sub not in ('add', 'remove', 'rm', 'rename', 'set-url', 'get-url', 'show'):
            return _er('git remote: subperintah tidak didukung: %s' % sub[:20])
        if sub in ('add', 'set-url'):
            if len(pos) != 3 or not _git_url_ok(pos[2]) or not re.match(r'^[A-Za-z0-9._-]{1,40}$', pos[1]):
                return _er('Pakai: git remote %s nama https://host/pemilik/repo' % sub)
    if s == 'add' and (not pos or any(p in ('.', '*', ':/') for p in pos) or any(x in args for x in ('-A', '--all', '-u', '--update'))):
        code, o = _cap_run(uid, cwd, [gb] + cfg + ['ls-files', '-o', '--exclude-standard'], env)
        sec = [x for x in o.split('\n') if x and SEC_RE.search(x)]
        if code == 0 and sec:
            return _er('git add ditolak: ada berkas rahasia yang belum diabaikan: %s. Tambahkan ke .gitignore atau add berkas satu per satu.' % ', '.join(sec[:5]))
    if s == 'commit' and any(re.match(r'^-[A-Za-z]*a[A-Za-z]*$', x) or x == '--all' for x in args):
        code, o = _cap_run(uid, cwd, [gb] + cfg + ['ls-files', '-m'], env)
        sec = [x for x in o.split('\n') if x and SEC_RE.search(x)]
        if sec:
            return _er('git commit -a ditolak: berkas rahasia terlacak berubah: %s' % ', '.join(sec[:5]))
    tmo = 120 if s in ('pull', 'fetch', 'push') else 30
    return _fg(uid, cwd, [gb] + cfg + [s] + args, tmo, env)


HELP = HELP + '\n' + HELP_AGENT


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
    if c in ('python', 'python3') and r[:1] in (['--version'], ['-V']):
        return 'Python ' + platform.python_version(), cwd, False
    st = _state()
    if c in ('help', '?'):
        return HELP, cwd, False
    if c == 'clear':
        return '', cwd, True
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
    if c in ('python', 'python3', 'node'):
        if not r or r[0].startswith('-'):
            return 'Pakai: %s file [argumen]' % c, cwd, False
        f = _safe(uid, _vp(cwd, r[0]))
        if not f or not os.path.isfile(f):
            return 'File tidak ditemukan: %s' % r[0], cwd, False
        _audit(uid, 'run-fg', line)
        return _fg(uid, cwd, _mkcmd({'cmd': [c, os.path.relpath(f, _safe(uid, cwd))] + r[1:]}), 30), cwd, False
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
            return _fg(uid, cwd, [py, '-m', 'pip', 'install', '--no-cache-dir', '--disable-pip-version-check', '--target', tg] + (['--only-binary=:all:'] if getattr(_TL, 'agent', False) else []) + args, 240), cwd, False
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
            return _fg(uid, cwd, [nb, 'install', '--no-audit', '--no-fund'] + (['--ignore-scripts'] if getattr(_TL, 'agent', False) else []) + pk, 300), cwd, False
        if r and r[0] in ('ls', 'list'):
            return _fg(uid, cwd, [nb, 'ls', '--depth=0'], 60), cwd, False
        if r and r[0] == 'ci':
            _audit(uid, 'npm', line)
            return _fg(uid, cwd, [nb, 'ci', '--no-audit', '--no-fund'] + (['--ignore-scripts'] if getattr(_TL, 'agent', False) else []), 300), cwd, False
        if r and r[0] == 'test' and len(r) == 1:
            _audit(uid, 'npm', line)
            return _fg(uid, cwd, [nb, 'test'], 180), cwd, False
        if r and r[0] in ('run', 'run-script') and len(r) == 2 and re.match(r'^[A-Za-z0-9:_-]{1,60}$', r[1]):
            _audit(uid, 'npm', line)
            return _fg(uid, cwd, [nb, 'run', r[1]], 180), cwd, False
        return 'Pakai: npm install [paket...] | npm ci | npm ls | npm test | npm run NAMA. Server berjalan lama: host start npm start', cwd, False
    if c == 'grep':
        try:
            opts, pat, paths = _grep_args(r)
        except ValueError as ex:
            return _er(str(ex)), cwd, False
        if len(pat) > 300 or '\x00' in pat:
            return _er('grep: pola terlalu panjang'), cwd, False
        gb = shutil.which('grep')
        if not gb:
            return _er('grep tidak ada di server.'), cwd, False
        cw = _safe(uid, cwd)
        rels = []
        for p in (paths or ['.']):
            f = _safe(uid, _vp(cwd, p))
            if not f or not os.path.exists(f) or os.path.relpath(f, cw).startswith('..'):
                return _er('grep: path tidak valid atau di luar folder aktif: %s' % p[:60]), cwd, False
            rels.append(os.path.relpath(f, cw))
        if not paths and not any('r' in o[1:] for o in opts if o.startswith('-') and not o.startswith('--')):
            opts = ['-r'] + opts
        ex = ['--exclude-dir=' + d for d in sorted(_WALK_SKIP)] + ['--exclude=.env*', '--exclude=*.pem', '--exclude=*.key', '--exclude=id_rsa*', '--exclude=id_ed25519*', '--exclude=.npmrc', '--exclude=.netrc', '--exclude=.pypirc', '--exclude=.git-credentials', '--exclude=credentials*', '--exclude=secrets*']
        out = _fg(uid, cwd, [gb, '-I'] + ex + opts + ['-e', pat, '--'] + rels, 20)
        if out.strip() == '[kode keluar 1]':
            out = '(tidak ada hasil)'
        elif out.endswith('\n[kode keluar 1]'):
            out = out[:-len('\n[kode keluar 1]')]
        return out, cwd, False
    if c == 'find':
        rr, path, name, ci, typ, md = list(r), '.', None, False, None, 8
        if rr and not _flag(rr[0]):
            path = rr.pop(0)
        try:
            while rr:
                k = rr.pop(0)
                if k in ('-name', '-iname') and rr:
                    name, ci = rr.pop(0), k == '-iname'
                elif k == '-type' and rr:
                    typ = rr.pop(0)
                    if typ not in ('f', 'd'):
                        raise ValueError('find: -type hanya f atau d')
                elif k == '-maxdepth' and rr:
                    md = max(1, min(int(rr.pop(0)), 8))
                else:
                    raise ValueError('find: opsi tidak didukung: %s (pakai -name -iname -type -maxdepth)' % k[:20])
        except ValueError as ex:
            return _er(str(ex)), cwd, False
        cw = _safe(uid, cwd)
        base = _safe(uid, _vp(cwd, path))
        if not base or not os.path.isdir(base) or os.path.relpath(base, cw).startswith('..'):
            return _er('find: folder tidak valid'), cwd, False
        out, b0 = [], base.rstrip(os.sep).count(os.sep)
        for rt, ds, fs in os.walk(base, followlinks=False):
            ds[:] = sorted(d for d in ds if d not in _WALK_SKIP and not os.path.islink(os.path.join(rt, d)))
            dep = rt.count(os.sep) - b0 + 1
            ents = ([(d, 'd') for d in ds] if typ in (None, 'd') else []) + ([(f, 'f') for f in sorted(fs) if not os.path.islink(os.path.join(rt, f))] if typ in (None, 'f') else [])
            for nm, tp in ents:
                if SEC_RE.search(nm):
                    continue
                if name and not fnmatch.fnmatch(nm.lower() if ci else nm, name.lower() if ci else name):
                    continue
                out.append(os.path.relpath(os.path.join(rt, nm), cw))
            if dep >= md:
                ds[:] = []
            if len(out) >= 500:
                out.append('…(dipotong di 500 hasil)')
                break
        return '\n'.join(out) or '(tidak ada hasil)', cwd, False
    if c in ('symbol', 'refs'):
        if not r or not re.match(r'^[A-Za-z_$][\w$]{0,80}$', r[0]) or len(r) > 2:
            return _er('Pakai: %s NAMA [folder_atau_berkas]' % c), cwd, False
        n = re.escape(r[0])
        if c == 'refs':
            rx = re.compile(r'(?<![\w$])' + n + r'(?![\w$])')
        else:
            rx = re.compile(r'\b(?:def|class|function|func|fn|interface|enum|struct|trait|type|const|let|var|val)\s+(?:async\s+)?\*?' + n + r'(?![\w$])|(?<![\w$.])' + n + r'\s*[:=]\s*(?:async\s*)?(?:function\b|\(|\w+\s*=>)|^\s*(?:async\s+|static\s+|public\s+|private\s+)*' + n + r'\s*\([^)]*\)\s*\{')
        return _scan(uid, cwd, r[0], r[1] if len(r) > 1 else '.', rx), cwd, False
    if c == 'fetch':
        u = [x for x in r if not x.startswith('--')]
        if len(u) != 1:
            return _er('Pakai: fetch URL [--raw]'), cwd, False
        _audit(uid, 'fetch', u[0][:200])
        return _http_get(uid, u[0], '--raw' in r), cwd, False
    if c == 'git':
        _audit(uid, 'git', line)
        return _git(uid, cwd, r, user), cwd, False
    if c == 'check':
        fs = [t for t in r if not _flag(t)][:20]
        if not fs:
            return _er('Pakai: check berkas.js|berkas.py|berkas.json ...'), cwd, False
        cw = _safe(uid, cwd)
        outs, bad = [], 0
        for t in fs:
            f = _safe(uid, _vp(cwd, t))
            if not f or not os.path.isfile(f) or os.path.relpath(f, cw).startswith('..'):
                outs.append('GAGAL %s: tidak ditemukan atau di luar folder aktif' % t[:60])
                bad += 1
                continue
            rel, ext = os.path.relpath(f, cw), os.path.splitext(f)[1].lower()
            if ext in ('.js', '.mjs', '.cjs'):
                nb = shutil.which('node')
                code, o = _cap_run(uid, cwd, [nb, '--check', rel], None, 20) if nb else (1, 'node tidak ada di server')
            elif ext == '.py':
                py = shutil.which('python3')
                code, o = _cap_run(uid, cwd, [py, '-c', 'import sys;compile(open(sys.argv[1],encoding="utf-8").read(),sys.argv[1],"exec")', rel], None, 20) if py else (1, 'python3 tidak ada di server')
            elif ext == '.json':
                try:
                    json.load(open(f, encoding='utf-8'))
                    code, o = 0, ''
                except Exception as ex:
                    code, o = 1, str(ex)
            else:
                outs.append('lewati %s: tidak ada pemeriksa bawaan untuk %s' % (rel, ext or 'jenis ini'))
                continue
            if code == 0:
                outs.append('ok %s' % rel)
            else:
                bad += 1
                outs.append('GAGAL %s\n%s' % (rel, _cap(o, 3000).strip()))
        return '\n'.join(outs) + ('\n[kode keluar 1]' if bad else ''), cwd, False
    if c == 'fmt':
        chk = '--check' in r
        fs = [t for t in r if not _flag(t)][:20]
        if not fs:
            return _er('Pakai: fmt [--check] berkas...'), cwd, False
        cw = _safe(uid, cwd)
        outs, bad = [], 0
        for t in fs:
            f = _safe(uid, _vp(cwd, t))
            if not f or not os.path.isfile(f) or os.path.relpath(f, cw).startswith('..'):
                outs.append('GAGAL %s: tidak ditemukan atau di luar folder aktif' % t[:60])
                bad += 1
                continue
            rel, ext = os.path.relpath(f, cw), os.path.splitext(f)[1].lower()
            if ext == '.py':
                py = shutil.which('python3')
                code, o = _cap_run(uid, cwd, [py, '-m', 'black', '--check' if chk else '-q', rel], None, 60) if py else (1, 'python3 tidak ada')
                if 'No module named' in o:
                    code, o = 1, 'black belum terpasang. Pasang: pip install black'
            elif ext == '.json':
                try:
                    src = open(f, encoding='utf-8').read()
                    new = json.dumps(json.loads(src), indent=2, ensure_ascii=False) + '\n'
                    code, o = (0, '') if new == src else ((1, 'perlu diformat') if chk else (0, ''))
                    if new != src and not chk:
                        open(f, 'w', encoding='utf-8').write(new)
                except Exception as ex:
                    code, o = 1, str(ex)
            elif ext in ('.js', '.jsx', '.mjs', '.cjs', '.ts', '.tsx', '.css', '.scss', '.html', '.md', '.yml', '.yaml'):
                pb = os.path.join(cw, 'node_modules', '.bin', 'prettier')
                if not os.path.isfile(pb):
                    code, o = 1, 'prettier belum terpasang. Pasang: npm install prettier'
                else:
                    code, o = _cap_run(uid, cwd, [pb, '--check' if chk else '--write', rel], None, 60)
            else:
                outs.append('lewati %s: formatter untuk %s tidak ada' % (rel, ext or 'jenis ini'))
                continue
            if code == 0:
                outs.append('ok %s' % rel)
            else:
                bad += 1
                outs.append('GAGAL %s\n%s' % (rel, _cap(o, 2000).strip()))
        _D.pop(('u', uid), None)
        return '\n'.join(outs) + ('\n[kode keluar 1]' if bad else ''), cwd, False
    if c == 'npx':
        a2 = [x for x in r if x != '--no-install']
        if not a2 or a2[0] not in NPX_OK:
            return _er('npx: hanya program terpasang lokal: %s' % ', '.join(NPX_OK)), cwd, False
        cw = _safe(uid, cwd)
        b = os.path.join(cw, 'node_modules', '.bin', a2[0])
        if not os.path.isfile(b):
            return _er('%s belum terpasang. Pasang: npm install %s' % (a2[0], a2[0])), cwd, False
        _audit(uid, 'npx', line)
        return _fg(uid, cwd, [b] + a2[1:], 120), cwd, False
    if c == 'test':
        cw = _safe(uid, cwd)
        nb, py = shutil.which('npm'), shutil.which('python3')
        pj = os.path.join(cw, 'package.json')
        if nb and os.path.isfile(pj):
            try:
                sc = (json.load(open(pj, encoding='utf-8')).get('scripts') or {}).get('test') or ''
            except Exception:
                sc = ''
            if sc and 'no test specified' not in sc:
                _audit(uid, 'test', line)
                return _fg(uid, cwd, [nb, 'test'], 180), cwd, False
        if not py:
            return _er('Tidak ada tes npm dan python3 tidak ada di server.'), cwd, False
        tg = [x for x in r if not _flag(x)][:1]
        rel = []
        if tg:
            f = _safe(uid, _vp(cwd, tg[0]))
            if not f or not os.path.exists(f) or os.path.relpath(f, cw).startswith('..'):
                return _er('test: path tidak valid atau di luar folder aktif'), cwd, False
            rel = [os.path.relpath(f, cw)]
        _audit(uid, 'test', line)
        code, _o = _cap_run(uid, cwd, [py, '-c', 'import pytest'], None, 20)
        if code == 0:
            return _fg(uid, cwd, [py, '-m', 'pytest', '-q'] + rel, 180), cwd, False
        return _fg(uid, cwd, [py, '-m', 'unittest', 'discover', '-v'], 180), cwd, False
    return '%s: perintah tidak dikenal. Ketik help' % c, cwd, False


# ---------- Flask ----------
def _pty_state():
    try:
        import hka_pty
        return hka_pty.state()
    except Exception:
        return {'ok': False, 'why': 'hka_pty.py tidak dimuat. Unggah berkasnya ke folder yang sama dengan hka_host.py.'}


def is_admin(u):
    if not ADMINS:
        return False
    for k in (u['email'], u['username'], 'id:%s' % u['id']):
        if k and str(k).lower() in ADMINS:
            return True
    return False


def attach(bp, user_fn, err):
    os.makedirs(HOME, exist_ok=True)
    threading.Thread(target=_heartbeat, daemon=True).start()
    threading.Thread(target=_monitor, daemon=True).start()

    def auth(need_enabled=True, rate='api', n=120, per=60):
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
                return f(u, *a, **k)
            return w
        return deco

    try:
        import hka_pty
        hka_pty.attach(bp, auth, err)
    except Exception as ex:
        print('hka_pty tidak dimuat:', ex)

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
        return jsonify(admin=True, enabled=bool(s.get('enabled')), halted=bool(s.get('halted')), caps=caps(request.args.get('fresh') == '1'), pty=_pty_state(), policy=_policy(), labels=POL_LBL, agent_exec=_agent_exec_ok(), tools={t: bool(shutil.which(t)) for t in ('git', 'grep', 'node', 'npm', 'python3')})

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

    @bp.route('/api/host/policy', methods=['GET', 'PUT'])
    @auth(False, 'ctl', 30, 60)
    def h_policy(u):
        if request.method == 'PUT':
            d = request.get_json(silent=True) or {}
            cur = {} if d.get('reset') else dict(_state().get('policy') or {})
            for k, v in (d.get('policy') or {}).items():
                if k in POL_DEF and v in ('ok', 'ask', 'no'):
                    cur[k] = v
            _setstate(policy=cur)
            _audit(u['id'], 'policy', json.dumps(cur))
        return jsonify(policy=_policy(), labels=POL_LBL, defaults=POL_DEF)

    @bp.route('/api/host/presence', methods=['POST'])
    @auth(True, 'pres', 30, 60)
    def h_presence(u):
        d = request.get_json(silent=True) or {}
        return jsonify(ok=True, resumed=_ping(u['id'], bool(d.get('off'))))

    @bp.route('/api/host/ps')
    @auth()
    def h_ps(u):
        return jsonify(ps_data(u['id']))

    @bp.route('/api/host/exec', methods=['POST'])
    @auth(False, 'exec', 60, 60)
    def h_exec(u):
        d = request.get_json(silent=True) or {}
        line = str(d.get('line') or '')[:2000]
        cwd = str(d.get('cwd') or '')
        if _safe(u['id'], cwd) is None:
            cwd = ''
        ag = bool(d.get('agent'))
        sd = str(d.get('stdin') or '')[:65536].encode() or None
        if ag:
            if not (cwd == 'workspace' or cwd.startswith('workspace/')):
                cwd = 'workspace'
            g = _agent_gate(u['id'], cwd, line, bool(d.get('approved')))
            if g:
                _audit(u['id'], 'agent-gate', '%s | %s' % (','.join(g['cats']), line[:200]))
                return jsonify(out=g['msg'], cwd=cwd, clear=False, gate=g)
        _TL.stdin, _TL.agent = sd, ag
        try:
            out, ncwd, clr = exec_line(u['id'], cwd, line, u)
        except ValueError as ex:
            out, ncwd, clr = str(ex), cwd, False
        except Exception as ex:
            out, ncwd, clr = 'Error: %s' % ex, cwd, False
        finally:
            _TL.stdin = _TL.agent = None
        if line.split()[:1] and line.split()[0] == 'host' and 'env' in line.split()[:3] and ' set ' in line:
            line = re.sub(r'(set\s+\S+?=).*', r'\1***', line)
        _audit(u['id'], 'exec', line)
        return jsonify(out=_cap(out), cwd=ncwd, clear=clr)

    @bp.route('/api/host/exec_stream', methods=['POST'])
    @auth(False, 'exec', 60, 60)
    def h_exec_stream(u):
        d = request.get_json(silent=True) or {}
        line = str(d.get('line') or '')[:2000]
        cwd = str(d.get('cwd') or '')
        if _safe(u['id'], cwd) is None:
            cwd = ''
        ag = bool(d.get('agent'))
        sd = str(d.get('stdin') or '')[:65536].encode() or None
        if ag:
            if not (cwd == 'workspace' or cwd.startswith('workspace/')):
                cwd = 'workspace'
            g = _agent_gate(u['id'], cwd, line, bool(d.get('approved')))
            if g:
                _audit(u['id'], 'agent-gate', '%s | %s' % (','.join(g['cats']), line[:200]))
                return jsonify(out=g['msg'], cwd=cwd, clear=False, gate=g)
        sk, res, uid = _Sink(), {}, u['id']

        def work():
            _TL.sk = sk
            _TL.stdin, _TL.agent = sd, ag
            try:
                res['r'] = exec_line(uid, cwd, line, u)
            except ValueError as ex:
                res['r'] = (str(ex), cwd, False)
            except Exception as ex:
                res['r'] = ('Error: %s' % ex, cwd, False)
            finally:
                _TL.sk = None
                _TL.stdin = _TL.agent = None
                sk.q.put(None)

        al = line
        if al.split()[:1] and al.split()[0] == 'host' and 'env' in al.split()[:3] and ' set ' in al:
            al = re.sub(r'(set\s+\S+?=).*', r'\1***', al)
        _audit(uid, 'exec', ('[agent] ' if ag else '') + al)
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
                    yield json.dumps({'o': t}) + '\n'
                out, ncwd, clr = res.get('r', ('', cwd, False))
                yield json.dumps({'o': _cap(out), 'cwd': ncwd, 'clear': clr, 'done': 1}) + '\n'
            finally:
                sk.stop.set()
        return Response(gen(), mimetype='application/x-ndjson', headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})

    @bp.route('/api/host/fs')
    @auth()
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
    @auth()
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
    @auth()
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
    @auth(True, 'sync', 60, 60)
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
    @auth()
    def h_pull(u):
        files, sk = _pull(u['id'], request.args.get('path', 'workspace'))
        return jsonify(files=files, skipped=sk)

    @bp.route('/api/host/upload', methods=['POST'])
    @auth(True, 'upl', 20, 60)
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
            except Exception as ex:
                return err('ZIP gagal: %s' % ex)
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
    @auth(True, 'zip', 20, 60)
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
    @auth()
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
    @auth()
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
    @auth(False, 'audit', 20, 60)
    def h_audit(u):
        o = []
        try:
            for ln in open(os.path.join(HOME, 'audit.log')).read().splitlines()[-150:]:
                o.append(json.loads(ln))
        except Exception:
            pass
        return jsonify(items=o[::-1])
