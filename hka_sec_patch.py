# Patch keamanan HKA: 2FA TOTP, recovery codes, passkey, rate limit, device verification, deteksi login mencurigakan
import sys, os, re, py_compile, tempfile, subprocess, shutil, hashlib
A = [a for a in sys.argv[1:] if not a.startswith('--')]
D = A[0] if A else '.'
B = os.path.join(D, '.bak_sec')
if '--rollback' in sys.argv:
    for n in os.listdir(B):
        shutil.copy2(os.path.join(B, n), os.path.join(D, n))
    print('ROLLBACK OK')
    sys.exit(0)
P, J = os.path.join(D, 'hka_server.py'), os.path.join(D, 'hka-app.js')
ps, js = open(P, encoding='utf-8').read(), open(J, encoding='utf-8').read()
if 'KEAMANAN: 2FA TOTP' in ps or 'KEAMANAN: 2FA, passkey' in js:
    sys.exit('Sudah dipatch. Batal.')
PYBLOCK = r"""# ===== KEAMANAN: 2FA TOTP, kode pemulihan, passkey, batas login, verifikasi perangkat, deteksi login mencurigakan =====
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
    db().commit()
    _log(uid, dh, how, 1, risk, ', '.join(why))
    _okk(ak)
    out = {'token': _sign(uid, dh, 86400 if risk >= 3 else None), 'user': _pub(u)}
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
"""
JSBLOCK = r"""/* ===== KEAMANAN: 2FA, passkey, perangkat ===== */
const devId=()=>{let d='';try{d=localStorage.getItem('hka_dev')||''}catch(e){}if(!/^[0-9a-f]{32}$/.test(d)){d=[...crypto.getRandomValues(new Uint8Array(16))].map(b=>b.toString(16).padStart(2,'0')).join('');try{localStorage.setItem('hka_dev',d)}catch(e){}}return d};
const bf=s=>Uint8Array.from(atob(s.replace(/-/g,'+').replace(/_/g,'/')),c=>c.charCodeAt(0)),fb=b=>btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
const hE=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
if(!$('#hsCss')){const st=document.createElement('style');st.id='hsCss';st.textContent='#hs{position:fixed;inset:0;z-index:99;background:rgba(0,0,0,.5);display:flex;align-items:center;justify-content:center;padding:14px}.hsb{background:var(--card);color:var(--t1);border-radius:14px;padding:18px;width:min(100%,440px);max-height:92vh;overflow:auto;font:14px/1.5 var(--ui)}.hsb h2{margin:0 0 8px;font-size:17px}.hsb h3{margin:16px 0 6px;font-size:14px}.hsb .f{width:100%;margin:6px 0}.hsb .btn{margin:4px 4px 4px 0}.hsr{display:flex;gap:8px;align-items:center;justify-content:space-between;padding:6px 0;border-bottom:1px solid var(--hl);font-size:12.5px}.hsr b{font-weight:600}.hsw{color:var(--er)}.hsk{font-family:var(--mono);font-size:13px;word-break:break-all;background:var(--tray);padding:8px;border-radius:8px;margin:6px 0}';document.head.appendChild(st)}
function hsBox(h){let o=$('#hs');if(!o){o=document.createElement('div');o.id='hs';o.setAttribute('role','dialog');o.setAttribute('aria-modal','true');document.body.appendChild(o)}o.innerHTML='<div class="hsb">'+h+'</div>';return o}
const hsX=()=>{const o=$('#hs');o&&o.remove()};
function mfa2(j){return new Promise((ok,no)=>{const o=hsBox('<h2>Verifikasi 2 langkah</h2><p class="cap">Masukkan kode 6 digit dari aplikasi authenticator, atau satu kode pemulihan.</p><input id="hsK" class="f" inputmode="text" autocomplete="one-time-code" autocapitalize="off" spellcheck="false" placeholder="123456"><p class="err hsw" id="hsE" hidden></p><button class="btn pri" id="hsG" style="width:100%">Verifikasi</button><button class="lk" id="hsN">Batal</button>');const k=$('#hsK'),e=$('#hsE');setTimeout(()=>k.focus(),50);const go=async()=>{e.hidden=true;$('#hsG').disabled=true;try{const r=await api('POST','/login/2fa',{mfa:j.mfa,code:k.value});hsX();ok(r)}catch(x){e.textContent=x.message==='no'?'Server belum terhubung':x.message;e.hidden=false;$('#hsG').disabled=false;k.select()}};$('#hsG').onclick=go;k.onkeydown=ev=>{if(ev.key==='Enter')go()};$('#hsN').onclick=()=>{hsX();no(Error('Masuk dibatalkan'))}})}
AUTH.passkey=async()=>{if(!window.PublicKeyCredential)throw Error('Perangkat ini belum mendukung passkey');const o=await api('POST','/passkey/options',{});let c;try{c=await navigator.credentials.get({publicKey:{challenge:new TextEncoder().encode(o.ch),rpId:o.rp,userVerification:'required',timeout:60000}})}catch(e){throw Error('Passkey dibatalkan')}const r=c.response;return fin(await api('POST','/passkey/login',{dev:devId(),cred:{id:c.id,response:{clientDataJSON:fb(r.clientDataJSON),authenticatorData:fb(r.authenticatorData),signature:fb(r.signature)}}}))};
async function pkAdd(code,name){const o=await api('POST','/security/passkey/add',{code});let c;try{c=await navigator.credentials.create({publicKey:{challenge:new TextEncoder().encode(o.ch),rp:o.rp,user:{id:bf(o.user.id),name:o.user.name,displayName:o.user.displayName},pubKeyCredParams:[{type:'public-key',alg:-7}],authenticatorSelection:{residentKey:'required',requireResidentKey:true,userVerification:'required'},excludeCredentials:o.ex.map(x=>({type:'public-key',id:bf(x)})),attestation:'none',timeout:60000}})}catch(e){throw Error('Passkey dibatalkan')}const r=c.response;return api('POST','/security/passkey/save',{name,cred:{id:c.id,response:{clientDataJSON:fb(r.clientDataJSON),attestationObject:fb(r.attestationObject)}}})}
const hsT=t=>new Date(t*1000).toLocaleString('id-ID',{dateStyle:'short',timeStyle:'short'});
async function secOpen(force){if(!AUTH.user){toast('Masuk dulu');return}let s;try{s=await api('GET','/security')}catch(x){toast(x.message);return}
const codeFld='<input id="hsC" class="f" inputmode="numeric" autocomplete="one-time-code" placeholder="Kode 2FA untuk konfirmasi aksi">';
const cd=()=>$('#hsC')?$('#hsC').value:'';const msg=(t,bad)=>{const e=$('#hsE');e.textContent=t;e.hidden=!t;e.className='err'+(bad?' hsw':'')};
const run=async(fn)=>{msg('');try{await fn()}catch(x){msg(x.message==='no'?'Server belum terhubung':x.message,1)}};
const codesView=(cs)=>{hsBox('<h2>Simpan kode pemulihan</h2><p class="cap">Tiap kode hanya sekali pakai. Ini satu-satunya kali ditampilkan. Simpan di tempat aman.</p><div class="hsk">'+cs.map(hE).join('<br>')+'</div><button class="btn" id="hsCp">Salin</button><button class="btn pri" id="hsOk" style="width:100%">Sudah saya simpan</button>');$('#hsCp').onclick=()=>sxCp(cs.join('\n'),'Kode disalin');$('#hsOk').onclick=()=>{hsX();secOpen()}};
const setup=async()=>{const p=await api('POST','/security/totp/start',{code:cd()});hsBox('<h2>Aktifkan 2FA</h2><p class="cap">1. Buka aplikasi authenticator (Google Authenticator, Aegis, 2FAS, dll).<br>2. Tambah akun lewat tautan di bawah, atau ketik kuncinya manual.</p><p><a class="btn" href="'+hE(p.uri)+'" style="display:inline-block">Buka di aplikasi authenticator</a></p><div class="hsk">'+hE(p.secret.replace(/(.{4})/g,'$1 ').trim())+'</div><input id="hsK" class="f" inputmode="numeric" autocomplete="one-time-code" placeholder="Kode 6 digit dari aplikasi"><p class="err hsw" id="hsE" hidden></p><button class="btn pri" id="hsG" style="width:100%">Aktifkan</button>'+(force?'':'<button class="lk" id="hsN">Batal</button>'));
$('#hsG').onclick=()=>run(async()=>{const r=await api('POST','/security/totp/confirm',{pend:p.pend,code:$('#hsK').value,dev:devId()});setT(r.token);AUTH.user=r.user;acct();try{await pull()}catch(e){}codesView(r.codes)});if(!force)$('#hsN').onclick=()=>{hsX();secOpen()}};
const L=(a,f)=>a.map(f).join('')||'<p class="cap">Belum ada.</p>';
hsBox('<h2>Keamanan akun</h2><p class="err hsw" id="hsE" hidden></p><h3>Verifikasi 2 langkah (2FA)</h3><p class="cap">'+(s.mfa?'Aktif. Sisa kode pemulihan: <b>'+s.codes+'</b>':'<b class="hsw">Belum aktif.</b>'+(s.req?' Wajib untuk semua akun.':''))+'</p>'+(s.mfa?codeFld:'')+'<button class="btn pri" id="hsSet">'+(s.mfa?'Ganti authenticator':'Aktifkan 2FA')+'</button>'+(s.mfa?'<button class="btn" id="hsRc">Buat ulang kode pemulihan</button>':'')+
(s.mfa?'<h3>Passkey</h3>'+(s.pkOk?'':'<p class="cap hsw">Server belum punya paket cryptography. Passkey nonaktif.</p>')+L(s.pk,p=>'<div class="hsr"><span><b>'+hE(p.name)+'</b><br>'+(p.last?'dipakai '+hsT(p.last):'belum dipakai')+'</span><button class="btn" data-pd="'+hE(p.id)+'">Hapus</button></div>')+(s.pkOk?'<button class="btn" id="hsPk">Tambah passkey</button>':'')+
'<h3>Perangkat</h3>'+L(s.dev,v=>'<div class="hsr"><span><b>'+hE(v.name)+(v.cur?' (ini)':'')+'</b>'+(v.rev?' · dicabut':'')+'<br>'+hE(v.ip)+' · '+hsT(v.last)+'</span>'+(v.cur||v.rev?'':'<button class="btn" data-dv="'+hE(v.id)+'">Cabut</button>')+'</div>')+'<button class="btn" id="hsAll">Keluarkan semua perangkat lain</button>':'')+
'<h3>Riwayat login</h3>'+L(s.log,l=>'<div class="hsr"><span class="'+(l.risk>=3||!l.ok?'hsw':'')+'"><b>'+(l.ok?'Berhasil':'Gagal')+' · '+hE(l.how)+'</b>'+(l.why?' · '+hE(l.why):'')+'<br>'+hE(l.ua)+' · '+hE(l.ip)+' · '+hsT(l.ts)+'</span></div>')+(force?'<button class="lk" id="hsOut">Keluar</button>':'<button class="btn" id="hsCl" style="width:100%;margin-top:12px">Tutup</button>'));
if(force&&!s.mfa){}$('#hsSet').onclick=()=>run(setup);const rc=$('#hsRc');if(rc)rc.onclick=()=>run(async()=>codesView((await api('POST','/security/recovery',{code:cd()})).codes));
const pk=$('#hsPk');if(pk)pk.onclick=()=>run(async()=>{await pkAdd(cd(),prompt('Nama passkey','Passkey')||'Passkey');hsX();secOpen()});
document.querySelectorAll('[data-pd]').forEach(b=>b.onclick=()=>run(async()=>{await api('POST','/security/passkey/delete',{id:b.dataset.pd,code:cd()});hsX();secOpen()}));
document.querySelectorAll('[data-dv]').forEach(b=>b.onclick=()=>run(async()=>{await api('POST','/security/device/revoke',{id:b.dataset.dv,code:cd()});hsX();secOpen()}));
const al=$('#hsAll');if(al)al.onclick=()=>run(async()=>{await api('POST','/security/device/revoke',{id:'all',code:cd()});hsX();secOpen()});
const cl=$('#hsCl');if(cl)cl.onclick=hsX;const ot=$('#hsOut');if(ot)ot.onclick=()=>AUTH.signOut().then(()=>location.reload());
if(force&&!s.mfa)$('#hsSet').click()}
window.secGate=function(){const u=AUTH.user;if(!u||u.mfa||!u.mfaReq||$('#hs'))return;const p=$('#pwg');if(p&&!p.hidden){setTimeout(window.secGate,1200);return}secOpen(true)};
window.HKA.security=secOpen;
{const p=$('#pfP'),a=$('#as'),n=$('#sNmIn'),bt='<button class="btn" type="button" data-sec style="width:100%;margin:0 0 10px">Keamanan akun (2FA, passkey)</button>';if(p&&p.closest('.fld'))p.closest('.fld').insertAdjacentHTML('afterend',bt);if(n&&n.closest('.fld'))n.closest('.fld').insertAdjacentHTML('afterend',bt);document.querySelectorAll('[data-sec]').forEach(b=>b.onclick=()=>secOpen());if(a)a.insertAdjacentHTML('afterend','<button class="btn" id="asPk" type="button" style="width:100%;margin-top:8px">Masuk dengan Passkey</button>');const k=$('#asPk');if(k)k.onclick=()=>doAuth(()=>AUTH.passkey())}
/* ===== /KEAMANAN ===== */
"""
def sub(s, old, new, n='?'):
    if s.count(old) != 1:
        sys.exit('GAGAL: anchor tidak unik/ketemu (%d): %s' % (s.count(old), old[:70]))
    return s.replace(old, new)
