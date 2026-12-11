"""Backend Hka Fragment untuk server sendiri (Instabox / suga).

Jalan sendiri:   python hka_server.py        (port dari HKA_PORT, default 5100)
Gabung ke app:   from hka_server import bp ; app.register_blueprint(bp)

Daftar: HANYA lewat Firebase Auth (Google, GitHub, Apple, atau Microsoft). Setelah itu boleh atur username + kata sandi (/api/profile) lalu login lewat /api/login.

Env (boleh di sugaapp.env):
  DATABASE_URL         URL Postgres langsung dari Prisma (postgres://...). Kosong = SQLite lokal.
  HKA_SECRET           kunci tanda tangan token sesi (wajib diisi di produksi)
  HKA_FB_API_KEY       Firebase Web API key
  HKA_FB_AUTH_DOMAIN   mis. proyekmu.firebaseapp.com
  HKA_FB_PROJECT_ID    Firebase project id
  HKA_FB_APP_ID        Firebase web app id
  HKA_DISCORD_ID       Discord Client ID (Developer Portal > OAuth2)
  HKA_DISCORD_SECRET   Discord Client Secret
  HKA_DISCORD_REDIRECT URL callback persis seperti di Discord, mis. https://situsmu.com/hka/api/discord/cb
  HKA_ORIGIN           asal yang boleh memanggil API, pisah koma, default *
                       contoh: https://app.us-central1.suga.run,https://situsmu.com (tanpa path, tanpa / di akhir)
  HKA_SOL_KEY          API key router untuk model trial GPT-6.2 Sol (wajib agar trial jalan)
  HKA_SOL_BASE         base URL router (default https://router.bangunweb.com/v1)
  HKA_SOL_MODEL        model id di router (default gpt-6.2-sol)
  HKA_SOL_FREE         jatah pesan gratis per akun, seumur hidup (default 5)
  PORT / HKA_PORT      port saat jalan sendiri (PORT dari host dipakai dulu, default 5100)
  HKA_DB               lokasi SQLite bila DATABASE_URL kosong (default hka.db)
  HKA_DATA             folder berkas besar/biner/gambar/zip (default ./hka_data)
  HKA_QUOTA            kuota per akun dalam byte (default 100000000 = 100 MB)
Dependensi: flask, psycopg2-binary (hanya bila pakai DATABASE_URL).
"""
import base64, hashlib, hmac, io, json, mimetypes, os, re, secrets, shutil, sqlite3, tempfile, time, urllib.request, urllib.error, zipfile
import ipaddress, socket, urllib.parse, threading, queue
from flask import Blueprint, Flask, Response, g, jsonify, request, send_file
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env'))
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get('HKA_DB', os.path.join(HERE, 'hka.db'))
URL = os.environ.get('DATABASE_URL', '').strip()
ORIGINS = [o.strip().rstrip('/').lower() for o in os.environ.get('HKA_ORIGIN', '*').split(',') if o.strip()]
FB_KEY = os.environ.get('HKA_FB_API_KEY', '').strip()
FB_PROJECT = os.environ.get('HKA_FB_PROJECT_ID', '').strip()
MAX_FILE = 8 * 1024 * 1024          # berkas teks yang disimpan di database (lebih besar jadi blob di disk)
QUOTA = int(os.environ.get('HKA_QUOTA', 100_000_000))   # 100 MB per akun
DATA = os.environ.get('HKA_DATA', os.path.join(HERE, 'hka_data'))
TOKEN_TTL = 30 * 86400
SOL_KEY = os.environ.get('HKA_SOL_KEY', '').strip()
SOL_BASE = os.environ.get('HKA_SOL_BASE', 'https://router.bangunweb.com/v1').strip().rstrip('/')
SOL_MODEL = os.environ.get('HKA_SOL_MODEL', 'gpt-6.2-sol').strip()
SOL_FREE = int(os.environ.get('HKA_SOL_FREE', 5))
# --- HKA Code (Kilo Gateway, key bergiliran, jumlah key bebas) ---
# .env: HKA_AGENT_KEYS=key1,key2,key3,...  (pisah koma/spasi/baris baru, jumlah bebas)
#       atau HKA_AGENT_KEY_1, HKA_AGENT_KEY_2, ... (akhiran apa saja)
#       opsional: HKA_AGENT_MODEL, HKA_AGENT_BASE, HKA_AGENT_RPM (batas per key/menit, default 20),
#       HKA_AGENT_USER_RPM (per akun/menit, default 10), HKA_AGENT_WAIT (maks detik antre, default 45)
AG_BASE = os.environ.get('HKA_AGENT_BASE', 'https://api.kilo.ai/api/gateway').strip().rstrip('/')
AG_MODEL = os.environ.get('HKA_AGENT_MODEL', 'nvidia/nemotron-3.5-super-vl:free').strip()
AG_KEYS = []
_ag_raw = [os.environ.get('HKA_AGENT_KEYS', '')] + [v for k, v in sorted(os.environ.items()) if k.startswith('HKA_AGENT_KEY_')]
for _k in re.split(r'[,\s]+', ' '.join(_ag_raw)):
    _k = _k.strip()
    if _k and _k not in AG_KEYS:
        AG_KEYS.append(_k)
AG_RPM = max(1, int(os.environ.get('HKA_AGENT_RPM', 20)))
AG_URPM = max(1, int(os.environ.get('HKA_AGENT_USER_RPM', 10)))
AG_WAIT = max(5, int(os.environ.get('HKA_AGENT_WAIT', 45)))
HOME = '/home/user/'

if URL.startswith('prisma'):
    raise RuntimeError('DATABASE_URL harus URL Postgres langsung (postgres://...), bukan prisma+postgres:// (Accelerate).')
PG = URL.startswith(('postgres://', 'postgresql://'))
if PG:
    import psycopg2, psycopg2.extras


def _secret():
    s = os.environ.get('HKA_SECRET')
    if s:
        return s.encode()
    p = os.path.join(HERE, '.hka_secret')
    if not os.path.exists(p):
        with open(p, 'w') as f:
            f.write(secrets.token_hex(32))
        os.chmod(p, 0o600)
    return open(p).read().strip().encode()


SECRET = _secret()
bp = Blueprint('hka', __name__, url_prefix='/hka')


def _connect():
    if PG:
        return psycopg2.connect(URL)
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def _init():
    # tabel berawalan hka_ supaya tidak bentrok dengan tabel Prisma lain
    pk = 'SERIAL' if PG else 'INTEGER'
    c = _connect()
    cur = c.cursor()
    if not PG:
        cur.execute('PRAGMA journal_mode=WAL')
    cur.execute(f'CREATE TABLE IF NOT EXISTS hka_users(id {pk} PRIMARY KEY, gid TEXT UNIQUE NOT NULL, email TEXT, name TEXT, created BIGINT)')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_files(uid INTEGER, path TEXT, content TEXT, updated BIGINT, PRIMARY KEY(uid,path))')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_blobs(uid INTEGER, path TEXT, fid TEXT, size BIGINT, mime TEXT, updated BIGINT, PRIMARY KEY(uid,path))')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_dirs(uid INTEGER, path TEXT, PRIMARY KEY(uid,path))')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_links(gid TEXT PRIMARY KEY, uid INTEGER)')
    c.commit()
    for col in ('username TEXT', 'pw_salt TEXT', 'pw_hash TEXT', 'photo TEXT', 'ai_set TEXT', 'ai_ts BIGINT', 'photo_c INTEGER', 'sol_used INTEGER DEFAULT 0'):
        try:
            cur.execute('ALTER TABLE hka_users ADD COLUMN ' + ('IF NOT EXISTS ' if PG else '') + col)
            c.commit()
        except Exception:
            c.rollback()
    cur.execute('CREATE UNIQUE INDEX IF NOT EXISTS hka_users_username ON hka_users(username)')
    c.commit()
    c.close()
    _merge_dupes()


