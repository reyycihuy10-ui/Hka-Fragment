"""Enkripsi API key HKA (AES-256-GCM).

Kunci TIDAK disimpan di database atau source code:
  HKA_ENC_KEYS=k2:<base64 32 byte>,k1:<base64>   (yang pertama = aktif, sisanya hanya untuk dekripsi)
  atau HKA_ENC_KEY_FILE=/path/di/luar/source     (format sama, boleh satu per baris)

CLI:  python hka_crypto.py genkey [id] | status | migrate
Tanpa kunci / library `cryptography`: tidak ada key baru yang disimpan (fail closed), data lama tidak disentuh.
"""
import base64, copy, glob, json, os, re, sys, urllib.parse

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:
    AESGCM = None

REF = 'hkaref:'
_REF_RE = re.compile(r'hkaref:((?:c|ws)\.[A-Za-z0-9_-]+):[^\s&"\']*')
HOSTS = {'hka': 'api.kilo.ai', 'kilo': 'api.kilo.ai', 'openai': 'api.openai.com', 'claude': 'api.anthropic.com',
         'gemini': 'generativelanguage.googleapis.com', 'groq': 'api.groq.com', 'deepseek': 'api.deepseek.com',
         'grok': 'api.x.ai', 'nvidia': 'integrate.api.nvidia.com', 'mistral': 'api.mistral.ai'}
QWEN = {'sg': 'dashscope-intl.aliyuncs.com', 'us': 'dashscope-us.aliyuncs.com', 'cn': 'dashscope.aliyuncs.com'}
WS_HOSTS = {'gcse': 'www.googleapis.com', 'parallel': 'api.parallel.ai', 'perplexity': 'api.perplexity.ai',
            'serpapi': 'serpapi.com', 'linkup': 'api.linkup.so', 'tavily': 'api.tavily.com', 'brave': 'api.search.brave.com',
            'exa': 'api.exa.ai', 'serper': 'google.serper.dev', 'jina': 's.jina.ai', 'firecrawl': 'api.firecrawl.dev'}


class CryptoError(Exception):
    """Pesan error tidak pernah berisi key atau ciphertext."""


# ---------- kunci & primitif ----------
def keys():
    raw = os.environ.get('HKA_ENC_KEYS', '')
    path = os.environ.get('HKA_ENC_KEY_FILE', '').strip()
    if not raw and path:
        try:
            with open(path) as f:
                raw = f.read()
        except OSError:
            raise CryptoError('File kunci enkripsi tidak bisa dibaca')
    out = {}
    for part in re.split(r'[,\s]+', raw.strip()):
        if not part:
            continue
        kid, _, b = part.partition(':')
        try:
            k = base64.urlsafe_b64decode(b.replace('+', '-').replace('/', '_') + '=' * (-len(b) % 4))
        except Exception:
            k = b''
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,16}', kid) or len(k) != 32:
            raise CryptoError('Format kunci enkripsi salah (butuh id:base64 32 byte)')
        out[kid] = k
    return out


def available():
    try:
        return AESGCM is not None and bool(keys())
    except CryptoError:
        return False


def encrypt(plain, aad):
    if AESGCM is None:
        raise CryptoError('Library cryptography belum terpasang')
    ks = keys()
    if not ks:
        raise CryptoError('Kunci enkripsi belum diatur')
    kid = next(iter(ks))
    n = os.urandom(12)
    ct = AESGCM(ks[kid]).encrypt(n, plain.encode(), aad.encode())
    return 'enc:v1:%s:%s' % (kid, base64.urlsafe_b64encode(n + ct).decode())


def decrypt(tok, aad):
    if AESGCM is None:
        raise CryptoError('Library cryptography belum terpasang')
    try:
        _, v, kid, b = tok.split(':', 3)
        raw = base64.urlsafe_b64decode(b)
        if v != 'v1':
            raise ValueError
        return AESGCM(keys()[kid]).decrypt(raw[:12], raw[12:], aad.encode()).decode()
    except Exception:
        raise CryptoError('API key tidak bisa didekripsi (kunci salah, hilang, atau data berubah)')


# ---------- setelan AI (hka_users.ai_set) ----------
def _aad(uid, slot, host):
    return 'hka|%d|%s|%s' % (int(uid), slot, host)


