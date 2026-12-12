"""Backend Hka Fragment untuk server sendiri (Instabox / suga).

Jalan sendiri:   python hka_server.py        (port dari HKA_PORT, default 5100)
Gabung ke app:   from hka_server import bp ; app.register_blueprint(bp)

Daftar: HANYA lewat Firebase Auth (Google, GitHub, Apple, atau Microsoft). Setelah itu boleh atur username + kata sandi (/api/profile) lalu login lewat /api/login.

Env (boleh di sugaapp.env):
  TURSO_DATABASE_URL   URL Turso (libsql://nama-org.turso.io). Bila diisi, akun/login/berkas Hka disimpan di Turso (prioritas tertinggi).
  TURSO_AUTH_TOKEN     token database Turso (wajib bila TURSO_DATABASE_URL diisi)
  DATABASE_URL         URL Postgres langsung dari Prisma (postgres://...). Dipakai bila Turso kosong. Keduanya kosong = SQLite lokal.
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
  HKA_SMTP_HOST/PORT/USER/PASS, HKA_MAIL_FROM, HKA_MAIL_NAME  SendPulse SMTP (lihat hka_mail.py)
  HKA_MAIL_HOURLY      batas email per jam (default 45, free SendPulse 50)
  HKA_MAIL_DAILY       batas email per hari (default 380, free SendPulse 400)
  HKA_MAIL_MONTHLY     batas email per bulan (default 11500, free SendPulse 12000)
  HKA_MAIL_ALERT_FRAC  notifikasi login hanya dikirim bila pemakaian < pecahan ini dari batas (default 0.6)
Dependensi: flask, psycopg2-binary (hanya bila pakai DATABASE_URL), libsql (hanya bila pakai TURSO_DATABASE_URL).
"""
import base64, hashlib, hmac, io, json, mimetypes, os, re, secrets, shutil, sqlite3, subprocess, tempfile, time, urllib.request, urllib.error, zipfile
import ipaddress, socket, urllib.parse, threading, queue
import hka_crypto
try:
    import hka_mail
except Exception:
    hka_mail = None
from flask import Blueprint, Flask, Response, abort, g, jsonify, make_response, request, send_file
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
TURSO_URL = os.environ.get('TURSO_DATABASE_URL', '').strip()
TURSO_TOKEN = os.environ.get('TURSO_AUTH_TOKEN', '').strip()
TURSO = bool(TURSO_URL)
if TURSO:
    if not TURSO_TOKEN and TURSO_URL.startswith(('libsql://', 'https://', 'wss://')):
        raise RuntimeError('TURSO_AUTH_TOKEN wajib diisi bila TURSO_DATABASE_URL diisi.')
    import libsql
PG = not TURSO and URL.startswith(('postgres://', 'postgresql://'))
if PG:
    import psycopg2, psycopg2.extras


class _Row(tuple):
    """Baris hasil libsql: bisa diakses lewat indeks atau nama kolom, seperti sqlite3.Row."""
    def __new__(cls, names, vals):
        r = super().__new__(cls, vals)
        r._n = list(names)
        return r

    def __getitem__(self, k):
        return tuple.__getitem__(self, self._n.index(k) if isinstance(k, str) else k)

    def keys(self):
        return list(self._n)


class _TC:
    """Pembungkus cursor libsql supaya baris berupa _Row."""
    def __init__(self, cur):
        self._c = cur

    def execute(self, sql, args=()):
        self._c.execute(sql, tuple(args))
        return self

    def _names(self):
        return [d[0] for d in (self._c.description or [])]

    def fetchone(self):
        r = self._c.fetchone()
        return None if r is None else _Row(self._names(), r)

    def fetchall(self):
        n = self._names()
        return [_Row(n, r) for r in self._c.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())

    def __getattr__(self, k):
        return getattr(self._c, k)


class _TCONN:
    """Pembungkus koneksi libsql: antarmuka sama dengan sqlite3 yang dipakai kode lain."""
    def __init__(self, c):
        self._c = c

    def cursor(self):
        return _TC(self._c.cursor())

    def execute(self, sql, args=()):
        return self.cursor().execute(sql, args)

    def __getattr__(self, k):
        return getattr(self._c, k)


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


_POOL = None
_PLOCK = threading.Lock()


class _PC:
    """Pembungkus koneksi Postgres: close() mengembalikan ke pool (tanpa handshake TLS tiap request)."""
    def __init__(self, c, pooled):
        self._c, self._pooled = c, pooled

    def __getattr__(self, k):
        return getattr(self._c, k)

    def __enter__(self):
        return self._c.__enter__()

    def __exit__(self, *a):
        return self._c.__exit__(*a)

    def close(self):
        c, self._c = self._c, None
        if c is None:
            return
        if self._pooled:
            try:
                if c.closed:
                    _POOL.putconn(c, close=True)
                else:
                    c.rollback()
                    _POOL.putconn(c)
                return
            except Exception:
                pass
        try:
            c.close()
        except Exception:
            pass


def _connect():
    global _POOL
    if PG:
        import psycopg2.pool
        with _PLOCK:
            if _POOL is None:
                _POOL = psycopg2.pool.ThreadedConnectionPool(
                    1, int(os.environ.get('HKA_DB_POOL', 20)), URL,
                    keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=3)
        try:
            c = _POOL.getconn()
        except psycopg2.pool.PoolError:  # pool habis: koneksi biasa, ditutup betulan
            return _PC(psycopg2.connect(URL), False)
        if c.closed or c.info.transaction_status == psycopg2.extensions.TRANSACTION_STATUS_UNKNOWN:
            _POOL.putconn(c, close=True)
            c = _POOL.getconn()
        return _PC(c, True)
    if TURSO:
        return _TCONN(libsql.connect(TURSO_URL, auth_token=TURSO_TOKEN))
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def _init():
    # tabel berawalan hka_ supaya tidak bentrok dengan tabel Prisma lain
    pk = 'SERIAL' if PG else 'INTEGER'
    c = _connect()
    cur = c.cursor()
    if not PG and not TURSO:
        cur.execute('PRAGMA journal_mode=WAL')
    cur.execute(f'CREATE TABLE IF NOT EXISTS hka_users(id {pk} PRIMARY KEY, gid TEXT UNIQUE NOT NULL, email TEXT, name TEXT, created BIGINT)')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_files(uid INTEGER, path TEXT, content TEXT, updated BIGINT, PRIMARY KEY(uid,path))')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_blobs(uid INTEGER, path TEXT, fid TEXT, size BIGINT, mime TEXT, updated BIGINT, PRIMARY KEY(uid,path))')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_dirs(uid INTEGER, path TEXT, PRIMARY KEY(uid,path))')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_links(gid TEXT PRIMARY KEY, uid INTEGER)')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_pk(cid TEXT PRIMARY KEY, uid INTEGER, pub TEXT, ctr BIGINT, rp TEXT, name TEXT, created BIGINT, last BIGINT)')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_dev(uid INTEGER, dh TEXT, name TEXT, ip TEXT, first BIGINT, last BIGINT, rev INTEGER DEFAULT 0, PRIMARY KEY(uid,dh))')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_log(uid INTEGER, ts BIGINT, ip TEXT, net TEXT, ua TEXT, dh TEXT, how TEXT, ok INTEGER, risk INTEGER, why TEXT)')
    cur.execute('CREATE INDEX IF NOT EXISTS hka_log_u ON hka_log(uid,ts)')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_otp(k TEXT PRIMARY KEY, h TEXT, exp BIGINT, tries INTEGER, uid INTEGER)')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_mail(k TEXT PRIMARY KEY, n INTEGER)')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_rl(k TEXT PRIMARY KEY, n INTEGER, ts BIGINT)')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_fail(k TEXT PRIMARY KEY, n INTEGER, ts BIGINT, until BIGINT)')
    c.commit()
    for col in ('email_ok INTEGER DEFAULT 0', 'username TEXT', 'pw_salt TEXT', 'pw_hash TEXT', 'photo TEXT', 'ai_set TEXT', 'ai_ts BIGINT', 'photo_c INTEGER', 'sol_used INTEGER DEFAULT 0', 'totp_sec TEXT', 'totp_on INTEGER DEFAULT 0', 'totp_last BIGINT DEFAULT 0', 'rc TEXT', 'tmin BIGINT DEFAULT 0'):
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
                    cur.execute('UPDATE hka_users SET ai_set=' + ph + ', ai_ts=' + ph + ' WHERE id=' + ph, (hka_crypto.rebind(oid, kid, o[3]), o[4], kid))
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
if not INIT_ERR and os.environ.get('HKA_ENC_MIGRATE') == '1':
    try:
        _c = _connect()
        _n, _bad = hka_crypto.migrate(_c, PG, os.path.join(os.path.abspath(os.environ.get('HKA_HOST_DIR') or os.path.join(HERE, 'hostdata')), '.copilot_auth'))
        _c.close()
        print('migrasi enkripsi: diubah %d, gagal %d' % (_n, len(_bad)), flush=True)
    except Exception as e:
        print('migrasi enkripsi gagal:', type(e).__name__, flush=True)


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