def _merge_dupes():
    # satu email = satu akun. Akun dobel digabung ke yang tertua; berkas yang path-nya sama dipertahankan dari akun tertua.
    c = _connect()
    cur = c.cursor()
    ph = '%s' if PG else '?'
    try:
        cur.execute("SELECT lower(email) AS e FROM hka_users WHERE email IS NOT NULL AND email<>'' GROUP BY lower(email) HAVING COUNT(*)>1")
        for (em,) in [tuple(r) if not isinstance(r, dict) else (r['e'],) for r in cur.fetchall()]:
            cur.execute('SELECT id, pw_hash, pw_salt, ai_set, ai_ts FROM hka_users WHERE lower(email)=' + ph + ' ORDER BY id', (em,))
            rows = cur.fetchall()
            rows = [tuple(r.values()) if isinstance(r, dict) else tuple(r) for r in rows]
            keep, others = rows[0], rows[1:]
            for o in others:
                oid, kid = o[0], keep[0]
                for t in ('hka_files', 'hka_blobs', 'hka_dirs'):
                    cur.execute('UPDATE ' + t + ' SET uid=' + ph + ' WHERE uid=' + ph + ' AND path NOT IN (SELECT path FROM ' + t + ' WHERE uid=' + ph + ')', (kid, oid, kid))
                    cur.execute('DELETE FROM ' + t + ' WHERE uid=' + ph, (oid,))
                if not keep[1] and o[1]:
                    cur.execute('UPDATE hka_users SET pw_hash=' + ph + ', pw_salt=' + ph + ' WHERE id=' + ph, (o[1], o[2], kid))
                if not keep[3] and o[3]:
                    cur.execute('UPDATE hka_users SET ai_set=' + ph + ', ai_ts=' + ph + ' WHERE id=' + ph, (o[3], o[4], kid))
                cur.execute('UPDATE hka_links SET uid=' + ph + ' WHERE uid=' + ph, (kid, oid))
                cur.execute('DELETE FROM hka_users WHERE id=' + ph, (oid,))
                src, dst = os.path.join(DATA, str(oid)), os.path.join(DATA, str(kid))
                if os.path.isdir(src):
                    os.makedirs(dst, exist_ok=True)
                    for fn in os.listdir(src):
                        if not os.path.exists(os.path.join(dst, fn)):
                            shutil.move(os.path.join(src, fn), os.path.join(dst, fn))
            c.commit()
    except Exception:
        c.rollback()
    finally:
        c.close()


INIT_ERR = ''
try:
    _init()
except Exception as e:  # app tetap hidup, error tampil di /hka/health
    INIT_ERR = (type(e).__name__ + ': ' + str(e)).replace(URL, '***')[:300]


def db():
    if 'db' not in g:
        g.db = _connect()
    return g.db


def q(sql, args=()):
    c = db()
    if PG:
        cur = c.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(sql.replace('?', '%s'), args)
        return cur
    return c.execute(sql, args)


@bp.teardown_app_request
def _close(_):
    d = g.pop('db', None)
    if d:
        d.close()


def _hash(pw, salt):
    return hashlib.pbkdf2_hmac('sha256', pw.encode(), bytes.fromhex(salt), 200_000).hex()


COLS = 'id,email,name,username,photo,pw_hash'


def _sign(uid):
    body = base64.urlsafe_b64encode(json.dumps({'u': uid, 'e': int(time.time()) + TOKEN_TTL}).encode()).decode().rstrip('=')
    sig = hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()
    return f'{body}.{sig}'


def _verify(tok):
    try:
        body, sig = tok.split('.')
        if not hmac.compare_digest(sig, hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()):
            return None
        d = json.loads(base64.urlsafe_b64decode(body + '=' * (-len(body) % 4)))
        return d['u'] if d['e'] > time.time() else None
    except Exception:
        return None


def _user():
    h = request.headers.get('Authorization', '')
    uid = _verify(h[7:] if h.startswith('Bearer ') else request.args.get('t', ''))
    if not uid:
        return None
    return q('SELECT ' + COLS + ' FROM hka_users WHERE id=?', (uid,)).fetchone()


def _pub(u):
    return {'id': u['id'], 'email': u['email'], 'name': u['name'], 'username': u['username'], 'photo': u['photo'] or '', 'hasPw': bool(u['pw_hash'])}


def err(msg, code=400):
    return jsonify(error=msg), code


SOCIAL = ('google.com', 'github.com', 'apple.com', 'microsoft.com')


