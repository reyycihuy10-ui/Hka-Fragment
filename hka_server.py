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
  HKA_QUOTA            (lama, tidak dipakai lagi; kuota sekarang per tier, lihat HKA_QUOTA_FREE/PRO)
  HKA_QUOTA_FREE       kuota tier Free dalam byte (default 100034150 = 95,4 MiB)
  HKA_QUOTA_PRO        kuota tier Pro dalam byte (default 1073741824 = 1 GiB)
  HKA_FREE_WEEKLY / HKA_PRO_WEEKLY   batas pesan AI per minggu, semua AI digabung (default 200 / 1000)
  HKA_EXPORT_FREE      batas ekspor proyek per bulan tier Free (default 3); HKA_AI_SLOTS slot relay AI (default 24)
  HKA_BANNER_MAX_MB    ukuran maks banner akun setelah dikompres (default 6)
  HKA_PRO_PRICE / HKA_PRO_DAYS   harga Pro (default 25000) dan masa aktif per pembelian (default 30 hari)
  MIDTRANS_SERVER_KEY  Server Key Midtrans (wajib agar pembayaran jalan); MIDTRANS_PRODUCTION=1 untuk live
  MIDTRANS_PAYMENTS    opsional, daftar metode Snap dipisah koma (kosong = semua yang aktif di dashboard)
  HKA_PUBLIC_URL       URL app untuk halaman selesai bayar (opsional)
  HKA_ADMINS           email/username dipisah koma yang selalu Pro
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
from flask import Blueprint, Flask, Response, abort, g, jsonify, make_response, redirect, request, send_file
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
QUOTA = int(os.environ.get('HKA_QUOTA', 100_000_000))   # lama; kuota nyata per tier di bawah
QUOTA_FREE = int(os.environ.get('HKA_QUOTA_FREE', 100_034_150))   # 95,4 MiB
QUOTA_PRO = int(os.environ.get('HKA_QUOTA_PRO', 1_073_741_824))   # 1 GiB
FREE_WEEKLY = int(os.environ.get('HKA_FREE_WEEKLY', 200))
PRO_WEEKLY = int(os.environ.get('HKA_PRO_WEEKLY', 1000))
EXPORT_FREE = int(os.environ.get('HKA_EXPORT_FREE', 3))          # ekspor per bulan tier Free
BANNER_MAX = int(os.environ.get('HKA_BANNER_MAX_MB', 6)) * 1_000_000
FREE_MAXTOK = int(os.environ.get('HKA_FREE_MAXTOK', 8192))
PRO_PRICE = int(os.environ.get('HKA_PRO_PRICE', 25000))
PRO_DAYS = int(os.environ.get('HKA_PRO_DAYS', 30))
MT_KEY = os.environ.get('MIDTRANS_SERVER_KEY', '').strip()
MT_PROD = os.environ.get('MIDTRANS_PRODUCTION', '') == '1'
MT_PAYS = [x.strip() for x in os.environ.get('MIDTRANS_PAYMENTS', '').split(',') if x.strip()]
PUBLIC_URL = os.environ.get('HKA_PUBLIC_URL', '').strip().rstrip('/')
ADMINS = {x.strip().lower() for x in os.environ.get('HKA_ADMINS', '').split(',') if x.strip()} | {'hka_admin', 'reyycihuy10@gmail.com'}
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
    cur.execute('CREATE TABLE IF NOT EXISTS hka_orders(oid TEXT PRIMARY KEY, uid INTEGER, amount INTEGER, status TEXT, created BIGINT, paid BIGINT, method TEXT)')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_usage(uid INTEGER, wk INTEGER, n INTEGER, PRIMARY KEY(uid,wk))')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_usage_ids(k TEXT PRIMARY KEY, ts BIGINT)')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_reports(rid TEXT PRIMARY KEY, uid INTEGER, prio INTEGER, msg TEXT, ts BIGINT, status TEXT)')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_versions(uid INTEGER, path TEXT, ts BIGINT, content TEXT, PRIMARY KEY(uid,path,ts))')
    c.commit()
    for col in ('email_ok INTEGER DEFAULT 0', 'username TEXT', 'pw_salt TEXT', 'pw_hash TEXT', 'photo TEXT', 'ai_set TEXT', 'ai_ts BIGINT', 'photo_c INTEGER', 'sol_used INTEGER DEFAULT 0', 'totp_sec TEXT', 'totp_on INTEGER DEFAULT 0', 'totp_last BIGINT DEFAULT 0', 'rc TEXT', 'tmin BIGINT DEFAULT 0', 'pro_until BIGINT DEFAULT 0', "banner TEXT DEFAULT ''"):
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
    d = {'id': u['id'], 'email': u['email'], 'name': u['name'], 'username': u['username'], 'photo': u['photo'] or '', 'hasPw': bool(u['pw_hash']), 'emailOk': bool(u['email_ok']), 'mfa': bool(u['totp_on']), 'mfaReq': MFA_REQ, 'mfaFeat': sorted(MFA_FEAT)}
    try:
        d.update(_tpub(u['id']))
    except Exception:
        d.update(tier='free', proUntil=0)
    return d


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
        r.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-Hka-Mid'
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
    _b = _feat_block(usr, 'ai')
    if _b:
        return _b
    d = request.get_json(silent=True) or {}
    u = d.get('url') or ''
    pu = urllib.parse.urlparse(u)
    m = d.get('method') if d.get('method') in ('GET', 'POST') else 'POST'
    if pu.scheme != 'https' or not pu.hostname or not _pubhost(pu.hostname):
        return err('URL provider tidak valid.')
    _g = _ai_gate(usr, pu.hostname, m)
    if _g:
        return _g
    hd = {k: str(v) for k, v in (d.get('headers') or {}).items() if k.lower() in _AIH}
    body = d.get('body')
    data = body.encode() if m == 'POST' and isinstance(body, str) and len(body) < 8_000_000 else None
    data = _tier_body(usr['id'], data)
    try:
        u, hd, used = _fill_keys(usr['id'], u, hd)
    except hka_crypto.CryptoError as ex:
        return err(str(ex), 400)
    if not _PQ.acquire(0 if _is_pro(usr['id']) else 1):
        return err('Server AI sedang penuh. Coba lagi sebentar.', 503)
    _rel = _once(_PQ.release)
    try:
        r = _opener.open(urllib.request.Request(u, data=data, headers=hd, method=m), timeout=300)
    except urllib.error.HTTPError as e:
        r = e
    except Exception:
        _rel()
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
    resp = Response(gen(), status=code, content_type=ctype, headers={'X-Accel-Buffering': 'no', 'Cache-Control': 'no-cache'})
    resp.call_on_close(_rel)
    return resp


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
    if not _PQ.acquire(j.get('prio', 1)):
        with j['cv']:
            j['status'], j['ctype'] = 503, 'application/json'
            j['buf'] += json.dumps({'error': {'message': 'Server AI sedang penuh. Coba lagi sebentar.'}}).encode()
            j['done'] = True
            j['cv'].notify_all()
        return
    try:
        _job_start0(j, u, m, hd, data, used)
    finally:
        _PQ.release()