ps = sub(ps, "from flask import Blueprint, Flask, Response, g, jsonify, request, send_file", "from flask import Blueprint, Flask, Response, abort, g, jsonify, make_response, request, send_file")
ps = sub(ps, "    cur.execute('CREATE TABLE IF NOT EXISTS hka_links(gid TEXT PRIMARY KEY, uid INTEGER)')\n",
"""    cur.execute('CREATE TABLE IF NOT EXISTS hka_links(gid TEXT PRIMARY KEY, uid INTEGER)')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_pk(cid TEXT PRIMARY KEY, uid INTEGER, pub TEXT, ctr BIGINT, rp TEXT, name TEXT, created BIGINT, last BIGINT)')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_dev(uid INTEGER, dh TEXT, name TEXT, ip TEXT, first BIGINT, last BIGINT, rev INTEGER DEFAULT 0, PRIMARY KEY(uid,dh))')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_log(uid INTEGER, ts BIGINT, ip TEXT, net TEXT, ua TEXT, dh TEXT, how TEXT, ok INTEGER, risk INTEGER, why TEXT)')
    cur.execute('CREATE INDEX IF NOT EXISTS hka_log_u ON hka_log(uid,ts)')
    cur.execute('CREATE TABLE IF NOT EXISTS hka_fail(k TEXT PRIMARY KEY, n INTEGER, ts BIGINT, until BIGINT)')
""")
ps = sub(ps, "'photo_c INTEGER', 'sol_used INTEGER DEFAULT 0'):", "'photo_c INTEGER', 'sol_used INTEGER DEFAULT 0', 'totp_sec TEXT', 'totp_on INTEGER DEFAULT 0', 'totp_last BIGINT DEFAULT 0', 'rc TEXT', 'tmin BIGINT DEFAULT 0'):")
ps = sub(ps, "COLS = 'id,email,name,username,photo,pw_hash'", "COLS = 'id,email,name,username,photo,pw_hash,totp_on,tmin'")
ps = sub(ps, "def _sign(uid):\n    body = base64.urlsafe_b64encode(json.dumps({'u': uid, 'e': int(time.time()) + TOKEN_TTL}).encode())",
            "def _sign(uid, dev='', ttl=None):\n    body = base64.urlsafe_b64encode(json.dumps({'u': uid, 'e': int(time.time()) + (ttl or TOKEN_TTL_S), 'd': dev, 'i': int(time.time() * 1000)}).encode())")