def _google(id_token):
    """Verifikasi ID token Firebase (Google/GitHub/Apple/Microsoft). Balikkan data akun atau None."""
    if not FB_KEY:
        raise RuntimeError('Firebase belum diatur di server (HKA_FB_API_KEY)')
    try:
        part = id_token.split('.')[1]
        aud = json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4))).get('aud')
    except Exception:
        return None
    if FB_PROJECT and aud != FB_PROJECT:
        return None
    req = urllib.request.Request(
        'https://identitytoolkit.googleapis.com/v1/accounts:lookup?key=' + FB_KEY,
        data=json.dumps({'idToken': id_token}).encode(), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            users = json.load(r).get('users') or []
    except (urllib.error.URLError, ValueError):
        return None
    u = users[0] if users else None
    if not u or not any(p.get('providerId') in SOCIAL for p in u.get('providerUserInfo', [])):
        return None
    return u


_tries = {}


def _limited():
    k, now = request.remote_addr, time.time()
    _tries[k] = [t for t in _tries.get(k, []) if now - t < 300]
    if len(_tries[k]) >= 20:
        return True
    _tries[k].append(now)
    return False


def _path_ok(p):
    return isinstance(p, str) and p.startswith(HOME) and len(p) < 300 and '..' not in p and not re.search(r'[\x00-\x1f"<>|\\]', p)


@bp.after_app_request
def cors(r):
    o = request.headers.get('Origin')
    if o and ('*' in ORIGINS or o.rstrip('/').lower() in ORIGINS):
        r.headers['Access-Control-Allow-Origin'] = o
        r.headers['Vary'] = 'Origin'
        r.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
        r.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
        r.headers['Access-Control-Expose-Headers'] = 'X-Sol-Left, X-Job-Status, X-Job-Type, X-Job-Next, X-Job-Done'
    return r


@bp.route('/api/<path:_>', methods=['OPTIONS'])
def pre(_):
    return '', 204


class _NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_opener = urllib.request.build_opener(_NoRedir)
_AIH = {'content-type', 'authorization', 'x-api-key', 'anthropic-version', 'anthropic-dangerous-direct-browser-access', 'x-goog-api-key'}


def _pubhost(h):
    try:
        for i in socket.getaddrinfo(h, 443):
            a = ipaddress.ip_address(i[4][0])
            if a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a.is_multicast:
                return False
        return True
    except Exception:
        return False


KA = b': ka\n\n'
_CONTENT = re.compile(rb'"content":\s*"[^"]')


def _sse(o):
    return ('data: ' + json.dumps(o, ensure_ascii=False) + '\n\n').encode()


def _db_exec(sql, args):
    c = _connect()
    try:
        cur = c.cursor()
        cur.execute(sql.replace('?', '%s') if PG else sql, args)
        c.commit()
    finally:
        c.close()


def _pump(r, qu, stop):
    """Baca respons di thread lain supaya generator bisa kirim keepalive saat provider diam."""
    try:
        rd = getattr(r, 'read1', None) or r.read
        while not stop.is_set():
            c = rd(16384)
            if not c:
                break
            qu.put(('c', c))
        qu.put(('e', None))
    except Exception as x:
        qu.put(('x', x))
    finally:
        try:
            r.close()
        except Exception:
            pass


@bp.route('/api/ai-settings', methods=['GET', 'PUT'])
def ai_settings():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    if request.method == 'GET':
        r = q('SELECT ai_set, ai_ts FROM hka_users WHERE id=?', (u['id'],)).fetchone()
        try:
            d = json.loads(r['ai_set']) if r and r['ai_set'] else None
        except Exception:
            d = None
        return jsonify(data=d, ts=int((r['ai_ts'] if r else 0) or 0))
    d = request.get_json(silent=True) or {}
    raw = json.dumps(d.get('data') or {}, separators=(',', ':'))
    if len(raw) > 200000:
        return err('Pengaturan terlalu besar.', 413)
    q('UPDATE hka_users SET ai_set=?, ai_ts=? WHERE id=?', (raw, int(d.get('ts') or time.time() * 1000), u['id']))
    db().commit()
    return jsonify(ok=True)


@bp.route('/api/ai-proxy', methods=['POST'])
def ai_proxy():
    if not _user():
        return err('Login akun Hka dulu untuk memakai relay AI.', 401)
    d = request.get_json(silent=True) or {}
    u = d.get('url') or ''
    pu = urllib.parse.urlparse(u)
    m = d.get('method') if d.get('method') in ('GET', 'POST') else 'POST'
    if pu.scheme != 'https' or not pu.hostname or not _pubhost(pu.hostname):
        return err('URL provider tidak valid.')
    hd = {k: str(v) for k, v in (d.get('headers') or {}).items() if k.lower() in _AIH}
    body = d.get('body')
    data = body.encode() if m == 'POST' and isinstance(body, str) and len(body) < 8_000_000 else None
    try:
        r = _opener.open(urllib.request.Request(u, data=data, headers=hd, method=m), timeout=300)
    except urllib.error.HTTPError as e:
        r = e
    except Exception:
        return err('Relay gagal terhubung ke provider.', 502)
    ctype = r.headers.get('Content-Type', 'application/json')
    sse = 'event-stream' in ctype
    qu, stop = queue.Queue(), threading.Event()
    threading.Thread(target=_pump, args=(r, qu, stop), daemon=True).start()

    def gen():
        last = b'\n\n'
        try:
            while True:
                try:
                    k, c = qu.get(timeout=5)
                except queue.Empty:
                    if sse and last == b'\n\n':
                        yield KA  # cegah proxy memutus koneksi saat model berpikir lama
                    continue
                if k != 'c':
                    return
                last = (last + c)[-2:]
                yield c
        finally:
            stop.set()
    code = getattr(r, 'status', None) or r.code
    return Response(gen(), status=code, content_type=ctype, headers={'X-Accel-Buffering': 'no', 'Cache-Control': 'no-cache'})


# ---- job AI latar belakang: model tetap jalan di server walau klien terputus ----
_JOBS = {}
_JLOCK = threading.Lock()
_JTTL = 1800


def _job_reap():
    now = time.time()
    with _JLOCK:
        for k in [k for k, j in _JOBS.items() if now - j['ts'] > _JTTL]:
            _JOBS.pop(k, None)


def _job_run(j, r):
    try:
        rd = getattr(r, 'read1', None) or r.read
        while not j['stop'].is_set():
            c = rd(16384)
            if not c:
                break
            j.setdefault('tf', time.time() - j['t0'])
            with j['cv']:
                j['buf'] += c
                j['cv'].notify_all()
    except Exception as x:
        j['err'] = str(x)[:200]
    finally:
        try:
            r.close()
        except Exception:
            pass
        with j['cv']:
            j['done'] = True
            j['cv'].notify_all()
        print('[ai-job] %s header %.1fs pertama %.1fs total %.1fs byte %d' % (j.get('h'), j.get('tc', -1), j.get('tf', -1), time.time() - j['t0'], len(j['buf'])), flush=True)
        try:
            import re as _re
            _f = _re.findall(rb'"(?:finish_reason|stop_reason)"\s*:\s*"([a-z_]+)"', bytes(j['buf'])[-4000:])
            print('[ai-job] akhir: %s' % (_f[-1].decode() if _f else 'TANPA finish_reason (terpotong?)'), flush=True)
        except Exception:
            pass


def _job_start(j, u, m, hd, data):
    j['t0'] = time.time()
    j['h'] = urllib.parse.urlparse(u).hostname
    try:
        b = json.loads(data) if data else {}
        ms = b.get('messages') or []
        sl = sum(len(str(x.get('content', ''))) for x in ms if x.get('role') == 'system') + len(str(b.get('system', '')))
        pr = ','.join('%s=%s' % (k, v) for k, v in b.items() if k != 'system' and isinstance(v, (int, float, bool, str)) and len(str(v)) < 60)
        print('[ai-job] req %d byte | msg %d | sys %d huruf | %s' % (len(data or b''), len(ms), sl, pr), flush=True)
    except Exception:
        pass
    try:
        r = _opener.open(urllib.request.Request(u, data=data, headers=hd, method=m), timeout=600)
    except urllib.error.HTTPError as e:
        r = e
    except Exception:
        with j['cv']:
            j['status'], j['ctype'] = 502, 'application/json'
            j['buf'] += json.dumps({'error': {'message': 'Relay gagal terhubung ke provider.'}}).encode()
            j['done'] = True
            j['cv'].notify_all()
        return
    j['tc'] = time.time() - j['t0']
    with j['cv']:
        j['status'] = getattr(r, 'status', None) or r.code
        j['ctype'] = r.headers.get('Content-Type', 'application/json')
        j['cv'].notify_all()
    _job_run(j, r)


@bp.route('/api/ai-job', methods=['POST'])
def ai_job_start():
    usr = _user()
    if not usr:
        return err('Login akun Hka dulu untuk memakai relay AI.', 401)
    d = request.get_json(silent=True) or {}
    u = d.get('url') or ''
    pu = urllib.parse.urlparse(u)
    m = d.get('method') if d.get('method') in ('GET', 'POST') else 'POST'
    if pu.scheme != 'https' or not pu.hostname or not _pubhost(pu.hostname):
        return err('URL provider tidak valid.')
    hd = {k: str(v) for k, v in (d.get('headers') or {}).items() if k.lower() in _AIH}
    body = d.get('body')
    data = body.encode() if m == 'POST' and isinstance(body, str) and len(body) < 8_000_000 else None
    _job_reap()
    with _JLOCK:
        if sum(1 for j in _JOBS.values() if j['uid'] == usr['id'] and not j['done']) >= 4:
            return err('Terlalu banyak permintaan AI berjalan sekaligus.', 429)
        jid = secrets.token_urlsafe(12)
        j = {'uid': usr['id'], 'ts': time.time(), 'buf': bytearray(), 'cv': threading.Condition(), 'status': None,
             'ctype': '', 'done': False, 'stop': threading.Event(), 'err': ''}
        _JOBS[jid] = j
    threading.Thread(target=_job_start, args=(j, u, m, hd, data), daemon=True).start()
    return jsonify(id=jid)


@bp.route('/api/ai-job/<jid>', methods=['GET'])
def ai_job_poll(jid):
    usr = _user()
    if not usr:
        return err('Login akun Hka dulu.', 401)
    j = _JOBS.get(jid)
    if not j or j['uid'] != usr['id']:
        return err('Job tidak ditemukan atau sudah kedaluwarsa.', 404)
    try:
        off = max(0, int(request.args.get('from') or 0))
        wait = min(25.0, max(0.0, float(request.args.get('wait') or 20)))
    except ValueError:
        off, wait = 0, 20.0
    end = time.time() + wait
    with j['cv']:
        while j['status'] is None or (len(j['buf']) <= off and not j['done']):
            left = end - time.time()
            if left <= 0:
                break
            j['cv'].wait(left)
        chunk = bytes(j['buf'][off:off + 262144])
        nxt = off + len(chunk)
        done = j['done'] and nxt >= len(j['buf'])
        st, ct = j['status'] or 0, j['ctype']
    j['ts'] = time.time()
    return Response(chunk, status=200, content_type='application/octet-stream', headers={
        'X-Job-Status': str(st), 'X-Job-Type': ct, 'X-Job-Next': str(nxt), 'X-Job-Done': '1' if done else '0',
        'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})


@bp.route('/api/ai-job/<jid>/cancel', methods=['POST'])
def ai_job_cancel(jid):
    usr = _user()
    j = _JOBS.get(jid)
    if usr and j and j['uid'] == usr['id']:
        j['stop'].set()
        with _JLOCK:
            _JOBS.pop(jid, None)
    return jsonify(ok=True)


def _sol_left(uid):
    r = q('SELECT sol_used FROM hka_users WHERE id=?', (uid,)).fetchone()
    return max(0, SOL_FREE - int((r['sol_used'] if r else 0) or 0))


@bp.get('/api/sol/status')
def sol_status():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    return jsonify(enabled=bool(SOL_KEY), free=SOL_FREE, left=_sol_left(u['id']))


@bp.post('/api/sol/chat')
def sol_chat():
    u = _user()
    if not u:
        return err('Login akun Hka dulu untuk memakai trial GPT-6.2 Sol.', 401)
    if not SOL_KEY:
        return err('Trial GPT-6.2 Sol belum diaktifkan di server (HKA_SOL_KEY kosong).', 503)
    d = request.get_json(silent=True) or {}
    if not isinstance(d.get('messages'), list):
        return err('Body tidak valid.')
    # klaim 1 jatah secara atomik; gagal bila sudah habis
    cur = q('UPDATE hka_users SET sol_used=COALESCE(sol_used,0)+1 WHERE id=? AND COALESCE(sol_used,0)<?', (u['id'], SOL_FREE))
    db().commit()
    if cur.rowcount < 1:
        return err('Trial GPT-6.2 Sol habis (%d pesan per akun). Pemakaian selanjutnya berbayar. Pakai model lain atau isi API key sendiri.' % SOL_FREE, 402)
    uid = u['id']
    refund_sql = 'UPDATE hka_users SET sol_used=' + ('GREATEST' if PG else 'MAX') + '(COALESCE(sol_used,0)-1,0) WHERE id=?'
    d['model'] = SOL_MODEL
    d['stream'] = True
    d.setdefault('reasoning_effort', 'low')  # tanpa ini model bisa diam lama sebelum mulai menjawab
    body = json.dumps(d).encode()
    if len(body) > 8_000_000:
        _db_exec(refund_sql, (uid,))
        return err('Pesan terlalu besar.', 413)
    left = _sol_left(uid)
    req = urllib.request.Request(SOL_BASE + '/chat/completions', data=body, method='POST',
                                 headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + SOL_KEY})
    qu, stop, box = queue.Queue(), threading.Event(), {}

    def work():
        try:
            try:
                r = _opener.open(req, timeout=300)
            except urllib.error.HTTPError as e:
                qu.put(('h', e.code, e.read(4000)))
                e.close()
                return
            box['r'] = r
            qu.put(('o', None))
            _pump(r, qu, stop)
        except Exception as x:
            qu.put(('x', x))
    threading.Thread(target=work, daemon=True).start()

    def gen():
        t0, shown, last = time.time(), False, b''
        try:
            yield _sse({'hka': 'Menghubungi model…'})
            while True:
                try:
                    it = qu.get(timeout=5)
                except queue.Empty:
                    if shown:
                        if last[-2:] == b'\n\n' or not last:
                            yield KA
                    elif last[-2:] == b'\n\n' or not last:
                        yield _sse({'hka': 'Model masih berpikir… %d dtk' % (time.time() - t0)})
                    continue
                k = it[0]
                if k == 'o':
                    yield _sse({'hka': 'Model mulai berpikir…'})
                    continue
                if k == 'c':
                    last = (last + it[1])[-2:]
                    if _CONTENT.search(it[1]):
                        shown = True
                    yield it[1]
                    continue
                if k == 'e':
                    return
                if not shown:
                    _db_exec(refund_sql, (uid,))
                msg = 'Server router tidak terjangkau.'
                if k == 'h':
                    msg = 'Router menolak (kode %d).' % it[1]
                    try:
                        j = json.loads(it[2])
                        e = j.get('error', j) if isinstance(j, dict) else j
                        m = e.get('message') if isinstance(e, dict) else e
                        if m:
                            msg += ' ' + str(m)[:240]
                    except Exception:
                        pass
                if not shown:
                    msg += ' Jatah trial tidak terpakai.'
                yield _sse({'error': {'message': msg}})
                yield b'data: [DONE]\n\n'
                return
        finally:
            stop.set()
            try:
                box['r'].close()
            except Exception:
                pass
    return Response(gen(), mimetype='text/event-stream',
                    headers={'X-Accel-Buffering': 'no', 'Cache-Control': 'no-cache', 'X-Sol-Left': str(left)})


class _KeyPool:
    """Key bergiliran (round-robin) + batas RPM per key + jeda (cooldown) bila provider menolak."""

    def __init__(s, keys, rpm):
        s.k, s.rpm, s.rr, s.lk = keys, rpm, 0, threading.Lock()
        s.hits = [[] for _ in keys]
        s.cool = [0.0] * len(keys)
        s.err = [''] * len(keys)

    def take(s, skip=()):
        """(index, 0) bila ada key siap; (None, detik) bila harus menunggu; (None, None) bila semua sudah dicoba."""
        with s.lk:
            now, n, soon = time.time(), len(s.k), None
            for off in range(n):
                i = (s.rr + off) % n
                if i in skip:
                    continue
                h = s.hits[i] = [t for t in s.hits[i] if now - t < 60]
                ready = max(s.cool[i] - now, 0)
                if len(h) >= s.rpm:
                    ready = max(ready, 60 - (now - h[0]))
                if ready <= 0:
                    h.append(now)
                    s.rr = (i + 1) % n
                    return i, 0
                soon = ready if soon is None else min(soon, ready)
            return None, soon

    def note(s, i, text):
        s.err[i] = text

    def why(s):
        now = time.time()
        return ' | '.join('key %d: %s' % (i + 1, s.err[i]) for i in range(len(s.k)) if s.err[i] and s.cool[i] > now)

    def penalize(s, i, sec):
        with s.lk:
            s.cool[i] = max(s.cool[i], time.time() + sec)


_AG_POOL = _KeyPool(AG_KEYS, AG_RPM)
_AG_U, _AG_UL = {}, threading.Lock()


def _ag_user_ok(uid):
    with _AG_UL:
        now = time.time()
        h = [t for t in _AG_U.get(uid, []) if now - t < 60]
        if len(h) >= AG_URPM:
            _AG_U[uid] = h
            return int(60 - (now - h[0])) + 1
        h.append(now)
        _AG_U[uid] = h
        return 0


@bp.get('/api/hka/status')
def hka_status():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    return jsonify(enabled=bool(AG_KEYS and AG_MODEL), keys=len(AG_KEYS), rpm=AG_RPM)


@bp.post('/api/hka/chat')
def hka_chat():
    u = _user()
    if not u:
        return err('Login akun Hka dulu untuk memakai HKA Code.', 401)
    if not (AG_KEYS and AG_MODEL):
        return err('HKA Code belum diaktifkan di server (isi HKA_AGENT_KEYS di .env).', 503)
    d = request.get_json(silent=True) or {}
    if not isinstance(d.get('messages'), list):
        return err('Body tidak valid.')
    w = _ag_user_ok(u['id'])
    if w:
        return err('Terlalu cepat. Tunggu %d detik lalu kirim lagi (batas %d pesan per menit).' % (w, AG_URPM), 429)
    d['model'] = AG_MODEL   # hanya nama model; isi pesan dan parameter lain tidak diubah
    d['stream'] = True
    body = json.dumps(d).encode()
    if len(body) > 8_000_000:
        return err('Pesan terlalu besar.', 413)
    qu, stop, box = queue.Queue(), threading.Event(), {}

    def work():
        tried, t0, last_err = set(), time.time(), None
        try:
            while not stop.is_set():
                i, wt = _AG_POOL.take(tried)
                if i is None:
                    if wt is None:   # semua key sudah dicoba dan gagal
                        qu.put(('h', last_err or 503, b''))
                        return
                    if time.time() - t0 + wt > AG_WAIT:
                        _w = _AG_POOL.why()
                        qu.put(('h', 429, json.dumps({'error': {'message': 'Semua key sedang penuh atau ditolak provider.' + (' Alasan terakhir: ' + _w if _w else '')}}).encode()))
                        return
                    qu.put(('s', 'Antre, menunggu slot key… %d dtk' % (wt + 0.99)))
                    stop.wait(min(wt, 2) + 0.05)
                    continue
                req = urllib.request.Request(AG_BASE + '/chat/completions', data=body, method='POST',
                                             headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + AG_KEYS[i]})
                try:
                    r = _opener.open(req, timeout=300)
                except urllib.error.HTTPError as e:
                    raw = e.read(4000)
                    ra = e.headers.get('Retry-After') if e.headers else None
                    e.close()
                    last_err = e.code
                    try:
                        _j = json.loads(raw)
                        _e = _j.get('error', _j) if isinstance(_j, dict) else _j
                        _m = _e.get('message') if isinstance(_e, dict) else _e
                    except Exception:
                        _m = None
                    _AG_POOL.note(i, 'kode %s %s' % (e.code, str(_m or '')[:120]))
                    if e.code in (401, 402, 403):
                        _AG_POOL.penalize(i, 900)
                    elif e.code == 429:
                        _AG_POOL.penalize(i, min(max(float(ra), 1), 120) if ra and ra.replace('.', '', 1).isdigit() else 20)
                    elif e.code in (408, 500, 502, 503, 504):
                        _AG_POOL.penalize(i, 5)
                    else:
                        qu.put(('h', e.code, raw))   # 400 dsb: salah di permintaan, ganti key tidak membantu
                        return
                    tried.add(i)
                    if len(tried) >= min(len(AG_KEYS), 8):
                        qu.put(('h', e.code, raw))
                        return
                    qu.put(('s', 'Key %d dilewati (kode %d), mencoba key lain…' % (i + 1, e.code)))
                    continue
                except Exception as x:
                    _AG_POOL.note(i, 'tidak terhubung (%s)' % str(x)[:80])
                    _AG_POOL.penalize(i, 5)
                    tried.add(i)
                    last_err = last_err or 0
                    if len(tried) >= min(len(AG_KEYS), 8):
                        qu.put(('x', x))
                        return
                    continue
                box['r'] = r
                qu.put(('o', None))
                _pump(r, qu, stop)
                return
        except Exception as x:
            qu.put(('x', x))
    threading.Thread(target=work, daemon=True).start()

    def gen():
        t0, shown, last = time.time(), False, b''
        try:
            yield _sse({'hka': 'Menghubungi HKA Code…'})
            while True:
                try:
                    it = qu.get(timeout=5)
                except queue.Empty:
                    if shown:
                        if last[-2:] == b'\n\n' or not last:
                            yield KA
                    elif last[-2:] == b'\n\n' or not last:
                        yield _sse({'hka': 'Model masih berpikir… %d dtk' % (time.time() - t0)})
                    continue
                k = it[0]
                if k == 's':
                    if not shown:
                        yield _sse({'hka': it[1]})
                    continue
                if k == 'o':
                    yield _sse({'hka': 'Model mulai berpikir…'})
                    continue
                if k == 'c':
                    last = (last + it[1])[-2:]
                    if _CONTENT.search(it[1]):
                        shown = True
                    yield it[1]
                    continue
                if k == 'e':
                    return
                msg = 'Server model tidak terjangkau.'
                if k == 'h':
                    msg = 'Provider menolak (kode %s).' % it[1]
                    try:
                        j = json.loads(it[2])
                        e = j.get('error', j) if isinstance(j, dict) else j
                        m = e.get('message') if isinstance(e, dict) else e
                        if m:
                            msg += ' ' + str(m)[:240]
                    except Exception:
                        pass
                yield _sse({'error': {'message': msg}})
                yield b'data: [DONE]\n\n'
                return
        finally:
            stop.set()
            try:
                box['r'].close()
            except Exception:
                pass
    return Response(gen(), mimetype='text/event-stream',
                    headers={'X-Accel-Buffering': 'no', 'Cache-Control': 'no-cache'})


@bp.get('/health')
def health():
    return jsonify(ok=not INIT_ERR, db='postgres' if PG else 'sqlite', error=INIT_ERR or None), (500 if INIT_ERR else 200)


@bp.get('/api/config')
def config():
    e = os.environ.get
    return jsonify(quota=QUOTA, apiKey=FB_KEY, authDomain=e('HKA_FB_AUTH_DOMAIN', ''), projectId=FB_PROJECT, appId=e('HKA_FB_APP_ID', ''))


@bp.post('/api/google')
def google():
    if _limited():
        return err('Terlalu banyak percobaan, coba lagi nanti', 429)
    d = request.get_json(silent=True) or {}
    try:
        gu = _google(str(d.get('idToken', '')))
    except RuntimeError as e:
        return err(str(e), 503)
    if not gu:
        return err('Login Google tidak valid', 401)
    email = (gu.get('email') or '').lower()
    name = (gu.get('displayName') or email.split('@')[0] or 'Pengguna')[:60]
    photo = gu.get('photoUrl') or ''
    if not photo.startswith('https://'):
        photo = ''
    gid = gu['localId']
    existed = q('SELECT 1 FROM hka_users WHERE gid=?', (gid,)).fetchone()
    if not existed and email and gu.get('emailVerified'):
        old = q('SELECT id FROM hka_users WHERE lower(email)=? ORDER BY id LIMIT 1', (email,)).fetchone()
        if old:
            q('UPDATE hka_users SET gid=? WHERE id=?', (gid, old['id']))
            existed = old
    q("INSERT INTO hka_users(gid,email,name,photo,created) VALUES(?,?,?,?,?) ON CONFLICT(gid) DO UPDATE SET email=COALESCE(NULLIF(excluded.email,''),hka_users.email),photo=CASE WHEN COALESCE(hka_users.photo_c,0)=1 THEN hka_users.photo ELSE excluded.photo END",
      (gid, email, name, photo, int(time.time())))
    u = q('SELECT ' + COLS + ' FROM hka_users WHERE gid=?', (gid,)).fetchone()
    if not u['username']:
        q('UPDATE hka_users SET username=? WHERE id=?', (_default_username(email), u['id']))
        u = q('SELECT ' + COLS + ' FROM hka_users WHERE gid=?', (gid,)).fetchone()
    db().commit()
    return jsonify(token=_sign(u['id']), user=dict(_pub(u), isNew=not existed))


def _default_username(email):
    base = re.sub(r'[^a-z0-9_.]', '', email.split('@')[0].lower())[:16]
    base = (base + 'user')[:16] if len(base) < 3 else base
    cand, n = base, 0
    while q('SELECT 1 FROM hka_users WHERE username=?', (cand,)).fetchone():
        n += 1
        cand = f'{base}{n}'
    return cand


def _stamp(d):
    b = base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip('=')
    return b + '.' + hmac.new(SECRET, b.encode(), hashlib.sha256).hexdigest()


def _unstamp(s):
    try:
        b, sig = s.split('.')
        if not hmac.compare_digest(sig, hmac.new(SECRET, b.encode(), hashlib.sha256).hexdigest()):
            return None
        d = json.loads(base64.urlsafe_b64decode(b + '=' * (-len(b) % 4)))
        return d if d.get('e', 0) > time.time() else None
    except Exception:
        return None


def _dc_redir():
    r = os.environ.get('HKA_DISCORD_REDIRECT', '').strip()
    if r:
        return r
    u = re.sub(r'/discord/(start|cb)$', '', request.base_url) + '/discord/cb'
    if request.headers.get('X-Forwarded-Proto', '').split(',')[0].strip() == 'https':
        u = re.sub(r'^http://', 'https://', u)
    return u


def _dc_page(o, **d):
    d['hka'] = 'discord'
    js = json.dumps(d).replace('<', '\\u003c')
    return Response('<!doctype html><meta charset=utf-8><title>Discord</title><p style="font:15px sans-serif;padding:24px">Menyelesaikan masuk</p><script>try{opener.postMessage(' + js + ',' + json.dumps(o) + ')}catch(e){}close()</script>', mimetype='text/html')


def _dc_http(url, data=None, tok=None):
    h = {'User-Agent': 'HKA (hka-fragment, 1.0)', 'Accept': 'application/json'}
    if tok:
        h['Authorization'] = 'Bearer ' + tok
    if data is not None:
        data = urllib.parse.urlencode(data).encode()
        h['Content-Type'] = 'application/x-www-form-urlencoded'
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=10) as r:
        return json.load(r)