def _job_start0(j, u, m, hd, data, used=()):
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
    _b = _feat_block(usr, 'ai')
    if _b:
        return _b
    d = request.get_json(silent=True) or {}
    u = d.get('url') or ''
    pu = urllib.parse.urlparse(u)
    m = d.get('method') if d.get('method') in ('GET', 'POST') else 'POST'
    if pu.scheme != 'https' or not pu.hostname or not _pubhost(pu.hostname):
        return err('URL provider tidak valid.')
    _g = _ai_gate(usr, pu.hostname, m)
    if _g:
        return _g
    hd = {k: str(v) for k, v in (d.get('headers') or {}).items() if k.lower() in _AIH}
    body = d.get('body')
    data = body.encode() if m == 'POST' and isinstance(body, str) and len(body) < 8_000_000 else None
    data = _tier_body(usr['id'], data)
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
             'ctype': '', 'done': False, 'stop': threading.Event(), 'err': '', 'prio': 0 if _is_pro(usr['id']) else 1}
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
    if not _is_pro(u['id']):
        return jsonify(error='HKA Code (Kilo) khusus tier Pro (Rp%s/bulan).' % format(PRO_PRICE, ',').replace(',', '.'), need='pro'), 402
    if not (AG_KEYS and AG_MODEL):
        return err('HKA Code belum diaktifkan di server (isi HKA_AGENT_KEYS di .env).', 503)
    d = request.get_json(silent=True) or {}
    if not isinstance(d.get('messages'), list):
        return err('Body tidak valid.')
    _g = _ai_spend(u['id'])
    if _g:
        return _g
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


@bp.post('/api/password')
def pw_change():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    w = _rl('pwc:%d' % u['id'], 5, 900)
    if w:
        return err('Terlalu sering mencoba. Tunggu %d detik.' % w, 429)
    d = request.get_json(silent=True) or {}
    old, new = str(d.get('old') or ''), str(d.get('new') or '')
    row = q('SELECT pw_salt,pw_hash FROM hka_users WHERE id=?', (u['id'],)).fetchone()
    if not row or not row['pw_hash']:
        return err('Akun ini belum punya kata sandi. Atur lewat Profil.')
    if not hmac.compare_digest(_hash(old, row['pw_salt']), row['pw_hash']):
        return err('Kata sandi lama salah', 403)
    if not _stepup(u, d.get('code')):
        return err('Kode 2FA salah atau kosong', 403)
    bad = _pw_bad(new)
    if bad:
        return err(bad)
    if new == old:
        return err('Kata sandi baru harus berbeda dari yang lama')
    salt = secrets.token_hex(16)
    q('UPDATE hka_users SET pw_salt=?,pw_hash=? WHERE id=?', (salt, _hash(new, salt), u['id']))
    db().commit()
    return jsonify(ok=True)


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
    if _used(u['id']) + total > _quota(u['id']):
        return err('Penyimpanan penuh', 413)
    pro = _is_pro(u['id'])
    for p, t in put.items():
        if pro:
            _snap(u['id'], p, t, now)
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
            elif s3_on():
                _fd, tp = tempfile.mkstemp(prefix='hkaz')
                os.close(_fd)
                try:
                    if s3_dl(s3_k('blobs', r['fid']), tp):
                        z.write(tp, r['path'][len(HOME):])
                finally:
                    os.remove(tp)
    buf.seek(0)
    return send_file(buf, mimetype='application/zip', as_attachment=True, download_name='hka-fragment.zip')


# ---- proyek akun: berkas besar/biner (gambar, zip, video, dll) disimpan di disk, batas = QUOTA ----
def _bp(uid, fid):
    d = os.path.join(DATA, str(uid))
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, fid)


# ---- penyimpanan eksternal S3 (Yeap Cloud Object Storage). Env kosong = tetap pakai disk lokal ----
S3_ENDPOINT = os.environ.get('HKA_S3_ENDPOINT', '').strip().rstrip('/')
S3_BUCKET = os.environ.get('HKA_S3_BUCKET', '').strip()
S3_KEY = os.environ.get('HKA_S3_ACCESS_KEY', '').strip()
S3_SECRET = os.environ.get('HKA_S3_SECRET_KEY', '').strip()
S3_REGION = os.environ.get('HKA_S3_REGION', 'slc1').strip()
S3_STYLE = os.environ.get('HKA_S3_STYLE', 'path').strip()
S3_PREFIX = os.environ.get('HKA_S3_PREFIX', 'hka/').strip().lstrip('/')
if S3_PREFIX and not S3_PREFIX.endswith('/'):
    S3_PREFIX += '/'
_s3c = None


def s3_on():
    return bool(S3_ENDPOINT and S3_BUCKET and S3_KEY and S3_SECRET)


def _s3():
    global _s3c
    if _s3c is None:
        import boto3
        from botocore.config import Config
        _s3c = boto3.client('s3', endpoint_url=S3_ENDPOINT, region_name=S3_REGION, aws_access_key_id=S3_KEY,
                            aws_secret_access_key=S3_SECRET,
                            config=Config(signature_version='s3v4', s3={'addressing_style': S3_STYLE},
                                          retries={'max_attempts': 3}, connect_timeout=10, read_timeout=60))
    return _s3c


def s3_k(*p):
    return S3_PREFIX + '/'.join(str(x) for x in p)


def s3_up(k, path, mime=None):
    try:
        _s3().upload_file(path, S3_BUCKET, k, ExtraArgs={'ContentType': mime} if mime else None)
        return True
    except Exception as e:
        print('s3 unggah gagal:', k, e, flush=True)
        return False


def s3_put(k, data, mime=None):
    try:
        _s3().put_object(Bucket=S3_BUCKET, Key=k, Body=data, ContentType=mime or 'application/octet-stream')
        return True
    except Exception as e:
        print('s3 simpan gagal:', k, e, flush=True)
        return False


def s3_size(k):
    try:
        return int(_s3().head_object(Bucket=S3_BUCKET, Key=k)['ContentLength'])
    except Exception:
        return -1