def slots(data):
    """(slot, dict pemilik field 'key')"""
    if not isinstance(data, dict):
        return
    c = data.get('c')
    for p, v in (c.items() if isinstance(c, dict) else []):
        if isinstance(v, dict):
            yield 'c.' + p, v
    ws = data.get('ws')
    k = ws.get('k') if isinstance(ws, dict) else None
    for p, v in (k.items() if isinstance(k, dict) else []):
        if isinstance(v, dict):
            yield 'ws.' + p, v


def slot_host(slot, owner):
    """Host HTTPS tempat key boleh dikirim. None = tidak bisa dipakai lewat relay."""
    kind, p = slot.split('.', 1)
    if kind == 'ws':
        return WS_HOSTS.get(p)
    if p == 'qwen':
        return QWEN.get(owner.get('region') or 'sg')
    if p in HOSTS:
        return HOSTS[p]
    u = urllib.parse.urlparse(str(owner.get('base') or '').strip())
    return u.hostname if u.scheme == 'https' else None


def mask(k):
    return '****' if len(k) <= 8 else k[:4] + '~' + k[-4:]


def public(data):
    """Salinan aman untuk dikirim ke frontend: semua key jadi referensi tersamar."""
    d = copy.deepcopy(data)
    for slot, o in slots(d):
        v = o.get('key')
        if isinstance(v, dict):
            o['key'] = '%s%s:%s' % (REF, slot, v.get('m') or '****')
        elif isinstance(v, str) and v:
            o['key'] = '%s%s:%s' % (REF, slot, mask(v))
        elif v:
            o.pop('key')
    return d


def merge_for_store(uid, incoming, stored):
    """Gabungkan setelan dari klien dengan yang tersimpan. -> (data aman disimpan, slot yang key barunya TIDAK disimpan)"""
    d = copy.deepcopy(incoming)
    old = {s: o.get('key') for s, o in slots(stored)}
    skipped = []
    for slot, o in slots(d):
        v = o.get('key')
        prev = old.get(slot)
        if not v:
            continue
        if not isinstance(v, str):          # klien tidak boleh menyuntik record terenkripsi
            v = REF
        if v.startswith(REF):
            if prev:
                o['key'] = prev
            else:
                o.pop('key')
            continue
        host = slot_host(slot, o)
        if host and available():
            o['key'] = {'e': encrypt(v, _aad(uid, slot, host)), 'h': host, 'm': mask(v)}
        elif prev and (prev == v or host):  # tanpa kunci: pertahankan data lama, jangan simpan plaintext baru
            o['key'] = prev
            if prev != v:
                skipped.append(slot)
        else:
            o.pop('key')
            skipped.append(slot)
    return d, skipped


def _plain(uid, slot, owner):
    v = owner.get('key')
    if isinstance(v, dict):
        return decrypt(v.get('e', ''), _aad(uid, slot, v.get('h', ''))), v.get('h')
    return v, slot_host(slot, owner)        # data lama (belum dimigrasi)


def resolve(uid, stored, url, headers):
    """Ganti referensi di header & query URL dengan key asli, HANYA untuk host milik key itu."""
    pu = urllib.parse.urlparse(url)
    owners = dict(slots(stored))
    used = []

    def sub(text):
        def one(m):
            slot = m.group(1)
            o = owners.get(slot)
            if not o or not o.get('key'):
                raise CryptoError('API key tidak ditemukan. Simpan ulang di pengaturan.')
            key, host = _plain(uid, slot, o)
            if pu.scheme != 'https' or not host or (pu.hostname or '').lower() != host.lower():
                raise CryptoError('API key ini tidak boleh dikirim ke host tersebut. Masukkan ulang key.')
            used.append(key)
            return key
        return _REF_RE.sub(one, text)

    hd = {k: sub(v) for k, v in headers.items()}
    if REF in urllib.parse.unquote(pu.query):
        q = urllib.parse.parse_qsl(pu.query, keep_blank_values=True)
        url = urllib.parse.urlunparse(pu._replace(query=urllib.parse.urlencode([(k, sub(v)) for k, v in q])))
    return url, hd, used