COLS = 'id,email,name,username,photo,pw_hash,totp_on,tmin,email_ok'


def _sign(uid, dev='', ttl=None):
    body = base64.urlsafe_b64encode(json.dumps({'u': uid, 'e': int(time.time()) + (ttl or TOKEN_TTL_S), 'd': dev, 'i': int(time.time() * 1000)}).encode()).decode().rstrip('=')
    sig = hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()
    return f'{body}.{sig}'


def _verify(tok):
    try:
        body, sig = tok.split('.')
        if not hmac.compare_digest(sig, hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()):
            return None
        d = json.loads(base64.urlsafe_b64decode(body + '=' * (-len(body) % 4)))
        g.tk = d
        return d['u'] if d['e'] > time.time() else None
    except Exception:
        return None


def _tk_make(uid, path, ttl=600):
    body = base64.urlsafe_b64encode(json.dumps({'u': uid, 'p': path, 'e': int(time.time()) + ttl}).encode()).decode().rstrip('=')
    return body + '.' + hmac.new(SECRET, ('dl:' + body).encode(), hashlib.sha256).hexdigest()


def _tk_uid(k, path):
    """Tiket unduh sekali-bentuk: terikat ke path, umur pendek. Balikkan uid atau None."""
    try:
        body, sig = k.split('.')
        if not hmac.compare_digest(sig, hmac.new(SECRET, ('dl:' + body).encode(), hashlib.sha256).hexdigest()):
            return None
        d = json.loads(base64.urlsafe_b64decode(body + '=' * (-len(body) % 4)))
        return d['u'] if d['e'] > time.time() and d['p'] == path else None
    except Exception:
        return None


def _user(pending=False):
    h = request.headers.get('Authorization', '')
    uid = _verify(h[7:] if h.startswith('Bearer ') else request.args.get('t', ''))
    if not uid:
        return None
    u = q('SELECT ' + COLS + ' FROM hka_users WHERE id=?', (uid,)).fetchone()
    return _sec_gate(u, pending) if u else None


def _pub(u):
    return {'id': u['id'], 'email': u['email'], 'name': u['name'], 'username': u['username'], 'photo': u['photo'] or '', 'hasPw': bool(u['pw_hash']), 'emailOk': bool(u['email_ok']), 'mfa': bool(u['totp_on']), 'mfaReq': MFA_REQ}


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
_AIH = {'content-type', 'authorization', 'x-api-key', 'anthropic-version', 'anthropic-dangerous-direct-browser-access', 'x-goog-api-key', 'x-subscription-token'}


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
            d = hka_crypto.public(json.loads(r['ai_set'])) if r and r['ai_set'] else None
        except Exception:
            d = None
        return jsonify(data=d, ts=int((r['ai_ts'] if r else 0) or 0))
    d = request.get_json(silent=True) or {}
    inc = d.get('data') or {}
    if len(json.dumps(inc)) > 200000:
        return err('Pengaturan terlalu besar.', 413)
    r = q('SELECT ai_set FROM hka_users WHERE id=?', (u['id'],)).fetchone()
    try:
        old = json.loads(r['ai_set']) if r and r['ai_set'] else {}
    except Exception:
        old = {}
    try:
        new, skipped = hka_crypto.merge_for_store(u['id'], inc, old)
    except hka_crypto.CryptoError as ex:
        return err(str(ex), 503)
    raw = json.dumps(new, separators=(',', ':'))
    q('UPDATE hka_users SET ai_set=?, ai_ts=? WHERE id=?', (raw, int(d.get('ts') or time.time() * 1000), u['id']))
    db().commit()
    return jsonify(ok=True, data=hka_crypto.public(new), skipped=skipped)


def _fill_keys(uid, u, hd):
    """Ganti 'hkaref:' dengan key asli (hanya di memori backend). -> (url, headers, key yang dipakai)"""
    if hka_crypto.REF not in urllib.parse.unquote(u + ' ' + ' '.join(hd.values())):
        return u, hd, []
    r = q('SELECT ai_set FROM hka_users WHERE id=?', (uid,)).fetchone()
    return hka_crypto.resolve(uid, json.loads(r['ai_set']) if r and r['ai_set'] else {}, u, hd)


class _Redacted:
    """Respons error provider bisa memantulkan key: sensor sebelum diteruskan."""
    def __init__(self, r, keys_):
        b = r.read(65536)
        for k in keys_:
            b = b.replace(k.encode(), b'[disensor]')
        self.code = getattr(r, 'status', None) or r.code
        self.headers = r.headers
        self._b = io.BytesIO(b)
        r.close()
        self.read, self.close = self._b.read, self._b.close


@bp.route('/api/ai-proxy', methods=['POST'])
def ai_proxy():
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
    try:
        u, hd, used = _fill_keys(usr['id'], u, hd)
    except hka_crypto.CryptoError as ex:
        return err(str(ex), 400)
    try:
        r = _opener.open(urllib.request.Request(u, data=data, headers=hd, method=m), timeout=300)
    except urllib.error.HTTPError as e:
        r = e
    except Exception:
        return err('Relay gagal terhubung ke provider.', 502)
    if used and (getattr(r, 'status', None) or r.code) >= 400:
        r = _Redacted(r, used)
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


def _job_start(j, u, m, hd, data, used=()):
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
    if used and (getattr(r, 'status', None) or r.code) >= 400:
        r = _Redacted(r, used)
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
    try:
        u, hd, used = _fill_keys(usr['id'], u, hd)
    except hka_crypto.CryptoError as ex:
        return err(str(ex), 400)
    _job_reap()
    with _JLOCK:
        if sum(1 for j in _JOBS.values() if j['uid'] == usr['id'] and not j['done']) >= 4:
            return err('Terlalu banyak permintaan AI berjalan sekaligus.', 429)
        jid = secrets.token_urlsafe(12)
        j = {'uid': usr['id'], 'ts': time.time(), 'buf': bytearray(), 'cv': threading.Condition(), 'status': None,
             'ctype': '', 'done': False, 'stop': threading.Event(), 'err': ''}
        _JOBS[jid] = j
    threading.Thread(target=_job_start, args=(j, u, m, hd, data, used), daemon=True).start()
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
    return jsonify(ok=not INIT_ERR, db='turso' if TURSO else 'postgres' if PG else 'sqlite', error=INIT_ERR or None), (500 if INIT_ERR else 200)