@bp.get('/api/discord/start')
def discord_start():
    o = request.args.get('o', '').rstrip('/').lower()
    p = urllib.parse.urlparse(o)
    if p.scheme not in ('http', 'https') or not (o in ORIGINS or p.netloc == request.host.lower()):
        return 'Origin tidak diizinkan. Atur HKA_ORIGIN.', 400
    cid, sec = os.environ.get('HKA_DISCORD_ID', '').strip(), os.environ.get('HKA_DISCORD_SECRET', '').strip()
    if not cid or not sec:
        return _dc_page(o, error='Discord belum diatur di server (HKA_DISCORD_ID dan HKA_DISCORD_SECRET)')
    qs = urllib.parse.urlencode({'client_id': cid, 'response_type': 'code', 'scope': 'identify email', 'redirect_uri': _dc_redir(),
                                 'state': _stamp({'o': o, 'e': int(time.time()) + 600, 'n': secrets.token_hex(8)}), 'prompt': 'none'})
    return Response(status=302, headers={'Location': 'https://discord.com/oauth2/authorize?' + qs})


@bp.get('/api/discord/cb')
def discord_cb():
    st = _unstamp(request.args.get('state', ''))
    if not st:
        return 'Sesi Discord tidak valid atau kedaluwarsa. Tutup jendela ini dan coba lagi.', 400
    o, code = st['o'], request.args.get('code', '')
    if request.args.get('error') or not code:
        return _dc_page(o, error='Masuk dibatalkan')
    if _limited():
        return _dc_page(o, error='Terlalu banyak percobaan, coba lagi nanti')
    try:
        t = _dc_http('https://discord.com/api/oauth2/token', {'client_id': os.environ.get('HKA_DISCORD_ID', '').strip(), 'client_secret': os.environ.get('HKA_DISCORD_SECRET', '').strip(),
                                                              'grant_type': 'authorization_code', 'code': code, 'redirect_uri': _dc_redir()})
        me = _dc_http('https://discord.com/api/users/@me', tok=t['access_token'])
    except Exception:
        return _dc_page(o, error='Verifikasi Discord gagal')
    did = str(me.get('id', ''))
    if not re.fullmatch(r'\d{5,25}', did):
        return _dc_page(o, error='Akun Discord tidak valid')
    gid = 'discord:' + did
    email = (me.get('email') or '').lower() if me.get('verified') else ''
    dun = re.sub(r'[^a-z0-9_.]', '', str(me.get('username', '')).lower())
    name = str(me.get('global_name') or me.get('username') or 'Pengguna')[:60]
    av = str(me.get('avatar') or '')
    photo = f'https://cdn.discordapp.com/avatars/{did}/{av}.png?size=256' if re.fullmatch(r'[A-Za-z0-9_]{5,64}', av) else ''
    sel = 'SELECT ' + COLS + ' FROM hka_users WHERE '
    u = None
    lk = q('SELECT uid FROM hka_links WHERE gid=?', (gid,)).fetchone()
    if lk:
        u = q(sel + 'id=?', (lk['uid'],)).fetchone()
    if not u:
        u = q(sel + 'gid=?', (gid,)).fetchone()
    if not u and email:
        u = q(sel + 'lower(email)=? ORDER BY id LIMIT 1', (email,)).fetchone()
    isnew = not u
    if isnew:
        q('INSERT INTO hka_users(gid,email,name,photo,created) VALUES(?,?,?,?,?)', (gid, email, name, photo, int(time.time())))
        u = q(sel + 'gid=?', (gid,)).fetchone()
        q('UPDATE hka_users SET username=? WHERE id=?', (_default_username(dun or 'discord'), u['id']))
    q('INSERT INTO hka_links(gid,uid) VALUES(?,?) ON CONFLICT(gid) DO UPDATE SET uid=excluded.uid', (gid, u['id']))
    q("UPDATE hka_users SET email=COALESCE(NULLIF(email,''),?), photo=CASE WHEN COALESCE(photo_c,0)=1 OR (COALESCE(photo,'')<>'' AND gid<>?) THEN photo ELSE ? END WHERE id=?",
      (email, gid, photo, u['id']))
    db().commit()
    u = q(sel + 'id=?', (u['id'],)).fetchone()
    return _dc_page(o, token=_sign(u['id']), user=dict(_pub(u), isNew=isnew))


