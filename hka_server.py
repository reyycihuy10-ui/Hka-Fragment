"""Backend Hka Fragment untuk server sendiri (Instabox / suga).

Jalan sendiri:   python hka_server.py        (port dari HKA_PORT, default 5100)
Gabung ke app:   from hka_server import bp ; app.register_blueprint(bp)

Env (boleh di sugaapp.env):
  HKA_SECRET   kunci tanda tangan token (wajib diisi di produksi)
  HKA_DB       lokasi database SQLite (default hka.db)
  HKA_ORIGIN   asal yang boleh memanggil API, pisah koma, default *
  HKA_PORT     port saat jalan sendiri
Frontend: set window.HKA_API = 'https://alamat-server/hka/api' bila beda domain.
"""
import base64, hashlib, hmac, io, json, os, re, secrets, sqlite3, time, zipfile
from flask import Blueprint, Flask, Response, g, jsonify, request, send_file

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get('HKA_DB', os.path.join(HERE, 'hka.db'))
ORIGINS = [o.strip() for o in os.environ.get('HKA_ORIGIN', '*').split(',') if o.strip()]
MAX_FILE = 2 * 1024 * 1024          # 2 MB per berkas
MAX_TOTAL = 50 * 1024 * 1024        # 50 MB per akun
TOKEN_TTL = 30 * 86400
HOME = '/home/user/'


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


def db():
    if 'db' not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
        g.db.executescript(
            'PRAGMA journal_mode=WAL;'
            'CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT, salt TEXT, hash TEXT, created INTEGER);'
            'CREATE TABLE IF NOT EXISTS files(uid INTEGER, path TEXT, content TEXT, updated INTEGER, PRIMARY KEY(uid,path));')
    return g.db


@bp.teardown_app_request
def _close(_):
    d = g.pop('db', None)
    if d:
        d.close()


def _hash(pw, salt):
    return hashlib.pbkdf2_hmac('sha256', pw.encode(), bytes.fromhex(salt), 200_000).hex()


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
    return db().execute('SELECT id,email,name FROM users WHERE id=?', (uid,)).fetchone()


def _pub(u):
    return {'id': u['id'], 'email': u['email'], 'name': u['name']}


def err(msg, code=400):
    return jsonify(error=msg), code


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
    return jsonify(ok=True)


@bp.post('/api/register')
def register():
    if _limited():
        return err('Terlalu banyak percobaan, coba lagi nanti', 429)
    d = request.get_json(silent=True) or {}
    email, pw, name = str(d.get('email', '')).strip().lower(), str(d.get('password', '')), str(d.get('name', '')).strip()[:60]
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
        return err('Email tidak valid')
    if len(pw) < 8:
        return err('Kata sandi minimal 8 karakter')
    salt = secrets.token_hex(16)
    try:
        cur = db().execute('INSERT INTO users(email,name,salt,hash,created) VALUES(?,?,?,?,?)', (email, name or email.split('@')[0], salt, _hash(pw, salt), int(time.time())))
        db().commit()
    except sqlite3.IntegrityError:
        return err('Email sudah terdaftar', 409)
    u = db().execute('SELECT id,email,name FROM users WHERE id=?', (cur.lastrowid,)).fetchone()
    return jsonify(token=_sign(u['id']), user=_pub(u))


@bp.post('/api/login')
def login():
    if _limited():
        return err('Terlalu banyak percobaan, coba lagi nanti', 429)
    d = request.get_json(silent=True) or {}
    u = db().execute('SELECT * FROM users WHERE email=?', (str(d.get('email', '')).strip().lower(),)).fetchone()
    if not u or not hmac.compare_digest(u['hash'], _hash(str(d.get('password', '')), u['salt'])):
        return err('Email atau kata sandi salah', 401)
    return jsonify(token=_sign(u['id']), user=_pub(u))


@bp.get('/api/me')
def me():
    u = _user()
    return jsonify(user=_pub(u)) if u else err('Belum masuk', 401)


@bp.get('/api/files')
def files_get():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    rows = db().execute('SELECT path,content FROM files WHERE uid=?', (u['id'],)).fetchall()
    return jsonify(files={r['path']: r['content'] for r in rows})


@bp.put('/api/files')
def files_put():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    d = request.get_json(silent=True) or {}
    put, dele = d.get('files') or {}, d.get('deleted') or []
    if not isinstance(put, dict) or not isinstance(dele, list):
        return err('Format salah')
    c = db()
    total = c.execute('SELECT COALESCE(SUM(LENGTH(content)),0) FROM files WHERE uid=?', (u['id'],)).fetchone()[0]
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
        c.execute('INSERT INTO files(uid,path,content,updated) VALUES(?,?,?,?) ON CONFLICT(uid,path) DO UPDATE SET content=excluded.content,updated=excluded.updated', (u['id'], p, t, now))
    for p in dele:
        if _path_ok(p):
            c.execute('DELETE FROM files WHERE uid=? AND path=?', (u['id'], p))
    c.commit()
    return jsonify(ok=True)


@bp.get('/api/zip')
def zip_all():
    u = _user()
    if not u:
        return err('Belum masuk', 401)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for r in db().execute('SELECT path,content FROM files WHERE uid=?', (u['id'],)):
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
    return app


if __name__ == '__main__':
    create_app().run(host='0.0.0.0', port=int(os.environ.get('HKA_PORT', 5100)))