ps = sub(ps, "        return d['u'] if d['e'] > time.time() else None", "        g.tk = d\n        return d['u'] if d['e'] > time.time() else None")
ps = sub(ps, "def _user():\n", "def _user(pending=False):\n")
ps = sub(ps, "        return None\n    return q('SELECT ' + COLS + ' FROM hka_users WHERE id=?', (uid,)).fetchone()\n\n\ndef _pub(u):",
            "        return None\n    u = q('SELECT ' + COLS + ' FROM hka_users WHERE id=?', (uid,)).fetchone()\n    return _sec_gate(u, pending) if u else None\n\n\ndef _pub(u):")
ps = sub(ps, "'hasPw': bool(u['pw_hash'])}", "'hasPw': bool(u['pw_hash']), 'mfa': bool(u['totp_on']), 'mfaReq': MFA_REQ}")
ps = sub(ps, "    return jsonify(token=_sign(u['id']), user=dict(_pub(u), isNew=not existed))", "    return _issue(u, 'sosial', d.get('dev'), isNew=not existed)")
ps = sub(ps, "'n': secrets.token_hex(8)}), 'prompt': 'none'})", "'n': secrets.token_hex(8), 'dv': request.args.get('dv', '')[:64]}), 'prompt': 'none'})")
ps = sub(ps, "    return _dc_page(o, token=_sign(u['id']), user=dict(_pub(u), isNew=isnew))", "    return _dc_page(o, **_issue(u, 'discord', st.get('dv', ''), raw=True, isNew=isnew))")
i = ps.index("@bp.post('/api/login')\ndef login():")
j = ps.index("@bp.post('/api/profile')")
ps = ps[:i] + """@bp.post('/api/login')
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


""" + ps[j:]
ps = sub(ps, "def profile():\n    u = _user()\n", "def profile():\n    u = _user(True)\n")
ps = sub(ps, "def me():\n    u = _user()\n", "def me():\n    u = _user(True)\n")
ps = sub(ps, "    pw = d.get('password')\n    if pw:\n        pw = str(pw)\n",
"""    pw = d.get('password')
    if pw and u['pw_hash'] and u['totp_on'] and not _stepup(u, d.get('code')):
        return err('Masukkan kode 2FA untuk mengganti kata sandi', 403)
    if pw:
        pw = str(pw)
""")
ps = sub(ps, "def create_app():\n", PYBLOCK + "def create_app():\n")
js = sub(js, "const fin=async j=>{setT(j.token);AUTH.user=j.user;try{await pull()}catch(e){toast('Gagal memuat berkas akun')}return j.user};",
 "const fin=async j=>{if(j.mfa)j=await mfa2(j);setT(j.token);AUTH.user=j.user;try{await pull()}catch(e){toast('Gagal memuat berkas akun')}if(j.alert)setTimeout(()=>toast(j.alert),600);return j.user};")