@bp.post('/api/login')
def login():
    if _limited():
        return err('Terlalu banyak percobaan, coba lagi nanti', 429)
    d = request.get_json(silent=True) or {}
    ident, pw = str(d.get('id', '')).strip().lower(), str(d.get('password', ''))
    u = q('SELECT ' + COLS + ',pw_salt FROM hka_users WHERE username=? OR email=?', (ident, ident)).fetchone()
    if not u or not u['pw_hash'] or not hmac.compare_digest(u['pw_hash'], _hash(pw, u['pw_salt'])):
        return err('Username atau kata sandi salah, atau akun belum punya kata sandi', 401)
    return jsonify(token=_sign(u['id']), user=_pub(u))


@bp.post('/api/profile')
def profile():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    d = request.get_json(silent=True) or {}
    if 'name' in d:
        nm = str(d['name']).strip()[:60]
        if not nm:
            return err('Nama tidak boleh kosong')
        q('UPDATE hka_users SET name=? WHERE id=?', (nm, u['id']))
    if 'photo' in d:
        ph = str(d['photo'] or '')
        if ph and (len(ph) > 150000 or not re.fullmatch(r'data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+', ph)):
            return err('Foto tidak valid atau terlalu besar')
        q('UPDATE hka_users SET photo=?, photo_c=? WHERE id=?', (ph, 1 if ph else 0, u['id']))
    if 'username' in d:
        un = str(d['username']).strip().lower()
        if not re.fullmatch(r'[a-z0-9_.]{3,20}', un):
            return err('Username 3-20 karakter: huruf kecil, angka, titik, garis bawah')
        if q('SELECT 1 FROM hka_users WHERE username=? AND id<>?', (un, u['id'])).fetchone():
            return err('Username sudah dipakai', 409)
        q('UPDATE hka_users SET username=? WHERE id=?', (un, u['id']))
    pw = d.get('password')
    if pw:
        pw = str(pw)
        if len(pw) < 8:
            return err('Kata sandi minimal 8 karakter')
        if not (re.search(r'\d', pw) and re.search(r'[A-Z]', pw) and re.search(r'[a-z]', pw) and re.search(r'[^A-Za-z0-9]', pw)):
            return err('Kata sandi harus memuat angka, huruf besar, huruf kecil, dan karakter spesial')
        salt = secrets.token_hex(16)
        q('UPDATE hka_users SET pw_salt=?,pw_hash=? WHERE id=?', (salt, _hash(pw, salt), u['id']))
    db().commit()
    return jsonify(user=_pub(q('SELECT ' + COLS + ' FROM hka_users WHERE id=?', (u['id'],)).fetchone()))