@bp.get('/api/config')
def config():
    e = os.environ.get
    return jsonify(quota=QUOTA, apiKey=FB_KEY, authDomain=e('HKA_FB_AUTH_DOMAIN', ''), projectId=FB_PROJECT, appId=e('HKA_FB_APP_ID', ''), mail=bool(hka_mail and hka_mail.ready()))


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
    if gu.get('emailVerified') and email:
        q('UPDATE hka_users SET email_ok=1 WHERE gid=?', (gid,))
    if not u['username']:
        q('UPDATE hka_users SET username=? WHERE id=?', (_default_username(email), u['id']))
    u = q('SELECT ' + COLS + ' FROM hka_users WHERE gid=?', (gid,)).fetchone()
    db().commit()
    return _issue(u, 'sosial', d.get('dev'), isNew=not existed)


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
                                 'state': _stamp({'o': o, 'e': int(time.time()) + 600, 'n': secrets.token_hex(8), 'dv': request.args.get('dv', '')[:64]}), 'prompt': 'none'})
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
    return _dc_page(o, **_issue(u, 'discord', st.get('dv', ''), raw=True, isNew=isnew))


@bp.post('/api/login')
def login():
    if _limited():
        return err('Terlalu banyak percobaan, coba lagi nanti', 429)
    d = request.get_json(silent=True) or {}
    ident, pw = str(d.get('id', '')).strip().lower()[:100], str(d.get('password', ''))[:200]
    ka, ki = 'a:' + ident, 'i:' + _ip()
    w = max(_lock(ka), _lock(ki))
    if w:
        return err('Terlalu banyak percobaan gagal. Coba lagi dalam %d detik' % w, 429)
    u = q('SELECT ' + COLS + ',pw_salt FROM hka_users WHERE username=? OR email=?', (ident, ident)).fetchone()
    h = _hash(pw, u['pw_salt'] if u and u['pw_salt'] else '00' * 16)
    if not u or not u['pw_hash'] or not hmac.compare_digest(u['pw_hash'], h):
        _fail(ka)
        _fail(ki, 15)
        if u:
            _log(u['id'], '', 'sandi', 0, 0, 'sandi salah')
        return err('Username atau kata sandi salah, atau akun belum punya kata sandi', 401)
    return _issue(u, 'sandi', d.get('dev'), ak=ka)


@bp.post('/api/profile')
def profile():
    u = _user(True)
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
    if pw and u['pw_hash'] and u['totp_on'] and not _stepup(u, d.get('code')):
        return err('Masukkan kode 2FA untuk mengganti kata sandi', 403)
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
    u = _user(True)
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


@bp.post('/api/dl-ticket')
def dl_ticket():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    p = (request.get_json(silent=True) or {}).get('path', '')
    if not isinstance(p, str) or not p or len(p) > 1000:
        return err('Path tidak valid')
    return jsonify(k=_tk_make(u['id'], p))


@bp.post('/api/logout')
def logout():
    # token tanpa status di server; klien membuangnya. Endpoint ini hanya konfirmasi.
    return jsonify(ok=True)


@bp.get('/api/zip')
def zip_all():
    uid = _tk_uid(request.args.get('k', ''), '*zip') if request.args.get('k') else None
    if not uid:
        u = _user()
        if not u:
            return err('Belum masuk', 401)
        uid = u['id']
    u = {'id': uid}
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
    p = request.args.get('path', '')
    uid = _tk_uid(request.args.get('k', ''), p) if request.args.get('k') else None
    if not uid:
        u = _user()
        if not u:
            return err('Belum masuk', 401)
        uid = u['id']
    u = {'id': uid}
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


# ===== KEAMANAN: 2FA TOTP, kode pemulihan, passkey, batas login, verifikasi perangkat, deteksi login mencurigakan =====
# Env: HKA_MFA_REQUIRED=1 (default, 2FA wajib semua akun) | HKA_TOKEN_DAYS=7 | HKA_TRUST_PROXY=1 (pakai X-Forwarded-For) | HKA_RPID (opsional)
import struct
try:
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import hashes
except Exception:
    ec = None
MFA_REQ = os.environ.get('HKA_MFA_REQUIRED', '1') != '0'
TOKEN_TTL_S = max(1, int(os.environ.get('HKA_TOKEN_DAYS', 7))) * 86400


def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip('=')


def _unb64(s):
    return base64.urlsafe_b64decode(str(s) + '=' * (-len(str(s)) % 4))


def _ip():
    if os.environ.get('HKA_TRUST_PROXY') == '1':
        return (request.headers.get('X-Forwarded-For', '').split(',')[0].strip() or request.remote_addr or '')[:64]
    return (request.remote_addr or '')[:64]


def _net(ip):
    try:
        a = ipaddress.ip_address(ip)
        return str(ipaddress.ip_network(ip + ('/24' if a.version == 4 else '/48'), strict=False))
    except Exception:
        return ip


def _uaname():
    ua = request.headers.get('User-Agent', '')
    br = next((n for p, n in (('Edg/', 'Edge'), ('OPR/', 'Opera'), ('Firefox/', 'Firefox'), ('Chrome/', 'Chrome'), ('Safari/', 'Safari')) if p in ua), 'Browser')
    os_ = next((n for p, n in (('Android', 'Android'), ('iPhone', 'iOS'), ('iPad', 'iOS'), ('Windows', 'Windows'), ('Mac OS', 'macOS'), ('Linux', 'Linux')) if p in ua), '?')
    return br + ' / ' + os_


def _tsign(o):
    body = _b64(json.dumps(o, separators=(',', ':')).encode())
    return body + '.' + hmac.new(SECRET, b'sec' + body.encode(), hashlib.sha256).hexdigest()


def _tload(t, kind):
    try:
        body, sig = str(t).split('.')
        if not hmac.compare_digest(sig, hmac.new(SECRET, b'sec' + body.encode(), hashlib.sha256).hexdigest()):
            return None
        o = json.loads(_unb64(body))
        return o if o.get('k') == kind and o['e'] > time.time() else None
    except Exception:
        return None


def _lock(k):
    r = q('SELECT until FROM hka_fail WHERE k=?', (k,)).fetchone()
    return max(0, int(r['until'] - time.time())) if r else 0


def _fail(k, lim=5):
    now = int(time.time())
    r = q('SELECT n,ts FROM hka_fail WHERE k=?', (k,)).fetchone()
    n = (r['n'] if r and now - r['ts'] < 3600 else 0) + 1
    un = now + min(900, 30 * 2 ** min(n - lim, 5)) if n >= lim else 0
    q('INSERT INTO hka_fail(k,n,ts,until) VALUES(?,?,?,?) ON CONFLICT(k) DO UPDATE SET n=excluded.n,ts=excluded.ts,until=excluded.until', (k, n, now, un))
    db().commit()


def _okk(k):
    if k:
        q('DELETE FROM hka_fail WHERE k=?', (k,))
        db().commit()


def _log(uid, dh, how, ok, risk, why):
    ip = _ip()
    q('INSERT INTO hka_log(uid,ts,ip,net,ua,dh,how,ok,risk,why) VALUES(?,?,?,?,?,?,?,?,?,?)', (uid, int(time.time()), ip, _net(ip), _uaname(), dh, how, ok, risk, why))
    if secrets.randbelow(20) == 0:
        q('DELETE FROM hka_log WHERE ts<?', (int(time.time()) - 90 * 86400,))
    db().commit()


