"""Backend Hka Fragment untuk server sendiri (Instabox / suga).

Jalan sendiri:   python hka_server.py        (port dari HKA_PORT, default 5100)
Gabung ke app:   from hka_server import bp ; app.register_blueprint(bp)

Daftar: HANYA Google (Firebase Auth). Setelah itu boleh atur username + kata sandi (/api/profile) lalu login lewat /api/login.

Env (boleh di sugaapp.env):
  DATABASE_URL         URL Postgres langsung dari Prisma (postgres://...). Kosong = SQLite lokal.
  HKA_SECRET           kunci tanda tangan token sesi (wajib diisi di produksi)
  HKA_FB_API_KEY       Firebase Web API key
  HKA_FB_AUTH_DOMAIN   mis. proyekmu.firebaseapp.com
  HKA_FB_PROJECT_ID    Firebase project id
  HKA_FB_APP_ID        Firebase web app id
  HKA_ORIGIN           asal yang boleh memanggil API, pisah koma, default *
  PORT / HKA_PORT      port saat jalan sendiri (PORT dari host dipakai dulu, default 5100)
  HKA_DB               lokasi SQLite bila DATABASE_URL kosong (default hka.db)
Dependensi: flask, psycopg2-binary (hanya bila pakai DATABASE_URL).
"""
import base64, hashlib, hmac, io, json, os, re, secrets, sqlite3, time, urllib.request, urllib.error, zipfile
from flask import Blueprint, Flask, Response, g, jsonify, request, send_file

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get('HKA_DB', os.path.join(HERE, 'hka.db'))
URL = os.environ.get('DATABASE_URL', '').strip()
ORIGINS = [o.strip() for o in os.environ.get('HKA_ORIGIN', '*').split(',') if o.strip()]
FB_KEY = os.environ.get('HKA_FB_API_KEY', '').strip()
FB_PROJECT = os.environ.get('HKA_FB_PROJECT_ID', '').strip()
MAX_FILE = 2 * 1024 * 1024          # 2 MB per berkas
MAX_TOTAL = 50 * 1024 * 1024        # 50 MB per akun
TOKEN_TTL = 30 * 86400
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
    c.commit()
    for col in ('username TEXT', 'pw_salt TEXT', 'pw_hash TEXT', 'photo TEXT'):
        try:
            cur.execute('ALTER TABLE hka_users ADD COLUMN ' + ('IF NOT EXISTS ' if PG else '') + col)
            c.commit()
        except Exception:
            c.rollback()
    cur.execute('CREATE UNIQUE INDEX IF NOT EXISTS hka_users_username ON hka_users(username)')
    c.commit()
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
    uid = _verify(h[7:]) if h.startswith('Bearer ') else None
    if not uid:
        return None
    return q('SELECT ' + COLS + ' FROM hka_users WHERE id=?', (uid,)).fetchone()


def _pub(u):
    return {'id': u['id'], 'email': u['email'], 'name': u['name'], 'username': u['username'], 'photo': u['photo'] or '', 'hasPw': bool(u['pw_hash'])}


def err(msg, code=400):
    return jsonify(error=msg), code


def _google(id_token):
    """Verifikasi ID token Firebase lewat Google. Balikkan data akun Google atau None."""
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
    if not u or not any(p.get('providerId') == 'google.com' for p in u.get('providerUserInfo', [])):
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
    if o and ('*' in ORIGINS or o in ORIGINS):
        r.headers['Access-Control-Allow-Origin'] = o
        r.headers['Vary'] = 'Origin'
        r.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
        r.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, OPTIONS'
    return r


@bp.route('/api/<path:_>', methods=['OPTIONS'])
def pre(_):
    return '', 204


@bp.get('/health')
def health():
    return jsonify(ok=not INIT_ERR, db='postgres' if PG else 'sqlite', error=INIT_ERR or None), (500 if INIT_ERR else 200)


@bp.get('/api/config')
def config():
    e = os.environ.get
    return jsonify(apiKey=FB_KEY, authDomain=e('HKA_FB_AUTH_DOMAIN', ''), projectId=FB_PROJECT, appId=e('HKA_FB_APP_ID', ''))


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
    name = (gu.get('displayName') or email.split('@')[0])[:60]
    photo = gu.get('photoUrl') or ''
    if not photo.startswith('https://'):
        photo = ''
    gid = gu['localId']
    existed = q('SELECT 1 FROM hka_users WHERE gid=?', (gid,)).fetchone()
    q('INSERT INTO hka_users(gid,email,name,photo,created) VALUES(?,?,?,?,?) ON CONFLICT(gid) DO UPDATE SET email=excluded.email,photo=excluded.photo',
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
    total = int(q('SELECT COALESCE(SUM(LENGTH(content)),0) AS t FROM hka_files WHERE uid=?', (u['id'],)).fetchone()['t'])
    now = int(time.time())
    for p, t in put.items():
        if not _path_ok(p) or not isinstance(t, str):
            return err('Nama berkas tidak valid: ' + str(p)[:80])
        if len(t) > MAX_FILE:
            return err('Berkas terlalu besar: ' + p, 413)
        total += len(t)
    if total > MAX_TOTAL * 2:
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
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for r in q('SELECT path,content FROM hka_files WHERE uid=?', (u['id'],)).fetchall():
            z.writestr(r['path'][len(HOME):], r['content'])
    buf.seek(0)
    return send_file(buf, mimetype='application/zip', as_attachment=True, download_name='hka-fragment.zip')


@bp.get('/')
def page():
    p = os.path.join(HERE, 'HkaFragment.html')
    return send_file(p) if os.path.exists(p) else Response('HkaFragment.html tidak ada di folder ini', 404)


def create_app():
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = 12 * 1024 * 1024
    app.register_blueprint(bp)
    app.add_url_rule('/', 'root', page)
    return app


if __name__ == '__main__':
    create_app().run(host='0.0.0.0', port=int(os.environ.get('PORT') or os.environ.get('HKA_PORT') or 5100))