js = sub(js, "AUTH.login=async(i,p)=>fin(await api('POST','/login',{id:i,password:p}));", "AUTH.login=async(i,p)=>fin(await api('POST','/login',{id:i,password:p,dev:devId()}));")
js = sub(js, "return fin(await api('POST','/google',{idToken:await r.user.getIdToken()}))}", "return fin(await api('POST','/google',{idToken:await r.user.getIdToken(),dev:devId()}))}")
js = sub(js, "'/discord/start?o='+encodeURIComponent(location.origin),", "'/discord/start?o='+encodeURIComponent(location.origin)+'&dv='+devId(),")
js = sub(js, "fin({token:d.token,user:d.user})", "fin(d)")
js = sub(js, "window.pwGate=pwGate;", "window.pwGate=function(){pwGate();setTimeout(()=>window.secGate&&window.secGate(),0)};")
js = sub(js, "AUTH.signOut=async()=>{try{flush();await push()}catch(e){}", JSBLOCK + "AUTH.signOut=async()=>{try{flush();await push()}catch(e){}")
H = os.path.join(D, 'HkaFragment.html')
hs = None
if os.path.exists(H):
    hs = sub(open(H, encoding='utf-8').read(), '/hka-app.js?v=1797000001', '/hka-app.js?v=1797000002')
t = tempfile.mkdtemp()
tp = os.path.join(t, 'hka_server.py')
open(tp, 'w', encoding='utf-8').write(ps)
try:
    py_compile.compile(tp, doraise=True)
except Exception as e:
    sys.exit('GAGAL kompilasi Python: %s' % e)
if shutil.which('node'):
    tj = os.path.join(t, 'a.js')
    open(tj, 'w', encoding='utf-8').write(js)
    if subprocess.call(['node', '--check', tj]) != 0:
        sys.exit('GAGAL sintaks JS')
os.makedirs(B, exist_ok=True)
for f in (P, J) + ((H,) if hs else ()):
    shutil.copy2(f, os.path.join(B, os.path.basename(f)))
if hs:
    open(H, 'w', encoding='utf-8').write(hs)
open(P, 'w', encoding='utf-8').write(ps)
open(J, 'w', encoding='utf-8').write(js)
for f in (P, J) + ((H,) if hs else ()):
    print(hashlib.md5(open(f, 'rb').read()).hexdigest(), os.path.basename(f))
print('PATCH OK. Backup di .bak_sec. Rollback: python3 hka_sec_patch.py . --rollback')