def _dev(d):
    s = str((d or {}).get('dev', ''))
    return s if re.fullmatch(r'[0-9a-f]{32,64}', s) else secrets.token_hex(16)


def _dh(uid, dev):
    return hmac.new(SECRET, b'dev%d:' % uid + dev.encode(), hashlib.sha256).hexdigest()[:32]


# ---- TOTP (RFC 6238, tanpa dependensi) ----
def _hotp(sec, c):
    h = hmac.new(sec, struct.pack('>Q', c), hashlib.sha1).digest()
    o = h[-1] & 15
    return '%06d' % ((struct.unpack('>I', h[o:o + 4])[0] & 0x7fffffff) % 1000000)


def _ks(uid):
    return hmac.new(SECRET, b'totp%d' % uid, hashlib.sha256).digest()


def _xor(b, k):
    return bytes(x ^ y for x, y in zip(b, k))


def _totp_check(u, code):
    r = q('SELECT totp_sec,totp_last FROM hka_users WHERE id=?', (u['id'],)).fetchone()
    code = re.sub(r'\s', '', str(code or ''))
    if not r or not r['totp_sec'] or not re.fullmatch(r'\d{6}', code):
        return False
    sec, now = _xor(bytes.fromhex(r['totp_sec']), _ks(u['id'])), int(time.time() // 30)
    for c in (now - 1, now, now + 1):
        if c > (r['totp_last'] or 0) and hmac.compare_digest(_hotp(sec, c), code):
            q('UPDATE hka_users SET totp_last=? WHERE id=? AND COALESCE(totp_last,0)<?', (c, u['id'], c))
            db().commit()
            return True
    return False


# ---- kode pemulihan (sekali pakai, disimpan sebagai hash) ----
def _rch(c):
    return hmac.new(SECRET, b'rc' + c.encode(), hashlib.sha256).hexdigest()


def _rc_new(uid):
    cs = []
    for _ in range(10):
        c = ''.join(secrets.choice('abcdefghjkmnpqrstuvwxyz23456789') for _ in range(10))
        cs.append(c[:5] + '-' + c[5:])
    q('UPDATE hka_users SET rc=? WHERE id=?', (json.dumps([_rch(c) for c in cs]), uid))
    db().commit()
    return cs


def _rc_use(u, code):
    c = re.sub(r'[^a-z0-9]', '', str(code or '').lower())
    if len(c) != 10:
        return -1
    h = _rch(c[:5] + '-' + c[5:])
    hs = json.loads((q('SELECT rc FROM hka_users WHERE id=?', (u['id'],)).fetchone()['rc']) or '[]')
    for x in hs:
        if hmac.compare_digest(x, h):
            hs.remove(x)
            q('UPDATE hka_users SET rc=? WHERE id=?', (json.dumps(hs), u['id']))
            db().commit()
            return len(hs)
    return -1


def _mfa_ok(u, code, rc=True):
    if _totp_check(u, code):
        return ('totp', -1)
    if rc and not re.fullmatch(r'\d{6}', re.sub(r'\s', '', str(code or ''))):
        n = _rc_use(u, code)
        if n >= 0:
            return ('rc', n)
    return None


def _stepup(u, code):
    # aksi sensitif selalu minta kode 2FA segar, bukan sesi saja
    if not u['totp_on']:
        return True
    k = 'm:%d' % u['id']
    if _lock(k):
        return False
    if _mfa_ok(u, code, rc=False):
        _okk(k)
        return True
    _fail(k)
    return False


# ---- login: perangkat, skor risiko, penerbitan token ----
def _finish(u, dh, how, ak=None):
    uid, now, ip = u['id'], int(time.time()), _ip()
    dv = q('SELECT rev FROM hka_dev WHERE uid=? AND dh=?', (uid, dh)).fetchone()
    prior = q('SELECT 1 FROM hka_dev WHERE uid=? LIMIT 1', (uid,)).fetchone()
    risk, why = 0, []
    if prior and (not dv or dv['rev']):
        risk += 2
        why.append('perangkat baru')
    if prior and not q('SELECT 1 FROM hka_log WHERE uid=? AND ok=1 AND ts>? AND net=? LIMIT 1', (uid, now - 90 * 86400, _net(ip))).fetchone():
        risk += 1
        why.append('jaringan baru')
    f = q('SELECT COUNT(*) AS c, COUNT(DISTINCT ip) AS i FROM hka_log WHERE uid=? AND ok=0 AND ts>?', (uid, now - 900)).fetchone()
    if f['c'] >= 3:
        risk += 2
        why.append('banyak percobaan gagal')
    if f['i'] >= 3:
        risk += 1
        why.append('dari banyak IP')
    w = q("SELECT COUNT(*) AS c FROM hka_log WHERE uid=? AND ts>? AND (risk>=3 OR (ok=0 AND how IN ('2fa','passkey')))", (uid, now - 3 * 86400)).fetchone()['c']
    q('INSERT INTO hka_dev(uid,dh,name,ip,first,last,rev) VALUES(?,?,?,?,?,?,0) ON CONFLICT(uid,dh) DO UPDATE SET name=excluded.name,ip=excluded.ip,last=excluded.last,rev=0',
      (uid, dh, _uaname(), ip, now, now))
    _log(uid, dh, how, 1, risk, ', '.join(why))
    _okk(ak)
    out = {'token': _sign(uid, dh, 86400 if risk >= 3 else None), 'user': _pub(u)}
    if prior and u['email']:
        _alert(u, 'perangkat baru' in why, how)
    if risk >= 3:
        out['alert'] = 'Login mencurigakan (' + ', '.join(why) + '). Sesi dibatasi 1 hari.'
    elif w:
        out['alert'] = '%d aktivitas mencurigakan dalam 3 hari terakhir. Cek menu Keamanan.' % w
    return out


def _issue(u, how, dev='', raw=False, ak=None, isNew=None):
    dh = _dh(u['id'], _dev({'dev': dev}))
    if u['totp_on']:
        out = {'mfa': _tsign({'k': 'mfa', 'u': u['id'], 'd': dh, 'h': how, 'a': ak, 'e': int(time.time()) + 300}), 'user': {'name': u['name'], 'photo': u['photo'] or ''}}
    else:
        out = _finish(u, dh, how, ak)
        if isNew is not None:
            out['user']['isNew'] = isNew
    return out if raw else jsonify(out)


def _sec_gate(u, pending):
    d = (getattr(g, 'tk', None) or {}).get('d')
    if u['totp_on'] and (not d or (getattr(g, 'tk', None) or {}).get('i', 0) < (u['tmin'] or 0)):
        return None  # token lama (sebelum 2FA aktif) tidak berlaku lagi
    if d:
        r = q('SELECT rev FROM hka_dev WHERE uid=? AND dh=?', (u['id'], d)).fetchone()
        if not r or r['rev']:
            return None
    if MFA_REQ and not u['totp_on'] and not pending:
        abort(make_response(jsonify(error='Aktifkan 2FA dulu untuk melanjutkan', need2fa=True), 403))
    return u


@bp.post('/api/login/2fa')
def login2fa():
    d = request.get_json(silent=True) or {}
    t = _tload(d.get('mfa'), 'mfa')
    if not t:
        return err('Sesi verifikasi habis. Masuk ulang.', 401)
    ks = ('m:%d' % t['u'], 'i:' + _ip())
    w = max(_lock(k) for k in ks)
    if w:
        return err('Terlalu banyak salah. Coba lagi dalam %d detik' % w, 429)
    u = q('SELECT ' + COLS + ' FROM hka_users WHERE id=?', (t['u'],)).fetchone()
    r = _mfa_ok(u, d.get('code')) if u and u['totp_on'] else None
    if not r:
        _fail(ks[0])
        _fail(ks[1], 15)
        if u:
            _log(u['id'], t['d'], '2fa', 0, 0, 'kode 2FA salah')
        return err('Kode salah', 401)
    _okk(ks[0])
    out = _finish(u, t['d'], t['h'], t.get('a'))
    if r[0] == 'rc':
        out['alert'] = 'Kode pemulihan dipakai, sisa %d. Buat ulang di menu Keamanan.' % r[1]
    return jsonify(out)


# ---- pengaturan keamanan ----
def _need(pending=True):
    u = _user(pending)
    return u, (request.get_json(silent=True) or {})


@bp.get('/api/security')
def sec_status():
    u = _user(True)
    if not u:
        return err('Belum masuk', 401)
    cur, uid = g.tk.get('d') or '', u['id']
    rc = json.loads((q('SELECT rc FROM hka_users WHERE id=?', (uid,)).fetchone()['rc']) or '[]')
    return jsonify(mfa=bool(u['totp_on']), req=MFA_REQ, codes=len(rc), pkOk=ec is not None,
                   pk=[{'id': r['cid'], 'name': r['name'], 'created': r['created'], 'last': r['last']} for r in q('SELECT cid,name,created,last FROM hka_pk WHERE uid=? ORDER BY created', (uid,)).fetchall()],
                   dev=[{'id': r['dh'], 'name': r['name'], 'ip': r['ip'], 'last': r['last'], 'cur': r['dh'] == cur, 'rev': bool(r['rev'])} for r in q('SELECT dh,name,ip,last,rev FROM hka_dev WHERE uid=? ORDER BY last DESC LIMIT 20', (uid,)).fetchall()],
                   log=[{'ts': r['ts'], 'ip': r['ip'], 'ua': r['ua'], 'how': r['how'], 'ok': r['ok'], 'risk': r['risk'], 'why': r['why']} for r in q('SELECT ts,ip,ua,how,ok,risk,why FROM hka_log WHERE uid=? ORDER BY ts DESC LIMIT 15', (uid,)).fetchall()])


@bp.post('/api/security/totp/start')
def totp_start():
    u, d = _need()
    if not u:
        return err('Belum masuk', 401)
    if not _stepup(u, d.get('code')):
        return err('Kode 2FA salah', 403)
    sec = secrets.token_bytes(20)
    b32 = base64.b32encode(sec).decode().rstrip('=')
    lab = urllib.parse.quote('HKA:' + str(u['username'] or u['email'] or u['id']))
    return jsonify(pend=_tsign({'k': 'pend', 'u': u['id'], 's': _xor(sec, _ks(u['id'])).hex(), 'e': int(time.time()) + 600}), secret=b32,
                   uri='otpauth://totp/%s?secret=%s&issuer=HKA&digits=6&period=30' % (lab, b32))


@bp.post('/api/security/totp/confirm')
def totp_confirm():
    u, d = _need()
    if not u:
        return err('Belum masuk', 401)
    t = _tload(d.get('pend'), 'pend')
    if not t or t['u'] != u['id']:
        return err('Sesi pengaturan habis. Mulai lagi.')
    k = 'm:%d' % u['id']
    if _lock(k):
        return err('Terlalu banyak salah. Coba lagi nanti', 429)
    sec, code, now = _xor(bytes.fromhex(t['s']), _ks(u['id'])), re.sub(r'\s', '', str(d.get('code', ''))), int(time.time() // 30)
    c = next((c for c in (now - 1, now, now + 1) if re.fullmatch(r'\d{6}', code) and hmac.compare_digest(_hotp(sec, c), code)), None)
    if c is None:
        _fail(k)
        return err('Kode salah')
    _okk(k)
    q('UPDATE hka_users SET totp_sec=?,totp_on=1,totp_last=?,tmin=? WHERE id=?', (t['s'], c, int(time.time() * 1000), u['id']))
    db().commit()
    dh = (g.tk or {}).get('d') or _dh(u['id'], _dev(d))
    out = _finish(q('SELECT ' + COLS + ' FROM hka_users WHERE id=?', (u['id'],)).fetchone(), dh, 'setup')
    out.pop('alert', None)
    q('UPDATE hka_dev SET rev=1 WHERE uid=? AND dh<>?', (u['id'], dh))
    db().commit()
    out['codes'] = _rc_new(u['id'])
    return jsonify(out)


@bp.post('/api/security/recovery')
def rc_regen():
    u, d = _need()
    if not u or not u['totp_on']:
        return err('Aktifkan 2FA dulu', 400)
    if not _stepup(u, d.get('code')):
        return err('Kode 2FA salah', 403)
    return jsonify(codes=_rc_new(u['id']))


@bp.post('/api/security/device/revoke')
def dev_revoke():
    u, d = _need()
    if not u or not u['totp_on']:
        return err('Aktifkan 2FA dulu', 400)
    if not _stepup(u, d.get('code')):
        return err('Kode 2FA salah', 403)
    cur, i = (g.tk or {}).get('d') or '', str(d.get('id', ''))
    if i == 'all':
        q('UPDATE hka_dev SET rev=1 WHERE uid=? AND dh<>?', (u['id'], cur))
    else:
        q('UPDATE hka_dev SET rev=1 WHERE uid=? AND dh=? AND dh<>?', (u['id'], i, cur))
    db().commit()
    return jsonify(ok=True)


# ---- passkey (WebAuthn, ES256, attestation none) ----
def _cbor(b, i=0):
    t, n = b[i] >> 5, b[i] & 31
    i += 1
    if n >= 24:
        if n > 27:
            raise ValueError('cbor')
        z = 1 << (n - 24)
        n, i = int.from_bytes(b[i:i + z], 'big'), i + z
    if t == 0:
        return n, i
    if t == 1:
        return -1 - n, i
    if t in (2, 3):
        v = b[i:i + n]
        return (v if t == 2 else v.decode()), i + n
    if t == 4:
        a = []
        for _ in range(n):
            v, i = _cbor(b, i)
            a.append(v)
        return a, i
    if t == 5:
        m = {}
        for _ in range(n):
            k, i = _cbor(b, i)
            m[k], i = _cbor(b, i)
        return m, i
    raise ValueError('cbor')


def _rp():
    o = (request.headers.get('Origin') or request.host_url).rstrip('/').lower()
    p = urllib.parse.urlparse(o)
    if p.scheme not in ('http', 'https') or not p.hostname or not ('*' in ORIGINS or o in ORIGINS or p.netloc == request.host.lower()):
        return None, None
    return o, (os.environ.get('HKA_RPID', '').strip() or p.hostname)


def _chal(kind, uid=0):
    return _tsign({'k': kind, 'u': uid, 'r': secrets.token_hex(8), 'e': int(time.time()) + 180})


def _pkey(x):
    return ec.EllipticCurvePublicNumbers(int.from_bytes(x[:32], 'big'), int.from_bytes(x[32:], 'big'), ec.SECP256R1()).public_key()


@bp.post('/api/security/passkey/add')
def pk_opts():
    u, d = _need()
    if not u:
        return err('Belum masuk', 401)
    if ec is None:
        return err('Passkey butuh paket cryptography di server (pip install cryptography)', 503)
    if not u['totp_on']:
        return err('Aktifkan 2FA dulu')
    if not _stepup(u, d.get('code')):
        return err('Kode 2FA salah', 403)
    o, rp = _rp()
    if not o:
        return err('Origin tidak diizinkan')
    rows = q('SELECT cid FROM hka_pk WHERE uid=?', (u['id'],)).fetchall()
    if len(rows) >= 5:
        return err('Maksimal 5 passkey')
    return jsonify(ch=_chal('pkr', u['id']), rp={'id': rp, 'name': 'HKA'}, ex=[r['cid'] for r in rows],
                   user={'id': _b64(b'%d' % u['id']), 'name': str(u['username'] or u['email'] or u['id']), 'displayName': str(u['name'] or 'HKA')})


@bp.post('/api/security/passkey/save')
def pk_save():
    u, d = _need()
    if not u or not u['totp_on'] or ec is None:
        return err('Tidak diizinkan', 403)
    try:
        c = d['cred']
        r = c['response']
        cd = json.loads(_unb64(r['clientDataJSON']))
        o, rp = _rp()
        t = _tload(_unb64(cd['challenge']).decode(), 'pkr')
        if not (o and t and t['u'] == u['id'] and cd['type'] == 'webauthn.create' and cd['origin'].rstrip('/').lower() == o):
            return err('Passkey tidak valid')
        ad = _cbor(_unb64(r['attestationObject']))[0]['authData']
        if ad[:32] != hashlib.sha256(rp.encode()).digest() or (ad[32] & 0x45) != 0x45:
            return err('Passkey harus diverifikasi (biometrik/PIN)')
        n = int.from_bytes(ad[53:55], 'big')
        cid, key = _b64(ad[55:55 + n]), _cbor(ad, 55 + n)[0]
        if cid != c['id'] or key.get(1) != 2 or key.get(3) != -7 or key.get(-1) != 1:
            return err('Hanya passkey ES256 yang didukung')
        _pkey(key[-2] + key[-3])
        q('INSERT INTO hka_pk(cid,uid,pub,ctr,rp,name,created,last) VALUES(?,?,?,?,?,?,?,?)',
          (cid, u['id'], (key[-2] + key[-3]).hex(), int.from_bytes(ad[33:37], 'big'), rp, str(d.get('name') or 'Passkey')[:40], int(time.time()), 0))
        db().commit()
    except Exception:
        db().rollback()
        return err('Passkey tidak valid atau sudah terdaftar')
    return jsonify(ok=True)


@bp.post('/api/security/passkey/delete')
def pk_del():
    u, d = _need()
    if not u or not u['totp_on']:
        return err('Aktifkan 2FA dulu')
    if not _stepup(u, d.get('code')):
        return err('Kode 2FA salah', 403)
    q('DELETE FROM hka_pk WHERE uid=? AND cid=?', (u['id'], str(d.get('id', ''))))
    db().commit()
    return jsonify(ok=True)


@bp.post('/api/passkey/options')
def pkl_opts():
    if ec is None:
        return err('Passkey belum aktif di server', 503)
    if _limited():
        return err('Terlalu banyak percobaan, coba lagi nanti', 429)
    o, rp = _rp()
    return jsonify(ch=_chal('pkl'), rp=rp) if o else err('Origin tidak diizinkan')


@bp.post('/api/passkey/login')
def pkl():
    if ec is None:
        return err('Passkey belum aktif di server', 503)
    ki = 'i:' + _ip()
    w = _lock(ki)
    if w or _limited():
        return err('Terlalu banyak percobaan. Coba lagi dalam %d detik' % (w or 60), 429)
    d = request.get_json(silent=True) or {}
    try:
        c = d['cred']
        r = c['response']
        cdj = _unb64(r['clientDataJSON'])
        cd = json.loads(cdj)
        o, _x = _rp()
        t = _tload(_unb64(cd['challenge']).decode(), 'pkl')
        row = q('SELECT * FROM hka_pk WHERE cid=?', (c['id'],)).fetchone()
        host = urllib.parse.urlparse(o or '').hostname or ''
        assert row and t and o and cd['type'] == 'webauthn.get' and cd['origin'].rstrip('/').lower() == o
        assert host == row['rp'] or host.endswith('.' + row['rp'])
        ad = _unb64(r['authenticatorData'])
        assert ad[:32] == hashlib.sha256(row['rp'].encode()).digest() and (ad[32] & 5) == 5
        ctr = int.from_bytes(ad[33:37], 'big')
        assert not ((ctr or row['ctr']) and ctr <= row['ctr'])
        _pkey(bytes.fromhex(row['pub'])).verify(_unb64(r['signature']), ad + hashlib.sha256(cdj).digest(), ec.ECDSA(hashes.SHA256()))
    except Exception:
        _fail(ki, 15)
        return err('Passkey tidak valid', 401)
    q('UPDATE hka_pk SET ctr=?,last=? WHERE cid=?', (ctr, int(time.time()), row['cid']))
    db().commit()
    u = q('SELECT ' + COLS + ' FROM hka_users WHERE id=?', (row['uid'],)).fetchone()
    if not u:
        return err('Passkey tidak valid', 401)
    return jsonify(_finish(u, _dh(u['id'], _dev(d)), 'passkey'))
# ===== /KEAMANAN =====
# ===== LSP Python: Pyright (diagnostik), Jedi (saran/hover/parameter), Black (format). Semua opsional. =====
_py_sem = threading.Semaphore(2)
_py_hits = {}


def _py_diag(text):
    try:
        compile(text, '<editor>', 'exec')
    except SyntaxError as e:
        l, c = max((e.lineno or 1) - 1, 0), max((e.offset or 1) - 1, 0)
        return [{'l': l, 'c': c, 'el': l, 'ec': c + 1, 'sev': 'er', 'msg': e.msg, 'src': 'python'}]
    pr = shutil.which('pyright')
    if not pr:
        return []
    with _py_sem, tempfile.TemporaryDirectory() as td:
        fp = os.path.join(td, 'main.py')
        with open(fp, 'w', encoding='utf-8') as f:
            f.write(text)
        try:
            js = json.loads(subprocess.run([pr, '--outputjson', fp], capture_output=True, text=True, timeout=30, cwd=td).stdout or '{}')
        except Exception:
            return []
    sv = {'error': 'er', 'warning': 'wa', 'information': 'in'}
    out = []
    for x in js.get('generalDiagnostics', []):
        a, b = x['range']['start'], x['range']['end']
        out.append({'l': a['line'], 'c': a['character'], 'el': b['line'], 'ec': b['character'],
                    'sev': sv.get(x.get('severity'), 'in'), 'msg': x.get('message', ''), 'src': 'pyright', 'code': x.get('rule', '')})
    return out


@bp.route('/api/lsp/py', methods=['POST'])
def lsp_py():
    k, now = request.remote_addr, time.time()
    _py_hits[k] = [t for t in _py_hits.get(k, []) if now - t < 60]
    if len(_py_hits[k]) >= 120:
        return err('Terlalu banyak permintaan', 429)
    _py_hits[k].append(now)
    d = request.get_json(silent=True) or {}
    op, text = d.get('op'), d.get('text')
    if not isinstance(text, str) or len(text) > 200_000:
        return err('Teks tidak valid')
    ln, col = int(d.get('line') or 0) + 1, int(d.get('col') or 0)
    try:
        if op == 'diag':
            return jsonify(d=_py_diag(text))
        if op == 'fmt':
            import black
            return jsonify(text=black.format_str(text, mode=black.Mode(line_length=int(d.get('width') or 88))))
        import jedi
        s = jedi.Script(text)
        if op == 'comp':
            return jsonify(items=[{'l': c.name, 'k': c.type} for c in s.complete(ln, col)[:80]])
        if op == 'hover':
            ns = s.infer(ln, col) or s.help(ln, col)
            if not ns:
                return jsonify(None)
            n, sg = ns[0], ns[0].get_signatures()
            return jsonify(sig=sg[0].to_string() if sg else n.description, doc=n.docstring(raw=True)[:1500])
        if op == 'sig':
            ss = s.get_signatures(ln, col)
            if not ss:
                return jsonify(None)
            g_ = ss[0]
            return jsonify(pre=g_.name + '(', ps=[p.to_string() for p in g_.params], suf=')', act=g_.index or 0, doc=g_.docstring(raw=True)[:600])
    except ImportError as e:
        return err('Modul %s belum terpasang di server' % e.name, 501)
    except Exception as e:
        return err(str(e)[:300], 422)
    return err('op tidak dikenal')



# ---- email: kode OTP, reset, pemulihan, notifikasi login (SendPulse) ----
MAIL_HOUR = int(os.environ.get('HKA_MAIL_HOURLY', 45))
MAIL_DAY = int(os.environ.get('HKA_MAIL_DAILY', 380))
MAIL_MONTH = int(os.environ.get('HKA_MAIL_MONTHLY', 11500))
MAIL_ALERT = float(os.environ.get('HKA_MAIL_ALERT_FRAC', 0.6))
OTP_TTL, OTP_LEN, OTP_ALPH = 600, 12, 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
EMAIL_RE = re.compile(r'^[a-z0-9._%+\-]{1,64}@[a-z0-9.\-]{1,190}\.[a-z]{2,}$')


def _rl(k, lim, win):
    """Pembatas jendela tetap. 0 = boleh (dan dihitung), >0 = detik sisa tunggu."""
    now = int(time.time())
    r = q('SELECT n,ts FROM hka_rl WHERE k=?', (k,)).fetchone()
    if r and now - r['ts'] < win:
        if r['n'] >= lim:
            return max(1, int(win - (now - r['ts'])))
        q('UPDATE hka_rl SET n=n+1 WHERE k=?', (k,))
    else:
        q('INSERT INTO hka_rl(k,n,ts) VALUES(?,1,?) ON CONFLICT(k) DO UPDATE SET n=1,ts=excluded.ts', (k, now))
    if secrets.randbelow(100) == 0:
        q('DELETE FROM hka_rl WHERE ts<?', (now - 86400,))
    db().commit()
    return 0


def _bud(kind):
    """Jatah email SendPulse: per jam, per hari, per bulan. Notifikasi ('alert') hanya memakai sebagian jatah supaya kode OTP selalu kebagian."""
    t = time.gmtime()
    d = time.strftime('%Y-%m-%d', t)
    ks = ('h:' + time.strftime('%Y-%m-%d-%H', t), 'd:' + d, 'm:' + d[:7])
    f = MAIL_ALERT if kind == 'alert' else 1.0
    for k, c in zip(ks, (MAIL_HOUR, MAIL_DAY, MAIL_MONTH)):
        r = q('SELECT n FROM hka_mail WHERE k=?', (k,)).fetchone()
        if (r['n'] if r else 0) >= c * f:
            return False
    for k in ks:
        q('INSERT INTO hka_mail(k,n) VALUES(?,1) ON CONFLICT(k) DO UPDATE SET n=hka_mail.n+1', (k,))
    if secrets.randbelow(50) == 0:
        old = time.gmtime(time.time() - 172800)
        q('DELETE FROM hka_mail WHERE k>? AND k<?', ('h:', 'h:' + time.strftime('%Y-%m-%d-%H', old)))
        q('DELETE FROM hka_mail WHERE k>? AND k<?', ('d:', 'd:' + time.strftime('%Y-%m-%d', time.gmtime(time.time() - 40 * 86400))))
    db().commit()
    return True


def _mlang(d=None):
    l = str((d or {}).get('lang') or request.headers.get('Accept-Language', ''))[:2].lower()
    return 'id' if l == 'id' else 'en'


def _oh(k, code):
    return hmac.new(SECRET, b'otp' + k.encode() + b'|' + code.encode(), hashlib.sha256).hexdigest()


def _otp_make(k, uid=0):
    code = ''.join(secrets.choice(OTP_ALPH) for _ in range(OTP_LEN))
    q('INSERT INTO hka_otp(k,h,exp,tries,uid) VALUES(?,?,?,0,?) ON CONFLICT(k) DO UPDATE SET h=excluded.h,exp=excluded.exp,tries=0,uid=excluded.uid',
      (k, _oh(k, code), int(time.time()) + OTP_TTL, uid))
    db().commit()
    return code


def _otp_check(k, code):
    code = re.sub(r'[^A-Z0-9]', '', str(code or '').upper())
    r = q('SELECT h,exp,tries,uid FROM hka_otp WHERE k=?', (k,)).fetchone()
    if not r or r['exp'] < time.time() or r['tries'] >= 5:
        return None
    if not hmac.compare_digest(r['h'], _oh(k, code)):
        q('UPDATE hka_otp SET tries=tries+1 WHERE k=?', (k,))
        db().commit()
        return None
    q('DELETE FROM hka_otp WHERE k=?', (k,))
    db().commit()
    return r


def _otp_go(email, pur, uid=0, lang='en'):
    if not (hka_mail and hka_mail.ready()):
        return err('Pengiriman email belum diatur di server', 503)
    w = _rl('oc:%s:%s' % (pur, email), 1, 45)
    if w:
        return jsonify(error='Tunggu sebentar sebelum meminta kode lagi', wait=w), 429
    if _rl('oe:' + email, 6, 3600) or _rl('oi:' + _ip(), 12, 3600):
        return err('Terlalu banyak permintaan kode. Coba lagi nanti', 429)
    if not _bud('otp'):
        return err('Layanan email sedang penuh. Coba lagi nanti', 503)
    code = _otp_make(pur + ':' + email, uid)
    try:
        s, h, t = hka_mail.code_mail(pur, code, lang)
        hka_mail.send(email, s, h, t)
    except Exception as e:
        print('email gagal dikirim:', repr(e)[:200], flush=True)
        q('DELETE FROM hka_otp WHERE k=?', (pur + ':' + email,))
        db().commit()
        return err('Gagal mengirim email. Coba lagi nanti', 502)
    return jsonify(ok=True, wait=45, len=OTP_LEN)


def _pw_bad(pw):
    if len(pw) < 8:
        return 'Kata sandi minimal 8 karakter'
    if not (re.search(r'\d', pw) and re.search(r'[A-Z]', pw) and re.search(r'[a-z]', pw) and re.search(r'[^A-Za-z0-9]', pw)):
        return 'Kata sandi harus memuat angka, huruf besar, huruf kecil, dan karakter spesial'
    return ''


def _bg_mail(to, s, h, t):
    try:
        hka_mail.send(to, s, h, t)
    except Exception as e:
        print('notifikasi email gagal:', repr(e)[:200], flush=True)


def _alert(u, newdev, how):
    """Notifikasi login baru / perangkat baru. Gagal apa pun tidak boleh menggagalkan login."""
    try:
        if not (hka_mail and hka_mail.ready()) or not EMAIL_RE.match((u['email'] or '').lower()):
            return
        if _rl('al:%d:%s' % (u['id'], 'd' if newdev else 'l'), 1, 600 if newdev else 3600):
            return
        if not _bud('alert'):
            return
        info = {'when': time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), 'dev': _uaname(), 'ip': _ip(), 'how': how}
        s, h, t = hka_mail.alert_mail('device' if newdev else 'login', info, _mlang())
        threading.Thread(target=_bg_mail, args=(u['email'], s, h, t), daemon=True).start()
    except Exception as e:
        print('alert email dilewati:', repr(e)[:200], flush=True)


@bp.post('/api/otp/send')
def otp_send():
    d = request.get_json(silent=True) or {}
    pur = str(d.get('purpose') or 'auth')
    email = str(d.get('email', '')).strip().lower()[:120]
    if pur not in ('auth', 'reset', 'recover'):
        return err('Jenis kode tidak valid')
    if not EMAIL_RE.match(email):
        return err('Email tidak valid')
    un = str(d.get('username') or '').strip().lower()
    if pur == 'auth' and un:
        if not re.fullmatch(r'[a-z0-9_.]{3,20}', un):
            return err('Username 3-20 karakter: huruf kecil, angka, titik, garis bawah')
        if q('SELECT 1 FROM hka_users WHERE username=? AND lower(email)<>?', (un, email)).fetchone():
            return err('Username sudah dipakai', 409)
    if pur != 'auth' and not q('SELECT 1 FROM hka_users WHERE lower(email)=? LIMIT 1', (email,)).fetchone():
        return jsonify(ok=True, wait=45, len=OTP_LEN)  # jawaban sama, supaya email terdaftar tidak bisa ditebak
    return _otp_go(email, pur, 0, _mlang(d))


@bp.post('/api/otp/verify')
def otp_verify():
    d = request.get_json(silent=True) or {}
    pur = str(d.get('purpose') or 'auth')
    email = str(d.get('email', '')).strip().lower()[:120]
    if pur not in ('auth', 'reset', 'recover') or not EMAIL_RE.match(email):
        return err('Kode salah atau sudah kedaluwarsa', 401)
    ka, ki = 'ov:' + email, 'ov:' + _ip()
    if max(_lock(ka), _lock(ki)):
        return err('Terlalu banyak percobaan gagal. Coba lagi nanti', 429)
    if not _otp_check(pur + ':' + email, d.get('code')):
        _fail(ka)
        _fail(ki, 15)
        return err('Kode salah atau sudah kedaluwarsa', 401)
    _okk(ka)
    u = q('SELECT ' + COLS + ' FROM hka_users WHERE lower(email)=? ORDER BY id LIMIT 1', (email,)).fetchone()
    if pur == 'auth':
        new = not u
        if new:
            gid = 'email:' + email
            q('INSERT INTO hka_users(gid,email,name,photo,created,email_ok) VALUES(?,?,?,?,?,1)',
              (gid, email, (email.split('@')[0] or 'Pengguna')[:60], '', int(time.time())))
            u = q('SELECT ' + COLS + ' FROM hka_users WHERE gid=?', (gid,)).fetchone()
            q('UPDATE hka_users SET username=? WHERE id=?', (_default_username(email), u['id']))
        elif not u['email_ok']:
            # email belum pernah terbukti milik pemilik akun ini: sekarang terbukti, sesi lain dicabut
            q('UPDATE hka_dev SET rev=1 WHERE uid=?', (u['id'],))
            q('UPDATE hka_users SET email_ok=1 WHERE id=?', (u['id'],))
        db().commit()
        u = q('SELECT ' + COLS + ' FROM hka_users WHERE id=?', (u['id'],)).fetchone()
        return _issue(u, 'email', d.get('dev'), isNew=new)
    if not u:
        return err('Kode salah atau sudah kedaluwarsa', 401)
    q('UPDATE hka_users SET email_ok=1 WHERE id=?', (u['id'],))
    db().commit()
    return jsonify(reset=_tsign({'k': 'pwr', 'u': u['id'], 'p': pur, 'e': int(time.time()) + 600}), mfa=bool(u['totp_on']))


@bp.post('/api/password/reset')
def pw_reset():
    d = request.get_json(silent=True) or {}
    t = _tload(d.get('reset'), 'pwr')
    if not t:
        return err('Sesi reset habis. Minta kode baru.', 401)
    pw = str(d.get('password', ''))
    bad = _pw_bad(pw)
    if bad:
        return err(bad)
    u = q('SELECT ' + COLS + ' FROM hka_users WHERE id=?', (t['u'],)).fetchone()
    if not u:
        return err('Sesi reset habis. Minta kode baru.', 401)
    ks = ('pr:%d' % u['id'], 'i:' + _ip())
    if max(_lock(k) for k in ks):
        return err('Terlalu banyak percobaan gagal. Coba lagi nanti', 429)
    if u['totp_on'] and not _stepup(u, d.get('mfa')):
        _fail(ks[0])
        _fail(ks[1], 15)
        return err('Kode 2FA salah', 403)
    salt = secrets.token_hex(16)
    q('UPDATE hka_users SET pw_salt=?,pw_hash=? WHERE id=?', (salt, _hash(pw, salt), u['id']))
    if t.get('p') == 'recover':
        q('UPDATE hka_dev SET rev=1 WHERE uid=?', (u['id'],))
    _log(u['id'], '', t.get('p', 'reset'), 1, 0, 'kata sandi diganti')
    db().commit()
    return jsonify(ok=True)


@bp.post('/api/email/start')
def email_start():
    u = _user(True)
    if not u:
        return err('Belum masuk', 401)
    d = request.get_json(silent=True) or {}
    new = str(d.get('email') or u['email'] or '').strip().lower()[:120]
    if not EMAIL_RE.match(new):
        return err('Email tidak valid')
    pur = 'verify' if new == (u['email'] or '').lower() else 'email_change'
    if pur == 'email_change':
        if q('SELECT 1 FROM hka_users WHERE lower(email)=? AND id<>?', (new, u['id'])).fetchone():
            return err('Email sudah dipakai akun lain', 409)
        if u['totp_on'] and not _stepup(u, d.get('mfa')):
            return err('Masukkan kode 2FA untuk mengganti email', 403)
    return _otp_go(new, pur, u['id'], _mlang(d))


@bp.post('/api/email/confirm')
def email_confirm():
    u = _user(True)
    if not u:
        return err('Belum masuk', 401)
    d = request.get_json(silent=True) or {}
    new = str(d.get('email') or u['email'] or '').strip().lower()[:120]
    pur = 'verify' if new == (u['email'] or '').lower() else 'email_change'
    ka = 'ev:%d' % u['id']
    if _lock(ka):
        return err('Terlalu banyak percobaan gagal. Coba lagi nanti', 429)
    r = _otp_check(pur + ':' + new, d.get('code'))
    if not r or r['uid'] != u['id']:
        _fail(ka)
        return err('Kode salah atau sudah kedaluwarsa', 401)
    _okk(ka)
    if pur == 'email_change':
        if q('SELECT 1 FROM hka_users WHERE lower(email)=? AND id<>?', (new, u['id'])).fetchone():
            return err('Email sudah dipakai akun lain', 409)
        q('UPDATE hka_users SET email=?,email_ok=1 WHERE id=?', (new, u['id']))
    else:
        q('UPDATE hka_users SET email_ok=1 WHERE id=?', (u['id'],))
    db().commit()
    return jsonify(user=_pub(q('SELECT ' + COLS + ' FROM hka_users WHERE id=?', (u['id'],)).fetchone()))


def create_app():
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = 64 * 1024 * 1024
    app.register_blueprint(bp)
    app.add_url_rule('/', 'root', page)
    def _pg(**_k):
        return page()
    for _i, _r in enumerate(('/dash', '/home', '/editor', '/search', '/terminal', '/settings', '/chat', '/chat/<cid>',
                             '/auth', '/auth/login', '/auth/signup')):
        app.add_url_rule(_r, 'hkapg%d' % _i, _pg)
    @app.route('/hka-lang.js')
    def _hka_lang_js():
        r = send_file(os.path.join(HERE, 'hka-lang.js'), mimetype='application/javascript')
        r.headers['Cache-Control'] = 'no-cache'
        return r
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