@bp.get('/api/me')
def me():
    u = _user()
    return jsonify(user=_pub(u)) if u else err('Belum masuk', 401)


@bp.get('/api/files')
def files_get():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    rows = q('SELECT path,content,updated FROM hka_files WHERE uid=?', (u['id'],)).fetchall()
    return jsonify(files={r['path']: r['content'] for r in rows}, times={r['path']: r['updated'] for r in rows})


@bp.put('/api/files')
def files_put():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    d = request.get_json(silent=True) or {}
    put, dele = d.get('files') or {}, d.get('deleted') or []
    if not isinstance(put, dict) or not isinstance(dele, list):
        return err('Format salah')
    total = 0
    now = int(time.time())
    for p, t in put.items():
        if not _path_ok(p) or not isinstance(t, str):
            return err('Nama berkas tidak valid: ' + str(p)[:80])
        if len(t) > MAX_FILE:
            return err('Berkas terlalu besar: ' + p, 413)
        total += len(t)
    if _used(u['id']) + total > QUOTA:
        return err('Penyimpanan penuh', 413)
    for p, t in put.items():
        q('INSERT INTO hka_files(uid,path,content,updated) VALUES(?,?,?,?) ON CONFLICT(uid,path) DO UPDATE SET content=excluded.content,updated=excluded.updated', (u['id'], p, t, now))
    for p in dele:
        if _path_ok(p):
            q('DELETE FROM hka_files WHERE uid=? AND path=?', (u['id'], p))
    db().commit()
    return jsonify(ok=True)