def s3_rm(k):
    if s3_on():
        try:
            _s3().delete_object(Bucket=S3_BUCKET, Key=k)
        except Exception as e:
            print('s3 hapus gagal:', k, e, flush=True)


def s3_dl(k, path):
    try:
        _s3().download_file(S3_BUCKET, k, path)
        return True
    except Exception:
        return False


def s3_ls(prefix):
    out = []
    try:
        for pg in _s3().get_paginator('list_objects_v2').paginate(Bucket=S3_BUCKET, Prefix=prefix):
            for o in pg.get('Contents', []):
                out.append((o['Key'][len(prefix):], int(o['Size'])))
    except Exception as e:
        print('s3 daftar gagal:', e, flush=True)
    return out


def s3_stream(k, mime, name='', dl=False):
    """Alirkan objek ke klien (mendukung Range). None kalau objek tidak ada."""
    kw = {'Bucket': S3_BUCKET, 'Key': k}
    rg = request.headers.get('Range', '')
    if re.fullmatch(r'bytes=\d*-\d*', rg):
        kw['Range'] = rg
    try:
        o = _s3().get_object(**kw)
    except Exception:
        return None
    body = o['Body']

    def gen():
        try:
            for c in body.iter_chunks(1 << 20):
                yield c
        finally:
            body.close()
    r = Response(gen(), status=206 if o.get('ContentRange') else 200, mimetype=mime)
    r.headers['Content-Length'] = str(o['ContentLength'])
    r.headers['Accept-Ranges'] = 'bytes'
    if o.get('ContentRange'):
        r.headers['Content-Range'] = o['ContentRange']
    if dl:
        r.headers['Content-Disposition'] = "attachment; filename*=UTF-8''" + urllib.parse.quote(name or 'file')
    return r


def s3_migrate():
    """Salin berkas lama dari disk ke S3 (HKA_S3_MIGRATE=1). Aman diulang. Berkas lokal baru dihapus bila HKA_S3_MIGRATE_DELETE=1."""
    if not s3_on():
        return
    rm = os.environ.get('HKA_S3_MIGRATE_DELETE') == '1'
    st = {'ok': 0, 'gagal': 0}

    def one(k, fp, mime=None):
        sz = os.path.getsize(fp)
        good = s3_size(k) == sz or (s3_up(k, fp, mime) and s3_size(k) == sz)
        st['ok' if good else 'gagal'] += 1
        if good and rm:
            os.remove(fp)
    for r in q('SELECT uid,fid,mime FROM hka_blobs').fetchall():
        fp = os.path.join(DATA, str(r['uid']), r['fid'])
        if os.path.isfile(fp):
            one(s3_k('blobs', r['fid']), fp, r['mime'])
    bd = os.path.join(DATA, 'banners')
    for f in (os.listdir(bd) if os.path.isdir(bd) else []):
        m = re.fullmatch(r'(\d+)\.bin', f)
        if m:
            one(s3_k('banners', int(m.group(1))), os.path.join(bd, f), _bn_meta(int(m.group(1))).get('m'))
    kd = os.path.join(DATA, 'backups')
    for uid in (os.listdir(kd) if os.path.isdir(kd) else []):
        for f in os.listdir(os.path.join(kd, uid)):
            if f.endswith('.zip') and uid.isdigit():
                one(s3_k('backups', int(uid), f), os.path.join(kd, uid, f), 'application/zip')
    print('migrasi S3 selesai:', st, 'hapus lokal' if rm else 'berkas lokal dibiarkan', flush=True)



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
    return jsonify(blobs=bl, dirs=dirs, used=_used(u['id']), quota=_quota(u['id']), tier='pro' if _is_pro(u['id']) else 'free')


# ===== TIER FREE/PRO, pembayaran Midtrans, fitur Pro (riwayat versi, backup) =====
_PAYLOCK = threading.Lock()
_FREE_AI = {'api.openai.com': 'ChatGPT', 'api.anthropic.com': 'Claude',
            'generativelanguage.googleapis.com': 'Gemini', 'api.deepseek.com': 'DeepSeek'}
VER_GAP, VER_MAX, VER_TOTAL = 120, 30, 100_000_000   # jeda snapshot (detik), versi per berkas, total byte riwayat per akun
BACKUP_KEEP, BACKUP_MAX = 5, 200_000_000             # jumlah backup disimpan, batas teks per backup (byte)


def _now():
    return int(time.time())


def _pro_until(uid):
    r = q('SELECT pro_until FROM hka_users WHERE id=?', (uid,)).fetchone()
    return int((r['pro_until'] if r else 0) or 0)


def _is_pro(uid):
    if ADMINS:
        r = q('SELECT email,username FROM hka_users WHERE id=?', (uid,)).fetchone()
        if r and ((r['email'] or '').lower() in ADMINS or (r['username'] or '').lower() in ADMINS):
            return True
    return _pro_until(uid) > _now()


def _quota(uid):
    return QUOTA_PRO if _is_pro(uid) else QUOTA_FREE