def rebind(uid_old, uid_new, raw):
    """Enkripsi ulang saat akun digabung (uid ikut diautentikasi). Gagal = raise, jangan hilangkan data."""
    d = json.loads(raw)
    for slot, o in slots(d):
        v = o.get('key')
        if isinstance(v, dict):
            p, h = _plain(uid_old, slot, o)
            o['key'] = {'e': encrypt(p, _aad(uid_new, slot, h)), 'h': h, 'm': v.get('m')}
    return json.dumps(d, separators=(',', ':'))


# ---------- token file (Copilot) ----------
def seal(tok, uid):
    return encrypt(tok, 'hka|%d|copilot' % int(uid))


def unseal(val, uid):
    if isinstance(val, str) and val.startswith('enc:'):
        return decrypt(val, 'hka|%d|copilot' % int(uid))
    return val


# ---------- migrasi & rotasi ----------
def migrate_row(uid, raw):
    """-> JSON baru, atau None bila tidak perlu diubah. Setiap hasil diverifikasi bisa didekripsi."""
    d = json.loads(raw)
    active = next(iter(keys()), None)
    changed = False
    for slot, o in slots(d):
        v = o.get('key')
        if not v or (isinstance(v, dict) and v.get('e', '').split(':')[2:3] == [active]):
            continue
        p, h = _plain(uid, slot, o)
        h = h or ''
        e = encrypt(p, _aad(uid, slot, h))
        if decrypt(e, _aad(uid, slot, h)) != p:
            raise CryptoError('Verifikasi migrasi gagal')
        o['key'] = {'e': e, 'h': h, 'm': mask(p)}
        changed = True
    return json.dumps(d, separators=(',', ':')) if changed else None


def migrate(conn, pg, token_dir=None):
    """Per baris, commit satu-satu, tidak pernah menimpa baris yang berubah di tengah jalan. Aman diulang."""
    if not available():
        raise CryptoError('Kunci enkripsi / library cryptography belum siap')
    ph = '%s' if pg else '?'
    cur = conn.cursor()
    cur.execute("SELECT id, ai_set FROM hka_users WHERE ai_set IS NOT NULL AND ai_set<>''")
    rows = [tuple(r) for r in cur.fetchall()]
    done, failed = 0, []
    for uid, raw in rows:
        try:
            new = migrate_row(uid, raw)
            if new:
                cur.execute('UPDATE hka_users SET ai_set=' + ph + ' WHERE id=' + ph + ' AND ai_set=' + ph, (new, uid, raw))
                done += cur.rowcount
                conn.commit()
        except Exception:
            conn.rollback()
            failed.append(uid)
    for f in glob.glob(os.path.join(token_dir, 'u*.json')) if token_dir else []:
        try:
            uid = int(os.path.basename(f)[1:-5])
            with open(f) as fh:
                j = json.load(fh)
            if not j.get('token') or j['token'].split(':')[:3] == ['enc', 'v1', next(iter(keys()))]:
                continue
            j['token'] = seal(unseal(j['token'], uid), uid)
            fd = os.open(f + '.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w') as fh:
                json.dump(j, fh)
            os.replace(f + '.tmp', f)
            done += 1
        except Exception:
            failed.append(os.path.basename(f))
    return done, failed


def _main(a):
    if a[:1] == ['genkey']:
        print('%s:%s' % (a[1] if len(a) > 1 else 'k1', base64.urlsafe_b64encode(os.urandom(32)).decode()))
    elif a[:1] == ['status']:
        print('cryptography:', 'ada' if AESGCM else 'TIDAK ADA', '| id kunci:', ', '.join(keys()) or '-')
    elif a[:1] == ['migrate']:
        url = os.environ.get('DATABASE_URL', '').strip()
        pg = url.startswith(('postgres://', 'postgresql://'))
        here = os.path.dirname(os.path.abspath(__file__))
        if pg:
            import psycopg2
            conn = psycopg2.connect(url)
        else:
            import sqlite3
            conn = sqlite3.connect(os.environ.get('HKA_DB', os.path.join(here, 'hka.db')))
        tdir = os.path.join(os.path.abspath(os.environ.get('HKA_HOST_DIR') or os.path.join(here, 'hostdata')), '.copilot_auth')
        done, failed = migrate(conn, pg, tdir)
        conn.close()
        print('diubah: %d, gagal: %s' % (done, failed or 'tidak ada'))
        return 1 if failed else 0
    else:
        print(__doc__)
    return 0


if __name__ == '__main__':
    sys.exit(_main(sys.argv[1:]))