@bp.get('/api/zip')
def zip_all():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    buf = tempfile.TemporaryFile()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for r in q('SELECT path,content FROM hka_files WHERE uid=?', (u['id'],)).fetchall():
            z.writestr(r['path'][len(HOME):], r['content'])
        for r in q('SELECT path,fid FROM hka_blobs WHERE uid=?', (u['id'],)).fetchall():
            fp = _bp(u['id'], r['fid'])
            if os.path.exists(fp):
                z.write(fp, r['path'][len(HOME):])
    buf.seek(0)
    return send_file(buf, mimetype='application/zip', as_attachment=True, download_name='hka-fragment.zip')


# ---- proyek akun: berkas besar/biner (gambar, zip, video, dll) disimpan di disk, batas = QUOTA ----
def _bp(uid, fid):
    d = os.path.join(DATA, str(uid))
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, fid)


def _used(uid):
    a = q('SELECT COALESCE(SUM(LENGTH(content)),0) AS t FROM hka_files WHERE uid=?', (uid,)).fetchone()['t']
    b = q('SELECT COALESCE(SUM(size),0) AS t FROM hka_blobs WHERE uid=?', (uid,)).fetchone()['t']
    return int(a) + int(b)


@bp.get('/api/meta')
def meta():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    bl = {r['path']: {'size': int(r['size']), 'mime': r['mime'], 'updated': r['updated']} for r in q('SELECT path,size,mime,updated FROM hka_blobs WHERE uid=?', (u['id'],)).fetchall()}
    dirs = [r['path'] for r in q('SELECT path FROM hka_dirs WHERE uid=?', (u['id'],)).fetchall()]
    return jsonify(blobs=bl, dirs=dirs, used=_used(u['id']), quota=QUOTA)