def _wk():
    return (int(time.time() + 25200) // 86400 + 3) // 7      # minggu mulai Senin 00:00 WIB


def _wk_reset(wk):
    return ((wk + 1) * 7 - 3) * 86400 - 25200


def _plans():
    return {'price': PRO_PRICE, 'days': PRO_DAYS,
            'free': {'ai': FREE_WEEKLY, 'quota': QUOTA_FREE, 'exp': EXPORT_FREE},
            'pro': {'ai': PRO_WEEKLY, 'quota': QUOTA_PRO}}


def _tpub(uid):
    pro = _is_pro(uid)
    m = _bn_meta(uid)
    return {'tier': 'pro' if pro else 'free', 'proUntil': _pro_until(uid), 'banner': m if (pro and m.get('m')) else {}}


def _tier_view(uid):
    wk = _wk()
    r = q('SELECT n FROM hka_usage WHERE uid=? AND wk=?', (uid, wk)).fetchone()
    d = _tpub(uid)
    pro = d['tier'] == 'pro'
    mo = q('SELECT n FROM hka_usage WHERE uid=? AND wk=?', (uid, _mo())).fetchone()
    u = q('SELECT email,username FROM hka_users WHERE id=?', (uid,)).fetchone()
    d.update(pro=pro, now=_now(), price=PRO_PRICE, days=PRO_DAYS, plans=_plans(), quota=_quota(uid), used=_used(uid), admin=bool(u and _is_admin(u)),
             ai={'used': int(r['n']) if r else 0, 'limit': PRO_WEEKLY if pro else FREE_WEEKLY, 'resetAt': _wk_reset(wk)},
             exp={'limit': -1 if pro else EXPORT_FREE, 'used': int(mo['n']) if mo else 0})
    return d


def _ai_spend(uid):
    """Hitung 1 pesan AI (sekali per X-Hka-Mid): Free 200/minggu, Pro 1000/minggu. None = lolos."""
    mid = (request.headers.get('X-Hka-Mid') or '')[:40]
    k = '%d:%s' % (uid, mid)
    if mid and q('SELECT 1 AS x FROM hka_usage_ids WHERE k=?', (k,)).fetchone():
        return None
    wk = _wk()
    pro = _is_pro(uid)
    lim = PRO_WEEKLY if pro else FREE_WEEKLY
    r = q('SELECT n FROM hka_usage WHERE uid=? AND wk=?', (uid, wk)).fetchone()
    if r and int(r['n']) >= lim:
        return jsonify(error='Jatah %d pesan AI minggu ini habis (reset Senin 00.00 WIB).%s' % (lim, '' if pro else ' Upgrade ke Pro untuk %d pesan/minggu.' % PRO_WEEKLY), need='quota'), 402
    q('INSERT INTO hka_usage(uid,wk,n) VALUES(?,?,1) ON CONFLICT(uid,wk) DO UPDATE SET n=hka_usage.n+1', (uid, wk))
    if mid:
        q('INSERT INTO hka_usage_ids(k,ts) VALUES(?,?) ON CONFLICT(k) DO NOTHING', (k, _now()))
    if secrets.randbelow(100) == 0:
        q('DELETE FROM hka_usage_ids WHERE ts<?', (_now() - 14 * 86400,))
    db().commit()
    return None


def _ai_gate(u, host, method):
    """Batas tier untuk relay AI. Free: ChatGPT, Claude, Gemini, DeepSeek, Qwen + kuota mingguan. Selain itu Pro. None = lolos."""
    if method != 'POST':
        return None
    if _is_pro(u['id']):
        return _ai_spend(u['id'])
    h = (host or '').lower()
    if h in _FREE_AI or ('dashscope' in h and h.endswith('aliyuncs.com')):
        return _ai_spend(u['id'])
    return jsonify(error='Provider ini khusus tier Pro (Rp%s/bulan).' % format(PRO_PRICE, ',').replace(',', '.'), need='pro'), 402


def _pro_or(u):
    if not u:
        return err('Belum masuk', 401)
    if not _is_pro(u['id']):
        return jsonify(error='Fitur ini khusus tier Pro.', need='pro'), 402
    return None


@bp.before_request
def _pro_paths():
    p = request.path
    if request.method == 'OPTIONS' or '/copilot/' not in p or p.endswith('/status'):
        return None
    u = _user()
    if u and not _is_pro(u['id']):
        return jsonify(error='GitHub Copilot khusus tier Pro.', need='pro'), 402
    return None


@bp.get('/api/plans')
def plans_get():
    return jsonify(_plans())


@bp.get('/api/tier')
def tier_get():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    return jsonify(_tier_view(u['id']))


# ---- pembayaran Midtrans Snap ----
def _mt_base(api=False):
    if api:
        return 'https://api.midtrans.com' if MT_PROD else 'https://api.sandbox.midtrans.com'
    return 'https://app.midtrans.com' if MT_PROD else 'https://app.sandbox.midtrans.com'


def _mt(method, url, payload=None):
    tok = base64.b64encode((MT_KEY + ':').encode()).decode()
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={'Authorization': 'Basic ' + tok, 'Accept': 'application/json', 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode() or '{}')
    except urllib.error.HTTPError as e:
        try:
            m = json.loads(e.read().decode()).get('error_messages') or []
        except Exception:
            m = []
        raise RuntimeError('Midtrans %s %s' % (e.code, '; '.join(map(str, m))[:150]))


@bp.post('/api/pay/create')
def pay_create():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    if not MT_KEY:
        return err('Pembayaran belum diaktifkan di server (isi MIDTRANS_SERVER_KEY).', 503)
    if _rl('pay:%d' % u['id'], 8, 3600):
        return err('Terlalu sering membuat tagihan. Coba lagi nanti.', 429)
    oid = 'HKA-%d-%d-%s' % (u['id'], _now(), secrets.token_hex(3))
    body = {'transaction_details': {'order_id': oid, 'gross_amount': PRO_PRICE},
            'item_details': [{'id': 'hka-pro', 'price': PRO_PRICE, 'quantity': 1, 'name': ('HKA Fragment Pro %d hari' % PRO_DAYS)[:50]}],
            'customer_details': {'first_name': (u['name'] or u['username'] or 'Pengguna')[:40]},
            'expiry': {'unit': 'hours', 'duration': 24}}
    if u['email']:
        body['customer_details']['email'] = u['email']
    if MT_PAYS:
        body['enabled_payments'] = MT_PAYS
    if PUBLIC_URL:
        body['callbacks'] = {'finish': PUBLIC_URL}
    try:
        r = _mt('POST', _mt_base() + '/snap/v1/transactions', body)
    except Exception as ex:
        return err('Gagal membuat tagihan: ' + str(ex)[:150], 502)
    url = r.get('redirect_url')
    if not url:
        return err('Midtrans tidak mengembalikan tautan bayar.', 502)
    q('INSERT INTO hka_orders(oid,uid,amount,status,created,paid,method) VALUES(?,?,?,?,?,0,?)', (oid, u['id'], PRO_PRICE, 'pending', _now(), ''))
    db().commit()
    return jsonify(url=url, order=oid, amount=PRO_PRICE)


def _pay_apply(oid):
    """Cek status ke Midtrans (sumber tepercaya) lalu aktifkan Pro bila lunas. Idempoten."""
    o = q('SELECT uid,amount,status FROM hka_orders WHERE oid=?', (oid,)).fetchone()
    if not o or o['status'] == 'paid':
        return
    try:
        st = _mt('GET', _mt_base(True) + '/v2/' + urllib.parse.quote(oid, safe='') + '/status')
    except Exception:
        return
    ts, fs = st.get('transaction_status'), st.get('fraud_status')
    paid = ts == 'settlement' or (ts == 'capture' and fs == 'accept')
    try:
        amt_ok = int(float(st.get('gross_amount') or 0)) == int(o['amount'])
    except Exception:
        amt_ok = False
    with _PAYLOCK:
        cur = q('SELECT status FROM hka_orders WHERE oid=?', (oid,)).fetchone()
        if not cur:
            return
        if paid and amt_ok and cur['status'] != 'paid':
            until = max(_now(), _pro_until(o['uid'])) + PRO_DAYS * 86400
            q('UPDATE hka_users SET pro_until=? WHERE id=?', (until, o['uid']))
            q('UPDATE hka_orders SET status=?, paid=?, method=? WHERE oid=?', ('paid', _now(), str(st.get('payment_type') or '')[:30], oid))
            db().commit()
        elif not paid and ts in ('deny', 'cancel', 'expire', 'failure') and cur['status'] == 'pending':
            q('UPDATE hka_orders SET status=? WHERE oid=?', (ts, oid))
            db().commit()


@bp.post('/api/pay/notify')
def pay_notify():
    """Webhook Midtrans. Isi Payment Notification URL di dashboard: https://<domain>/hka/api/pay/notify"""
    d = request.get_json(silent=True) or {}
    oid, sc, ga, sig = (str(d.get(k, '')) for k in ('order_id', 'status_code', 'gross_amount', 'signature_key'))
    if not MT_KEY or not oid:
        return err('Tidak valid', 400)
    exp = hashlib.sha512((oid + sc + ga + MT_KEY).encode()).hexdigest()
    if not hmac.compare_digest(sig, exp):
        return err('Tanda tangan salah', 403)
    _pay_apply(oid)
    return jsonify(ok=True)


@bp.get('/api/pay/check')
def pay_check():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    oid = request.args.get('order', '')
    o = q('SELECT status FROM hka_orders WHERE oid=? AND uid=?', (oid, u['id'])).fetchone()
    if o and o['status'] == 'pending' and MT_KEY and not _rl('pc:%d' % u['id'], 60, 600):
        _pay_apply(oid)
    return jsonify(_tier_view(u['id']))


# ---- riwayat versi berkas (Pro) ----
def _snap(uid, path, new, now, force=False):
    """Simpan isi lama berkas sebelum ditimpa. Jeda VER_GAP agar simpan realtime tidak membanjiri riwayat."""
    r = q('SELECT content FROM hka_files WHERE uid=? AND path=?', (uid, path)).fetchone()
    if not r or r['content'] == new:
        return
    if not force:
        last = q('SELECT MAX(ts) AS t FROM hka_versions WHERE uid=? AND path=?', (uid, path)).fetchone()
        if last and last['t'] and now - int(last['t']) < VER_GAP:
            return
    tot = int(q('SELECT COALESCE(SUM(LENGTH(content)),0) AS t FROM hka_versions WHERE uid=?', (uid,)).fetchone()['t'])
    if tot + len(r['content'] or '') > VER_TOTAL:
        return
    q('INSERT INTO hka_versions(uid,path,ts,content) VALUES(?,?,?,?) ON CONFLICT(uid,path,ts) DO NOTHING', (uid, path, now, r['content']))
    for x in q('SELECT ts FROM hka_versions WHERE uid=? AND path=? ORDER BY ts DESC', (uid, path)).fetchall()[VER_MAX:]:
        q('DELETE FROM hka_versions WHERE uid=? AND path=? AND ts=?', (uid, path, x['ts']))


@bp.get('/api/versions')
def ver_list():
    u = _user()
    e = _pro_or(u)
    if e:
        return e
    p = request.args.get('path', '')
    if not _path_ok(p):
        return err('Nama berkas tidak valid')
    rows = q('SELECT ts,LENGTH(content) AS n FROM hka_versions WHERE uid=? AND path=? ORDER BY ts DESC', (u['id'], p)).fetchall()
    return jsonify(versions=[{'ts': int(r['ts']), 'size': int(r['n'] or 0)} for r in rows])


@bp.post('/api/versions/restore')
def ver_restore():
    u = _user()
    e = _pro_or(u)
    if e:
        return e
    d = request.get_json(silent=True) or {}
    p = d.get('path', '')
    try:
        ts = int(d.get('ts'))
    except Exception:
        return err('Versi tidak valid')
    if not _path_ok(p):
        return err('Nama berkas tidak valid')
    r = q('SELECT content FROM hka_versions WHERE uid=? AND path=? AND ts=?', (u['id'], p, ts)).fetchone()
    if not r:
        return err('Versi tidak ditemukan', 404)
    now = _now()
    _snap(u['id'], p, r['content'], now, True)   # keadaan sekarang disimpan dulu
    q('INSERT INTO hka_files(uid,path,content,updated) VALUES(?,?,?,?) ON CONFLICT(uid,path) DO UPDATE SET content=excluded.content,updated=excluded.updated', (u['id'], p, r['content'], now))
    db().commit()
    return jsonify(ok=True, content=r['content'])


# ---- backup proyek (Pro): berkas teks + folder, zip di disk HKA_DATA/backups/<uid>/ ----
def _bdir(uid):
    d = os.path.join(DATA, 'backups', str(int(uid)))
    os.makedirs(d, exist_ok=True)
    return d


def _bk_ls(uid):
    dr = _bdir(uid)
    m = {f: os.path.getsize(os.path.join(dr, f)) for f in os.listdir(dr) if f.endswith('.zip')}
    if s3_on():
        for f, sz in s3_ls(s3_k('backups', int(uid), '')):
            if f.endswith('.zip') and '/' not in f:
                m.setdefault(f, sz)
    return sorted(m.items(), reverse=True)


def _bk_rm(uid, f):
    fp = os.path.join(_bdir(uid), f)
    if os.path.isfile(fp):
        os.remove(fp)
    s3_rm(s3_k('backups', int(uid), f))


def _bk_get(uid, bid):
    """Path lokal zip backup (diunduh sementara dari S3 bila perlu, dihapus setelah respons). None kalau tidak ada."""
    if not _bid_ok(bid):
        return None
    fp = os.path.join(_bdir(uid), str(bid) + '.zip')
    if os.path.isfile(fp):
        return fp
    if not s3_on():
        return None
    from flask import after_this_request
    _fd, tp = tempfile.mkstemp(prefix='hkabk')
    os.close(_fd)

    @after_this_request
    def _cl(resp):
        try:
            os.remove(tp)
        except OSError:
            pass
        return resp
    return tp if s3_dl(s3_k('backups', int(uid), str(bid) + '.zip'), tp) else None


def _bid_ok(s):
    return isinstance(s, str) and bool(re.fullmatch(r'\d{9,11}_\d{1,7}', s))


@bp.get('/api/backups')
def bk_list():
    u = _user()
    e = _pro_or(u)
    if e:
        return e
    out = []
    for f, sz in _bk_ls(u['id']):
        m = re.fullmatch(r'(\d{9,11})_(\d{1,7})\.zip', f)
        if m:
            out.append({'id': f[:-4], 'ts': int(m.group(1)), 'files': int(m.group(2)), 'size': sz})
    return jsonify(backups=out, keep=BACKUP_KEEP)


@bp.post('/api/backup')
def bk_make():
    u = _user()
    e = _pro_or(u)
    if e:
        return e
    uid = u['id']
    if _rl('bk:%d' % uid, 6, 3600):
        return err('Terlalu sering membuat backup. Coba lagi nanti.', 429)
    tot = int(q('SELECT COALESCE(SUM(LENGTH(content)),0) AS t FROM hka_files WHERE uid=?', (uid,)).fetchone()['t'])
    if tot > BACKUP_MAX:
        return err('Proyek terlalu besar untuk backup (maks %d MB teks).' % (BACKUP_MAX // 1_000_000), 413)
    rows = q('SELECT path,content FROM hka_files WHERE uid=?', (uid,)).fetchall()
    dirs = [r['path'] for r in q('SELECT path FROM hka_dirs WHERE uid=?', (uid,)).fetchall()]
    ts, n, dr = _now(), len(rows), _bdir(uid)
    fp = os.path.join(dr, '%d_%d.zip' % (ts, n))
    with zipfile.ZipFile(fp + '.tmp', 'w', zipfile.ZIP_DEFLATED) as z:
        for r in rows:
            z.writestr('files' + r['path'], r['content'] or '')
        z.writestr('MANIFEST.json', json.dumps({'ts': ts, 'files': n, 'dirs': dirs}))
    os.replace(fp + '.tmp', fp)
    if s3_on() and s3_up(s3_k('backups', int(uid), os.path.basename(fp)), fp, 'application/zip'):
        os.remove(fp)
    for f, _sz in _bk_ls(uid)[BACKUP_KEEP:]:
        _bk_rm(uid, f)
    return jsonify(ok=True, id='%d_%d' % (ts, n), files=n)


@bp.post('/api/backup/restore')
def bk_restore():
    u = _user()
    e = _pro_or(u)
    if e:
        return e
    uid = u['id']
    bid = (request.get_json(silent=True) or {}).get('id', '')
    fp = _bk_get(uid, bid)
    if not fp:
        return err('Backup tidak ditemukan', 404)
    now, n = _now(), 0
    with zipfile.ZipFile(fp) as z:
        items = [(i.filename[5:], i) for i in z.infolist() if i.filename.startswith('files/') and not i.is_dir()]
        if sum(i.file_size for _, i in items) > _quota(uid):
            return err('Isi backup melebihi kuota penyimpanan.', 413)
        for p, i in items:
            if not _path_ok(p) or i.file_size > MAX_FILE:
                continue
            t = z.read(i).decode('utf-8', 'replace')
            _snap(uid, p, t, now)
            q('INSERT INTO hka_files(uid,path,content,updated) VALUES(?,?,?,?) ON CONFLICT(uid,path) DO UPDATE SET content=excluded.content,updated=excluded.updated', (uid, p, t, now))
            n += 1
        try:
            for dpath in json.loads(z.read('MANIFEST.json')).get('dirs', []):
                if _path_ok(dpath):
                    q('INSERT INTO hka_dirs(uid,path) VALUES(?,?) ON CONFLICT(uid,path) DO NOTHING', (uid, dpath))
        except Exception:
            pass
    db().commit()
    return jsonify(ok=True, files=n)


@bp.get('/api/backup/download')
def bk_download():
    u = _user()
    e = _pro_or(u)
    if e:
        return e
    bid = request.args.get('id', '')
    fp = os.path.join(_bdir(u['id']), str(bid) + '.zip')
    if _bid_ok(bid) and not os.path.isfile(fp) and s3_on():
        sr = s3_stream(s3_k('backups', int(u['id']), str(bid) + '.zip'), 'application/zip', 'hka-backup-%s.zip' % bid, True)
        if sr:
            return sr
    if not _bid_ok(bid) or not os.path.isfile(fp):
        return err('Backup tidak ditemukan', 404)
    return send_file(fp, mimetype='application/zip', as_attachment=True, download_name='hka-backup-%s.zip' % bid)


@bp.delete('/api/backup')
def bk_delete():
    u = _user()
    e = _pro_or(u)
    if e:
        return e
    bid = request.args.get('id', '')
    if _bid_ok(bid):
        _bk_rm(u['id'], str(bid) + '.zip')
    return jsonify(ok=True)


# ===== antrean prioritas AI (Pro didahulukan), batas parameter tier Free =====
import heapq


class _PrioQ:
    """Slot relay AI global. Pro (prio 0) dilayani sebelum Free (prio 1); dalam satu kelas urut kedatangan."""

    def __init__(self, n):
        self.n, self.used, self.w, self.seq = n, 0, [], 0
        self.c = threading.Condition()

    def acquire(self, prio, timeout=90):
        with self.c:
            self.seq += 1
            me = (prio, self.seq)
            heapq.heappush(self.w, me)
            end = time.time() + timeout
            while not (self.used < self.n and self.w[0] == me):
                left = end - time.time()
                if left <= 0:
                    self.w.remove(me)
                    heapq.heapify(self.w)
                    self.c.notify_all()
                    return False
                self.c.wait(left)
            heapq.heappop(self.w)
            self.used += 1
            self.c.notify_all()
            return True

    def release(self):
        with self.c:
            self.used = max(0, self.used - 1)
            self.c.notify_all()


_PQ = _PrioQ(int(os.environ.get('HKA_AI_SLOTS', 24)))
_ADV_KEYS = ('temperature', 'top_p', 'top_k', 'reasoning_effort', 'reasoning', 'thinking', 'frequency_penalty',
             'presence_penalty', 'seed', 'stop', 'stop_sequences', 'enable_thinking', 'thinking_budget', 'n')


def _tier_body(uid, data):
    """Free: buang parameter lanjutan dan batasi max token. Pro: apa adanya."""
    if not data or _is_pro(uid):
        return data
    try:
        b = json.loads(data)
    except Exception:
        return data
    if not isinstance(b, dict):
        return data
    for k in _ADV_KEYS:
        b.pop(k, None)
    for k in ('max_tokens', 'max_completion_tokens'):
        if isinstance(b.get(k), (int, float)) and b[k] > FREE_MAXTOK:
            b[k] = FREE_MAXTOK
    return json.dumps(b).encode()


def _once(fn):
    box = [False]

    def f():
        if not box[0]:
            box[0] = True
            fn()
    return f


# ---- banner akun (Pro): gambar/GIF/video, posisi bisa diatur ----
_BN_OK = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp', 'image/gif': 'gif', 'video/webm': 'webm', 'video/mp4': 'mp4'}


def _bn_magic(m, b):
    if m == 'image/jpeg':
        return b[:2] == b'\xff\xd8'
    if m == 'image/png':
        return b[:4] == b'\x89PNG'
    if m == 'image/gif':
        return b[:4] == b'GIF8'
    if m == 'image/webp':
        return b[:4] == b'RIFF' and b[8:12] == b'WEBP'
    if m == 'video/webm':
        return b[:4] == b'\x1aE\xdf\xa3'
    return b[4:8] == b'ftyp'


def _bn_meta(uid):
    try:
        r = q('SELECT banner FROM hka_users WHERE id=?', (uid,)).fetchone()
        m = json.loads((r['banner'] if r else '') or '{}')
        return m if isinstance(m, dict) else {}
    except Exception:
        return {}


def _bn_path(uid):
    d = os.path.join(DATA, 'banners')
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, '%d.bin' % int(uid))


def _bn_save(uid, m):
    q('UPDATE hka_users SET banner=? WHERE id=?', (json.dumps(m), uid))
    db().commit()


@bp.put('/api/banner')
def bn_put():
    u = _user()
    e = _pro_or(u)
    if e:
        return e
    mime = (request.headers.get('Content-Type') or '').split(';')[0].strip().lower()
    if mime not in _BN_OK:
        return err('Format banner tidak didukung (JPG, PNG, WebP, GIF, WebM, MP4).')
    data = request.get_data(cache=False)
    if not data or len(data) > BANNER_MAX:
        return err('Banner terlalu besar (maks %d MB setelah dikompres).' % (BANNER_MAX // 1_000_000), 413)
    if not _bn_magic(mime, data):
        return err('Isi berkas tidak sesuai formatnya.')
    old = _bn_meta(u['id'])
    if s3_on() and s3_put(s3_k('banners', int(u['id'])), data, mime):
        try:
            os.remove(_bn_path(u['id']))
        except OSError:
            pass
    else:
        with open(_bn_path(u['id']), 'wb') as f:
            f.write(data)
    m = {'m': mime, 'x': old.get('x', 50), 'y': old.get('y', 50), 's': old.get('s', 100), 'ts': _now(), 'size': len(data)}
    _bn_save(u['id'], m)
    return jsonify(banner=m)


@bp.get('/api/banner')
def bn_get():
    u = _user()
    e = _pro_or(u)
    if e:
        return e
    m, fp = _bn_meta(u['id']), _bn_path(u['id'])
    r = None
    if m.get('m') and not os.path.isfile(fp) and s3_on():
        r = s3_stream(s3_k('banners', int(u['id'])), m['m'])
    if r is None:
        if not m.get('m') or not os.path.isfile(fp):
            return err('Belum ada banner', 404)
        r = send_file(fp, mimetype=m['m'], conditional=True, max_age=0)
    r.headers['Cache-Control'] = 'private, max-age=0, must-revalidate'
    return r


@bp.post('/api/banner/pos')
def bn_pos():
    u = _user()
    e = _pro_or(u)
    if e:
        return e
    m = _bn_meta(u['id'])
    if not m.get('m'):
        return err('Belum ada banner', 404)
    d = request.get_json(silent=True) or {}
    try:
        m['x'] = max(0, min(100, int(d.get('x', m.get('x', 50)))))
        m['y'] = max(0, min(100, int(d.get('y', m.get('y', 50)))))
        m['s'] = max(100, min(300, int(d.get('s', m.get('s', 100)))))
    except Exception:
        return err('Nilai tidak valid')
    _bn_save(u['id'], m)
    return jsonify(banner=m)


@bp.delete('/api/banner')
def bn_del():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    try:
        os.remove(_bn_path(u['id']))
    except OSError:
        pass
    s3_rm(s3_k('banners', int(u['id'])))
    _bn_save(u['id'], {})
    return jsonify(ok=True)


# ---- batas ekspor proyek (Free: EXPORT_FREE per bulan, Pro: tanpa batas) ----
def _mo():
    t = time.gmtime(time.time() + 25200)
    return 1_000_000 + t.tm_year * 12 + t.tm_mon


@bp.post('/api/export/use')
def export_use():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    if _is_pro(u['id']):
        return jsonify(ok=True, left=-1)
    mo = _mo()
    r = q('SELECT n FROM hka_usage WHERE uid=? AND wk=?', (u['id'], mo)).fetchone()
    n = int(r['n']) if r else 0
    if n >= EXPORT_FREE:
        return jsonify(error='Batas ekspor Free %d kali per bulan sudah habis. Pro: ekspor tanpa batas.' % EXPORT_FREE, need='export'), 402
    q('INSERT INTO hka_usage(uid,wk,n) VALUES(?,?,1) ON CONFLICT(uid,wk) DO UPDATE SET n=hka_usage.n+1', (u['id'], mo))
    db().commit()
    return jsonify(ok=True, left=EXPORT_FREE - n - 1)


# ---- dukungan: laporan Pro ditangani lebih dulu ----
def _is_admin(u):
    return bool(ADMINS) and ((u['email'] or '').lower() in ADMINS or (u['username'] or '').lower() in ADMINS)


@bp.post('/api/support')
def sup_send():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    msg = str((request.get_json(silent=True) or {}).get('msg', '')).strip()[:2000]
    if len(msg) < 10:
        return err('Tulis laporan minimal 10 huruf.')
    if _rl('sup:%d' % u['id'], 5, 3600):
        return err('Terlalu sering mengirim laporan. Coba lagi nanti.', 429)
    rid = secrets.token_urlsafe(8)
    q('INSERT INTO hka_reports(rid,uid,prio,msg,ts,status) VALUES(?,?,?,?,?,?)', (rid, u['id'], 1 if _is_pro(u['id']) else 0, msg, _now(), 'open'))
    db().commit()
    return jsonify(ok=True, id=rid, priority=_is_pro(u['id']))


@bp.get('/api/support')
def sup_mine():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    rows = q('SELECT rid,prio,msg,ts,status FROM hka_reports WHERE uid=? ORDER BY ts DESC LIMIT 20', (u['id'],)).fetchall()
    return jsonify(reports=[{'id': r['rid'], 'prio': int(r['prio']), 'msg': r['msg'], 'ts': int(r['ts']), 'status': r['status']} for r in rows])


@bp.get('/api/support/all')
def sup_all():
    u = _user()
    if not u or not _is_admin(u):
        return err('Hanya admin.', 403)
    rows = q('SELECT r.rid,r.prio,r.msg,r.ts,r.status,u.email FROM hka_reports r LEFT JOIN hka_users u ON u.id=r.uid WHERE r.status=? ORDER BY r.prio DESC, r.ts ASC LIMIT 100', ('open',)).fetchall()
    return jsonify(reports=[{'id': r['rid'], 'prio': int(r['prio']), 'msg': r['msg'], 'ts': int(r['ts']), 'email': r['email']} for r in rows])


@bp.post('/api/support/close')
def sup_close():
    u = _user()
    if not u or not _is_admin(u):
        return err('Hanya admin.', 403)
    q('UPDATE hka_reports SET status=? WHERE rid=?', ('closed', str((request.get_json(silent=True) or {}).get('id', ''))))
    db().commit()
    return jsonify(ok=True)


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
    if off == 0 and _used(u['id']) - (int(row['size']) if row else 0) + total > _quota(u['id']):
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
    if s3_on() and off + n >= total and s3_up(s3_k('blobs', fid), fp, mime) and s3_size(s3_k('blobs', fid)) == off + n:
        os.remove(fp)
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
    if not r:
        return err('Tidak ada', 404)
    fp = _bp(u['id'], r['fid'])
    if not os.path.exists(fp) and s3_on():
        sr = s3_stream(s3_k('blobs', r['fid']), r['mime'], os.path.basename(p), request.args.get('dl') == '1')
        if sr:
            return sr
    if not os.path.exists(fp):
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
            s3_rm(s3_k('blobs', r['fid']))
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
# fitur yang baru terbuka kalau 2FA akun aktif (ai, terminal, roblox). Kosongkan env untuk mematikan.
MFA_FEAT = {x.strip().lower() for x in os.environ.get('HKA_MFA_FEATURES', 'ai,terminal,roblox').split(',') if x.strip()}


def _feat_block(u, feat):
    if feat in MFA_FEAT and not u['totp_on']:
        return jsonify(error='Aktifkan 2FA dulu untuk memakai fitur ini', need2fa=True, feature=feat), 403
    return None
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


DONATE_URL = 'https://saweria.co/hkaproduction'


@bp.get('/api/donate/config')
def donate_config():
    # Tautan donasi Saweria. Boleh diganti lewat HKA_SAWERIA_URL, tetapi hanya untuk domain saweria.co.
    u = (os.environ.get('HKA_SAWERIA_URL') or DONATE_URL).strip()
    if not u.startswith('https://saweria.co/') or len(u) > 120:
        u = DONATE_URL
    r = jsonify(url=u, handle=u.rstrip('/').rsplit('/', 1)[-1])
    r.headers['Cache-Control'] = 'public, max-age=300'
    return r


def create_app():
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = 64 * 1024 * 1024
    app.register_blueprint(bp)
    if any((S3_ENDPOINT, S3_BUCKET, S3_KEY, S3_SECRET)) and not s3_on():
        print('PERINGATAN: HKA_S3_* belum lengkap, memakai disk lokal', flush=True)
    if s3_on() and os.environ.get('HKA_S3_MIGRATE') == '1':
        def _mig():
            with app.app_context():
                try:
                    s3_migrate()
                except Exception as _e:
                    print('migrasi S3 gagal:', _e, flush=True)
        threading.Thread(target=_mig, daemon=True).start()
    app.add_url_rule('/', 'root', page)
    def _pg(**_k):
        return page()
    for _i, _r in enumerate(('/dash', '/home', '/editor', '/search', '/terminal', '/settings', '/chat', '/chat/<cid>',
                             '/auth', '/auth/login', '/auth/signup', '/roblox/', '/tier/',
                             '/donate/', '/donate/<path:sub>')):
        app.add_url_rule(_r, 'hkapg%d' % _i, _pg)
    # alias alamat tambahan: semuanya melayani halaman yang sama, router di sisi klien yang memilih tampilan
    for _i, _r in enumerate(('/setting', '/setting/', '/settings/', '/settings/<path:sub>', '/pengaturan', '/pengaturan/',
                             '/account', '/akun', '/profile', '/security', '/keamanan',
                             '/ai', '/ai/', '/ai/<cid>', '/assistant', '/asisten', '/chat/',
                             '/login', '/signin', '/masuk', '/signup', '/register', '/daftar', '/auth/', '/auth/<path:sub>',
                             '/files', '/berkas', '/explorer', '/code', '/editor/', '/editor/<path:sub>',
                             '/dash/', '/home/', '/search/', '/cari', '/terminal/', '/beranda',
                             '/donate', '/donasi', '/roblox')):
        app.add_url_rule(_r, 'hkapx%d' % _i, _pg)
    def _to_tier(**_k):
        return redirect('/tier/', 302)
    for _i, _r in enumerate(('/tier', '/pricing', '/upgrade', '/paket', '/plans')):
        app.add_url_rule(_r, 'hkapt%d' % _i, _to_tier)
    @app.route('/hka-media.js')
    def _hka_media_js():
        if not os.path.exists(os.path.join(HERE, 'hka-media.js')):
            abort(404)
        r = send_file(os.path.join(HERE, 'hka-media.js'), mimetype='application/javascript')
        r.headers['Cache-Control'] = 'no-cache'
        return r
    @app.route('/hka-donate.js')
    def _hka_donate_js():
        r = send_file(os.path.join(HERE, 'hka-donate.js'), mimetype='application/javascript')
        r.headers['Cache-Control'] = 'no-cache'
        return r
    @app.route('/hka-donate-qr.png')
    def _hka_donate_qr():
        r = send_file(os.path.join(HERE, 'hka-donate-qr.png'), mimetype='image/png')
        r.headers['Cache-Control'] = 'public, max-age=86400'
        return r
    @app.route('/hka-lang.js')
    def _hka_lang_js():
        r = send_file(os.path.join(HERE, 'hka-lang.js'), mimetype='application/javascript')
        r.headers['Cache-Control'] = 'no-cache'
        return r
    @app.route('/hka-roblox.js')
    def _hka_rbx_js():
        r = send_file(os.path.join(HERE, 'hka-roblox.js'), mimetype='application/javascript')
        r.headers['Cache-Control'] = 'no-cache'
        return r
    @app.route('/hka-tier.js')
    def _hka_tier_js():
        r = send_file(os.path.join(HERE, 'hka-tier.js'), mimetype='application/javascript')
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