@bp.put('/api/blob')
def blob_put():
    """Unggah per potongan: ?path=&offset=&total= , badan = byte mentah. Potongan pertama (offset 0) membuat/menimpa berkas."""
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    p = request.args.get('path', '')
    try:
        off, total = int(request.args.get('offset', 0)), int(request.args.get('total', 0))
    except ValueError:
        return err('Parameter salah')
    if not _path_ok(p) or off < 0 or total < 0 or off > total:
        return err('Nama berkas atau parameter tidak valid')
    row = q('SELECT fid,size FROM hka_blobs WHERE uid=? AND path=?', (u['id'], p)).fetchone()
    if off == 0 and _used(u['id']) - (int(row['size']) if row else 0) + total > QUOTA:
        return err('Penyimpanan penuh', 413)
    fid = row['fid'] if row else secrets.token_hex(12)
    fp = _bp(u['id'], fid)
    if off and not os.path.exists(fp):
        return err('Potongan sebelumnya hilang, ulangi unggahan', 409)
    n = 0
    with open(fp, 'r+b' if off else 'wb') as f:
        f.seek(off)
        while True:
            b = request.stream.read(1 << 20)
            if not b:
                break
            f.write(b)
            n += len(b)
    mime = mimetypes.guess_type(p)[0] or 'application/octet-stream'
    q('DELETE FROM hka_files WHERE uid=? AND path=?', (u['id'], p))
    q('INSERT INTO hka_blobs(uid,path,fid,size,mime,updated) VALUES(?,?,?,?,?,?) ON CONFLICT(uid,path) DO UPDATE SET size=excluded.size,mime=excluded.mime,updated=excluded.updated',
      (u['id'], p, fid, off + n, mime, int(time.time())))
    db().commit()
    return jsonify(ok=True, size=off + n)


@bp.get('/api/blob')
def blob_get():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    p = request.args.get('path', '')
    r = q('SELECT fid,mime FROM hka_blobs WHERE uid=? AND path=?', (u['id'], p)).fetchone()
    fp = _bp(u['id'], r['fid']) if r else ''
    if not r or not os.path.exists(fp):
        return err('Tidak ada', 404)
    return send_file(fp, mimetype=r['mime'], conditional=True, as_attachment=request.args.get('dl') == '1', download_name=os.path.basename(p))


def _rm_prefix(uid, p):
    """Hapus berkas (teks/blob) dan folder di bawah p, termasuk p sendiri."""
    for r in q('SELECT path,fid FROM hka_blobs WHERE uid=? AND path LIKE ?', (uid, p + '%')).fetchall():
        if r['path'] == p or r['path'].startswith(p + '/'):
            try:
                os.remove(_bp(uid, r['fid']))
            except OSError:
                pass
            q('DELETE FROM hka_blobs WHERE uid=? AND path=?', (uid, r['path']))
    for t in ('hka_files', 'hka_dirs'):
        for r in q('SELECT path FROM ' + t + ' WHERE uid=? AND path LIKE ?', (uid, p + '%')).fetchall():
            if r['path'] == p or r['path'].startswith(p + '/'):
                q('DELETE FROM ' + t + ' WHERE uid=? AND path=?', (uid, r['path']))


@bp.delete('/api/blob')
def blob_del():
    u = _user()
    p = request.args.get('path', '')
    if not u:
        return err('Belum masuk', 401)
    if not _path_ok(p) or p.rstrip('/') == HOME.rstrip('/'):
        return err('Jalur tidak valid')
    _rm_prefix(u['id'], p)
    db().commit()
    return jsonify(ok=True)


@bp.post('/api/dir')
def dir_add():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    p = str((request.get_json(silent=True) or {}).get('path', ''))
    if not _path_ok(p):
        return err('Jalur tidak valid')
    q('INSERT INTO hka_dirs(uid,path) VALUES(?,?) ON CONFLICT(uid,path) DO NOTHING', (u['id'], p))
    db().commit()
    return jsonify(ok=True)


@bp.post('/api/move')
def move():
    """Pindah/ubah nama berkas biner atau folder (awalan jalur): {from,to}."""
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    d = request.get_json(silent=True) or {}
    a, b = str(d.get('from', '')), str(d.get('to', ''))
    if not (_path_ok(a) and _path_ok(b)) or b == a or b.startswith(a + '/'):
        return err('Jalur tidak valid')
    for t in ('hka_blobs', 'hka_files', 'hka_dirs'):
        for r in q('SELECT path FROM ' + t + ' WHERE uid=? AND path LIKE ?', (u['id'], a + '%')).fetchall():
            if r['path'] == a or r['path'].startswith(a + '/'):
                q('UPDATE ' + t + ' SET path=? WHERE uid=? AND path=?', (b + r['path'][len(a):], u['id'], r['path']))
    db().commit()
    return jsonify(ok=True)


@bp.get('/')
def page():
    p = os.path.join(HERE, 'HkaFragment.html')
    return send_file(p) if os.path.exists(p) else Response('HkaFragment.html tidak ada di folder ini', 404)


try:
    import hka_host
    hka_host.attach(bp, _user, err)
except Exception as _e:
    print('hka_host tidak dimuat:', _e)

try:
    import hka_copilot
    hka_copilot.attach(bp, _user, err)
except Exception as _e:
    print('hka_copilot tidak dimuat:', _e)


def create_app():
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = 64 * 1024 * 1024
    app.register_blueprint(bp)
    app.add_url_rule('/', 'root', page)
    def _pg(**_k):
        return page()
    for _i, _r in enumerate(('/dash', '/home', '/editor', '/search', '/terminal', '/settings', '/chat', '/chat/<cid>')):
        app.add_url_rule(_r, 'hkapg%d' % _i, _pg)
    @app.route('/hka-app.js')
    def _hka_js():
        r = send_file(os.path.join(HERE, 'hka-app.js'), mimetype='application/javascript')
        r.headers['Cache-Control'] = 'no-cache'
        return r
    try:
        import hka_legal
        hka_legal.attach(app)
    except Exception as _e:
        print('hka_legal tidak dimuat:', _e)
    return app


if __name__ == '__main__':
    import time as _t
    _port = int(os.environ.get('PORT') or os.environ.get('HKA_PORT') or os.environ.get('SERVER_PORT') or 17751)
    while True:  # exception tak tertangani: log lalu nyalakan ulang, jangan sampai proses mati
        try:
            create_app().run(host='0.0.0.0', port=_port, threaded=True, use_reloader=False)
            break
        except Exception as _e:
            print('server crash, nyala ulang:', _e, flush=True)
            _t.sleep(2)
