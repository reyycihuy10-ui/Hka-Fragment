"""Security regression P1.  Jalankan: python -m unittest test_hka_p1 -v   (sejajar hka_server.py; tanpa jaringan nyata)"""
import io, json, logging, os, socket, tempfile, time, unittest
from unittest import mock

T = tempfile.mkdtemp()
os.environ.update(HKA_DB=os.path.join(T, 'h.db'), HKA_DATA=os.path.join(T, 'd'), HKA_HOST_DIR=os.path.join(T, 'host'),
                  HKA_SECRET='test-secret', DATABASE_URL='', HKA_MFA_REQUIRED='0', HKA_ADMIN='id:1,admin@x.test,adminuser',
                  HKA_ORIGIN='*')
import hka_host as H
import hka_perm as R
import hka_server as S
from flask import Flask

app = Flask(__name__)
app.register_blueprint(S.bp)
app.add_url_rule('/boom', 'boom', lambda: (_ for _ in ()).throw(ValueError('rahasia-token-123')))
app.add_url_rule('/', 'root', S.page)


def sql(q, a=()):
    c = S._connect()
    r = c.execute(q, a).fetchall()
    c.commit()
    c.close()
    return r


def mkuser(uid, email='', ok=0, username=None):
    sql('DELETE FROM hka_users WHERE id=?', (uid,))
    sql("INSERT INTO hka_users(id,gid,email,email_ok,username) VALUES(?,?,?,?,?)", (uid, 'g%d' % uid, email, ok, username))


def mkdev(uid, dev='d1', rev=0):
    sql('DELETE FROM hka_dev WHERE uid=? AND dh=?', (uid, dev))
    sql('INSERT INTO hka_dev(uid,dh,name,ip,first,last,rev,since) VALUES(?,?,?,?,?,?,?,0)', (uid, dev, 'x', '1.1.1.1', 1, 1, rev))


def tok(uid, dev='d1'):
    return {'Authorization': 'Bearer ' + S._sign(uid, dev)}


class Base(unittest.TestCase):
    def setUp(self):
        sql('DELETE FROM hka_rl')
        sql('DELETE FROM hka_blobs')
        self.c = app.test_client()
        mkuser(1, 'a@x.test', 1)
        mkuser(2, 'b@x.test', 1)
        mkdev(1)
        mkdev(2)


class Sesi(Base):
    def test_token_di_url_ditolak(self):
        t = S._sign(1, 'd1')
        self.assertEqual(self.c.get('/hka/api/me?t=' + t).status_code, 401)
        self.assertEqual(self.c.get('/hka/api/me', headers=tok(1)).status_code, 200)

    def test_logout_mencabut_di_server_dan_replay_gagal(self):
        old = tok(1)
        self.assertEqual(self.c.get('/hka/api/me', headers=old).status_code, 200)
        time.sleep(0.01)
        self.assertEqual(self.c.post('/hka/api/logout', headers=old, json={}).status_code, 200)
        self.assertEqual(self.c.get('/hka/api/me', headers=old).status_code, 401)
        # login ulang di perangkat yang sama (rev=0 lagi) tidak menghidupkan token lama
        sql('UPDATE hka_dev SET rev=0 WHERE uid=1')
        time.sleep(0.01)
        self.assertEqual(self.c.get('/hka/api/me', headers=old).status_code, 401)
        self.assertEqual(self.c.get('/hka/api/me', headers=tok(1)).status_code, 200)

    def test_logout_semua_perangkat(self):
        mkdev(1, 'd2')
        a, b = tok(1, 'd1'), tok(1, 'd2')
        time.sleep(0.01)
        self.c.post('/hka/api/logout', headers=a, json={'all': True})
        self.assertEqual(self.c.get('/hka/api/me', headers=a).status_code, 401)
        self.assertEqual(self.c.get('/hka/api/me', headers=b).status_code, 401)
        self.assertEqual(self.c.get('/hka/api/me', headers=tok(2, 'd1')).status_code, 200)  # akun lain tak terpengaruh

    def test_token_kedaluwarsa_dan_dipalsukan(self):
        self.assertEqual(self.c.get('/hka/api/me', headers={'Authorization': 'Bearer ' + S._sign(1, 'd1', ttl=-5)}).status_code, 401)
        t = S._sign(1, 'd1')
        bad = t[:-3] + ('aaa' if not t.endswith('aaa') else 'bbb')
        self.assertEqual(self.c.get('/hka/api/me', headers={'Authorization': 'Bearer ' + bad}).status_code, 401)

    def test_perangkat_dicabut_tidak_dipakai(self):
        mkdev(1, 'd1', rev=1)
        self.assertEqual(self.c.get('/hka/api/me', headers=tok(1)).status_code, 401)


class Unduh(Base):
    def put(self, uid, path, data, total=None):
        return self.c.put('/hka/api/blob?path=%s&offset=0&total=%d' % (path, len(data) if total is None else total), data=data, headers=tok(uid))

    def test_tiket_terikat_berkas_akun_dan_perangkat(self):
        p = '/home/user/a.png'
        self.assertEqual(self.put(1, p, b'\x89PNG123').status_code, 200)
        k = self.c.post('/hka/api/dl-ticket', json={'path': p}, headers=tok(1)).json['k']
        r = self.c.get('/hka/api/blob?path=%s&k=%s' % (p, k))
        self.assertEqual((r.status_code, r.data), (200, b'\x89PNG123'))
        self.assertEqual(self.c.get('/hka/api/blob?path=/home/user/lain.png&k=' + k).status_code, 401)   # berkas lain
        self.assertEqual(self.c.post('/hka/api/dl-ticket', json={'path': p}, headers=tok(2)).status_code, 404)  # IDOR
        self.assertEqual(self.c.get('/hka/api/blob?path=%s&k=%s' % (p, S._sign(1, 'd1'))).status_code, 401)  # token sesi bukan tiket
        with mock.patch.object(S.time, 'time', return_value=time.time() + 700):
            self.assertEqual(self.c.get('/hka/api/blob?path=%s&k=%s' % (p, k)).status_code, 401)  # kedaluwarsa
        time.sleep(0.01)
        self.c.post('/hka/api/logout', headers=tok(1), json={})
        self.assertEqual(self.c.get('/hka/api/blob?path=%s&k=%s' % (p, k)).status_code, 401)  # sesi dicabut -> tiket mati

    def test_blob_user_lain_tak_terbaca(self):
        self.put(1, '/home/user/s.png', b'x')
        self.assertEqual(self.c.get('/hka/api/blob?path=/home/user/s.png', headers=tok(2)).status_code, 404)

    def test_html_tidak_dirender_di_origin_api(self):
        self.put(1, '/home/user/x.html', b'<script>alert(1)</script>')
        r = self.c.get('/hka/api/blob?path=/home/user/x.html', headers=tok(1))
        self.assertTrue(r.headers['Content-Type'].startswith('application/octet-stream'))
        self.assertIn('attachment', r.headers['Content-Disposition'])
        self.assertIn('sandbox', r.headers['Content-Security-Policy'])
        self.assertEqual(r.headers['X-Content-Type-Options'], 'nosniff')
        self.put(1, '/home/user/i.png', b'\x89PNG')
        r = self.c.get('/hka/api/blob?path=/home/user/i.png', headers=tok(1))
        self.assertEqual(r.headers['Content-Type'], 'image/png')
        self.put(1, '/home/user/v.svg', b'<svg onload=alert(1)/>')
        self.assertIn('sandbox', self.c.get('/hka/api/blob?path=/home/user/v.svg', headers=tok(1)).headers['Content-Security-Policy'])

    def test_upload_tak_bisa_lewati_kuota_atau_sparse(self):
        r = self.put(1, '/home/user/b.bin', b'x' * 50, total=1)           # deklarasi kecil, isi besar
        self.assertEqual(r.status_code, 413)
        with mock.patch.object(S, 'QUOTA', 10):
            self.assertEqual(self.put(1, '/home/user/c.bin', b'x' * 20).status_code, 413)
        r = self.c.put('/hka/api/blob?path=/home/user/d.bin&offset=5&total=10', data=b'x', headers=tok(1))
        self.assertEqual(r.status_code, 409)                              # offset tanpa potongan sebelumnya
        for bad in ('/home/user/../etc/passwd', '/etc/passwd', '/home/user/a\x00b'):
            self.assertEqual(self.put(1, bad, b'x').status_code, 400)


class CorsCsrf(Base):
    def test_wildcard_tidak_memantulkan_origin(self):
        r = self.c.get('/hka/api/config', headers={'Origin': 'https://evil.example'})
        self.assertEqual(r.headers.get('Access-Control-Allow-Origin'), '*')
        self.assertNotIn('Access-Control-Allow-Credentials', r.headers)

    def test_allowlist_dan_origin_post(self):
        with mock.patch.object(S, 'ORIGINS', ['https://a.example']):
            r = self.c.get('/hka/api/config', headers={'Origin': 'https://evil.example'})
            self.assertNotIn('Access-Control-Allow-Origin', r.headers)
            r = self.c.get('/hka/api/config', headers={'Origin': 'https://a.example'})
            self.assertEqual(r.headers['Access-Control-Allow-Origin'], 'https://a.example')
            r = self.c.post('/hka/api/logout', headers=dict(tok(1), Origin='https://evil.example'), json={})
            self.assertEqual(r.status_code, 403)
            r = self.c.post('/hka/api/logout', headers=dict(tok(2), Origin='https://a.example'), json={})
            self.assertEqual(r.status_code, 200)


class RateLimit(Base):
    EP = '/hka/api/passkey/options'

    def hit(self, n, **h):
        return [self.c.post(self.EP, json={}, headers=h).status_code for _ in range(n)]

    def test_429_retry_after_dan_tersimpan_di_db(self):
        with mock.patch.dict(S._RLU, {'hka.pkl_opts': (3, 60)}):
            codes = self.hit(5)
            r = self.c.post(self.EP, json={})
        self.assertNotIn(429, codes[:3])
        self.assertEqual(codes[3:], [429, 429])
        self.assertGreaterEqual(int(r.headers['Retry-After']), 1)
        self.assertGreaterEqual(len(sql("SELECT k FROM hka_rl WHERE k LIKE 'ip:%pkl_opts'")), 1)   # tersimpan di DB, bukan memori proses
        self.assertFalse(hasattr(S, '_tries'))

    def test_login_dikunci_setelah_gagal_berulang(self):
        codes = [self.c.post('/hka/api/login', json={'id': 'nope', 'password': 'x'}).status_code for _ in range(12)]
        self.assertEqual(codes[-1], 429)

    def test_ganti_header_ip_tidak_melewati_batas(self):
        with mock.patch.dict(os.environ, HKA_TRUST_PROXY='1'), mock.patch.dict(S._RLU, {'hka.pkl_opts': (3, 60)}):
            codes = [self.c.post(self.EP, json={}, headers={'X-Forwarded-For': '10.0.0.%d, 203.0.113.9' % i}).status_code for i in range(6)]
        self.assertEqual(codes[3:], [429, 429, 429])

    def test_per_akun_ai_settings(self):
        with mock.patch.dict(S._RLUSER, {'hka.ai_settings': (3, 60)}):
            codes = [self.c.get('/hka/api/ai-settings', headers=tok(1)).status_code for _ in range(5)]
        self.assertEqual(codes[3:], [429, 429])
        self.assertEqual(self.c.get('/hka/api/ai-settings', headers=tok(2)).status_code, 200)   # akun lain tidak ikut kena


class Ssrf(Base):
    def gai(self, *ips):
        return lambda *a, **k: [(socket.AF_INET6 if ':' in i else socket.AF_INET, 1, 6, '', (i, 443)) for i in ips]

    def test_resolver_menolak_alamat_terlarang(self):
        for bad in ('127.0.0.1', '10.1.2.3', '192.168.0.5', '169.254.169.254', '100.64.0.1', '0.0.0.0', '::1', '::ffff:127.0.0.1', 'fe80::1', '172.16.0.9'):
            with mock.patch.object(S.socket, 'getaddrinfo', self.gai(bad)):
                self.assertEqual(S._pub_ips('x.example'), [], bad)
        with mock.patch.object(S.socket, 'getaddrinfo', self.gai('93.184.216.34', '10.0.0.1')):   # satu saja terlarang = tolak semua
            self.assertEqual(S._pub_ips('x.example'), [])
        with mock.patch.object(S.socket, 'getaddrinfo', self.gai('2606:2800::1', '93.184.216.34')):
            self.assertEqual(S._pub_ips('x.example'), ['93.184.216.34', '2606:2800::1'])

    def test_endpoint_relay_menolak_url(self):
        with mock.patch.object(S.socket, 'getaddrinfo', self.gai('93.184.216.34')), mock.patch.object(S._opener, 'open') as o:
            for u in ('http://x.example/', 'https://x.example:8443/', 'https://u:p@x.example/', 'file:///etc/passwd', 'https://x.example@127.0.0.1/'):
                for ep in ('/hka/api/ai-proxy', '/hka/api/ai-job'):
                    r = self.c.post(ep, json={'url': u, 'body': '{}'}, headers=tok(1))
                    self.assertEqual(r.status_code, 400, (ep, u))
            o.assert_not_called()
        with mock.patch.object(S.socket, 'getaddrinfo', self.gai('127.0.0.1')):
            self.assertEqual(self.c.post('/hka/api/ai-proxy', json={'url': 'https://rebind.example/', 'body': '{}'}, headers=tok(1)).status_code, 400)

    def test_rebinding_koneksi_dipaku_ke_ip_tervalidasi(self):
        calls = iter([['93.184.216.34'], ['127.0.0.1']])      # DNS "berganti" pada resolusi kedua
        seen = {}
        ctx = mock.Mock()
        ctx.wrap_socket.side_effect = lambda s, server_hostname=None: seen.setdefault('sni', server_hostname) or s
        with mock.patch.object(S, '_pub_ips', side_effect=lambda h: next(calls)), \
             mock.patch.object(S.socket, 'create_connection', side_effect=lambda a, *x, **k: seen.setdefault('addr', a) and mock.Mock()):
            req = S.urllib.request.Request('https://api.openai.com/v1/models')
            h = S._PinHTTPS()
            h._context = ctx
            with mock.patch.object(h, 'do_open', side_effect=lambda cls, rq, **kw: cls('api.openai.com', timeout=5, **kw)) as d:
                conn = h.https_open(req)
            conn.connect()
        self.assertEqual(seen['addr'][0], '93.184.216.34')     # bukan 127.0.0.1 dan bukan nama host
        self.assertEqual(seen['sni'], 'api.openai.com')

    def test_redirect_tidak_diikuti(self):
        self.assertIsNone(S._NoRedir().redirect_request(None, None, 302, '', {}, 'http://169.254.169.254/'))


class Admin(Base):
    def row(self, uid):
        c = S._connect()
        r = c.execute('SELECT ' + S.COLS + ' FROM hka_users WHERE id=?', (uid,)).fetchone()
        c.close()
        return r

    def test_username_tidak_memberi_admin(self):
        mkuser(5, 'z@x.test', 1, username='adminuser')
        self.assertFalse(H.is_admin(self.row(5)))

    def test_email_hanya_bila_terverifikasi(self):
        mkuser(6, 'admin@x.test', 0)
        self.assertFalse(H.is_admin(self.row(6)))
        mkuser(7, 'admin@x.test', 1)
        self.assertTrue(H.is_admin(self.row(7)))
        self.assertTrue(H.is_admin(self.row(1)))          # id:1

    def test_endpoint_admin_ditolak_untuk_non_admin(self):
        mkuser(8, 'u@x.test', 1)
        mkdev(8)
        self.assertEqual(self.c.post('/hka/api/host/enable', json={}, headers=tok(8)).status_code, 403)
        self.assertEqual(self.c.get('/hka/api/host/ps').status_code, 401)


class AkunLinking(Base):
    def login(self, gid, email, verified):
        gu = {'localId': gid, 'email': email, 'emailVerified': verified, 'displayName': 'N'}
        with mock.patch.object(S, '_google', return_value=gu):
            return self.c.post('/hka/api/google', json={'idToken': 'x'}).json

    def test_email_tak_terverifikasi_tidak_dipakai_menyerang_akun_korban(self):
        sql('DELETE FROM hka_users')
        a = self.login('attacker-gh', 'victim@x.test', False)      # penyerang daftar dengan email korban (tanpa verifikasi)
        self.assertIsNone(sql('SELECT email FROM hka_users WHERE gid=?', ('attacker-gh',))[0][0] or None)
        v = self.login('victim-google', 'victim@x.test', True)     # korban login sah
        self.assertNotEqual(a['user']['id'], v['user']['id'])      # TIDAK tertaut ke akun penyerang

    def test_tautan_email_terverifikasi_tetap_jalan(self):
        sql('DELETE FROM hka_users')
        a = self.login('g-a', 'same@x.test', True)
        b = self.login('g-b', 'same@x.test', True)
        self.assertEqual(a['user']['id'], b['user']['id'])


class ErrorDanLog(Base):
    def test_error_internal_tidak_bocor(self):
        buf = io.StringIO()
        with mock.patch('sys.stdout', buf):
            r = self.c.get('/boom?k=rahasia-query')
        self.assertEqual(r.status_code, 500)
        self.assertNotIn('rahasia', r.get_data(True))
        self.assertNotIn('Traceback', r.get_data(True))
        self.assertIn('kode', r.json['error'])
        self.assertNotIn('rahasia', buf.getvalue())             # log server pun tanpa pesan exception / query
        r2 = self.c.get('/hka/api/tidak-ada')
        self.assertIn('error', r2.json)
        self.assertNotIn('Werkzeug', r2.get_data(True))

    def test_log_akses_menyensor_token(self):
        rec = logging.LogRecord('werkzeug', 20, '', 0, '"GET /hka/api/blob?path=/a&k=SECRETTICKET&dl=1 HTTP/1.1" 200 -', (), None)
        S._Redact().filter(rec)
        self.assertNotIn('SECRETTICKET', rec.getMessage())
        self.assertIn('path=/a', rec.getMessage())

    def test_header_keamanan(self):
        r = self.c.get('/hka/api/config')
        self.assertEqual(r.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(r.headers['Referrer-Policy'], 'no-referrer')
        self.assertIn("frame-ancestors 'none'", r.headers['Content-Security-Policy'])
        self.assertNotIn('Strict-Transport-Security', r.headers)
        r = self.c.get('/hka/api/config', headers={'X-Forwarded-Proto': 'https'})
        self.assertIn('max-age', r.headers['Strict-Transport-Security'])


class MergeSvgProxy(Base):
    def test_merge_dupes_hanya_email_terverifikasi(self):
        sql('DELETE FROM hka_users')
        sql('DELETE FROM hka_files')
        mkuser(11, 'x@x.test', 1)
        mkuser(12, 'x@x.test', 1)
        mkuser(13, 'x@x.test', 0)      # email tak terverifikasi (mis. akun penyerang) tidak boleh ikut digabung
        sql("INSERT INTO hka_files(uid,path,content,updated) VALUES(12,'/home/user/f.txt','ok',1)")
        sql("INSERT INTO hka_files(uid,path,content,updated) VALUES(13,'/home/user/evil.txt','e',1)")
        S._merge_dupes()
        self.assertEqual(sorted(r[0] for r in sql('SELECT id FROM hka_users')), [11, 13])
        self.assertEqual([r[0] for r in sql('SELECT uid FROM hka_files WHERE path=?', ('/home/user/f.txt',))], [11])
        self.assertEqual([r[0] for r in sql('SELECT uid FROM hka_files WHERE path=?', ('/home/user/evil.txt',))], [13])

    def test_svg_selalu_unduhan_dan_tersandbox(self):
        self.c.put('/hka/api/blob?path=/home/user/v.svg&offset=0&total=22', data=b'<svg onload=alert(1)/>', headers=tok(1))
        r = self.c.get('/hka/api/blob?path=/home/user/v.svg', headers=tok(1))
        self.assertTrue(r.headers['Content-Type'].startswith('image/svg+xml'))      # tetap bisa dipakai sebagai <img>
        self.assertIn('attachment', r.headers['Content-Disposition'])     # navigasi langsung = unduh, tidak dirender
        self.assertIn('sandbox', r.headers['Content-Security-Policy'])
        r.close()

    def test_tiket_zip_sekali_pakai(self):
        k = self.c.post('/hka/api/dl-ticket', json={'path': '*zip'}, headers=tok(1)).json['k']
        self.assertEqual(self.c.get('/hka/api/zip?k=' + k).status_code, 200)
        self.assertEqual(self.c.get('/hka/api/zip?k=' + k).status_code, 401)

    def test_diagnosa_proxy_sekali_saja(self):
        S._XW['done'] = False
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {'HKA_TRUST_PROXY': '0'}), mock.patch('sys.stdout', buf):
            self.c.get('/hka/api/config', headers={'X-Forwarded-For': '1.2.3.4'})
            self.c.get('/hka/api/config', headers={'X-Forwarded-For': '1.2.3.4'})
        self.assertEqual(buf.getvalue().count('HKA_TRUST_PROXY belum 1'), 1)
        S._XW['done'] = False
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {'HKA_TRUST_PROXY': '1'}), mock.patch('sys.stdout', buf):
            self.c.get('/hka/api/config')
        self.assertIn('tanpa X-Forwarded-For', buf.getvalue())
        S._XW['done'] = True

    def test_peringatan_sslmode_tanpa_membocorkan_url(self):
        buf = io.StringIO()
        with mock.patch('sys.stdout', buf):
            with mock.patch.object(S, 'URL', 'postgresql://u:SANDIRAHASIA@db.example.com/x'):
                self.assertTrue(S._pg_warn())
            with mock.patch.object(S, 'URL', 'postgresql://u:p@db.example.com/x?sslmode=require'):
                self.assertFalse(S._pg_warn())
            with mock.patch.object(S, 'URL', 'postgresql://u:p@localhost/x'):
                self.assertFalse(S._pg_warn())
        self.assertNotIn('SANDIRAHASIA', buf.getvalue())

    def test_halaman_utama_membawa_header_keamanan(self):
        r = self.c.get('/')
        self.assertEqual(r.status_code, 200)
        self.assertIn("object-src 'none'", r.headers['Content-Security-Policy'])
        self.assertEqual(r.headers['X-Content-Type-Options'], 'nosniff')
        r.close()


class ErrorAdmin(Base):
    def test_detail_internal_admin_tidak_bocor(self):
        import base64
        H._state()                      # pastikan state ada
        mkuser(1, 'a@x.test', 1)
        with mock.patch.object(H, '_state', return_value={'enabled': True}), \
             mock.patch.object(H, '_unzip', side_effect=OSError('/srv/rahasia/path')):
            r = self.c.post('/hka/api/host/upload', headers=tok(1),
                            json={'name': 'a.zip', 'extract': True, 'path': 'workspace', 'b64': base64.b64encode(b'x').decode()})
        self.assertNotIn('rahasia', r.get_data(True))
        self.assertEqual(r.status_code, 400)


class SecAudit(unittest.TestCase):
    def test_cek_konfigurasi_tanpa_bocor(self):
        import hka_secaudit as A
        A.res.clear()
        with mock.patch.dict(os.environ, {'HKA_SECRET': 'RAHASIAPENDEK', 'HKA_TRUST_PROXY': '0', 'HKA_RELAY_ALLOW_PRIVATE': '1'}):
            A.env_checks()
            A.pg_checks('postgresql://u:SANDIRAHASIA@db.example.com:1/x')
        txt = ' '.join('%s %s %s' % r for r in A.res)
        self.assertNotIn('RAHASIAPENDEK', txt)
        self.assertNotIn('SANDIRAHASIA', txt)
        gagal = {k for s, k, m in A.res if s == 'GAGAL'}
        self.assertTrue({'HKA_SECRET', 'HKA_RELAY_ALLOW_PRIVATE', 'DATABASE_URL sslmode'} <= gagal)


class Otp(Base):
    CODE = __import__('re').compile(r'[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}')

    def setUp(self):
        super().setUp()
        sql('DELETE FROM hka_otp')
        sql('DELETE FROM hka_fail')
        self.mails = []
        env = mock.patch.dict(os.environ, {'HKA_SMTP_HOST': 'smtp.test', 'HKA_SMTP_FROM': 'no-reply@x.test'})
        env.start()
        self.addCleanup(env.stop)
        m = mock.patch.object(S, '_mail_async', side_effect=lambda to, sub, body: self.mails.append((to, sub, body)))
        m.start()
        self.addCleanup(m.stop)

    def send(self, email, purpose='auth', **kw):
        return self.c.post('/hka/api/otp/send', json=dict(email=email, purpose=purpose, lang='id', **kw))

    def code(self):
        return self.CODE.search(self.mails[-1][2]).group(0)

    def verify(self, email, code, purpose='auth', **kw):
        return self.c.post('/hka/api/otp/verify', json=dict(email=email, purpose=purpose, code=code, dev='a' * 32, **kw))

    def fresh(self):
        sql('DELETE FROM hka_otp')   # lewati cooldown agar bisa kirim ulang di tes

    def test_masuk_akun_baru_dan_kode_sekali_pakai(self):
        r = self.send('Baru@X.test')
        self.assertEqual((r.status_code, r.json['wait']), (200, 45))
        self.assertEqual(self.mails[0][0], 'baru@x.test')
        c = self.code()
        r = self.verify('baru@x.test', c.lower())          # huruf kecil & tanda hubung diterima
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json['user']['emailOk'])
        row = sql("SELECT id,gid,email_ok FROM hka_users WHERE email='baru@x.test'")[0]
        self.assertTrue(row[1].startswith('em:') and row[2] == 1)
        self.assertEqual(self.c.get('/hka/api/me', headers={'Authorization': 'Bearer ' + r.json['token']}).status_code, 200)
        self.assertEqual(self.verify('baru@x.test', c).status_code, 401)            # sekali pakai

    def test_tanpa_smtp_dan_input_buruk(self):
        with mock.patch.dict(os.environ, {'HKA_SMTP_HOST': ''}):
            self.assertEqual(self.send('a@x.test').status_code, 503)
        for bad in ('', 'bukan-email', 'a b@x.test', 'a@x', 'a@x.test\nBcc: z@x.test'):
            self.assertEqual(self.send(bad).status_code, 400, bad)
        self.assertEqual(self.send('a@x.test', 'admin').status_code, 400)
        self.assertEqual(self.mails, [])

    def test_salah_5x_hangus_dan_terkunci(self):
        self.send('c@x.test')
        good = self.code()
        codes = [self.verify('c@x.test', 'AAAA-BBBB-CCC%d' % i).status_code for i in range(5)]
        self.assertEqual(codes, [401] * 5)
        self.assertEqual(self.verify('c@x.test', good).status_code, 429)           # akun/IP terkunci (DB) setelah 5 salah
        sql('DELETE FROM hka_fail')
        self.assertEqual(self.verify('c@x.test', good).status_code, 401)           # kunci dibuka: kode benar pun sudah hangus (5 percobaan)

    def test_cooldown_dan_batas_per_email(self):
        self.assertEqual(self.send('d@x.test').status_code, 200)
        r = self.send('d@x.test')
        self.assertEqual(r.status_code, 429)
        self.assertGreaterEqual(int(r.headers['Retry-After']), 1)
        self.assertEqual(len(self.mails), 1)
        for _ in range(4):
            self.fresh()
            self.assertEqual(self.send('d@x.test').status_code, 200)
        self.fresh()
        self.assertEqual(self.send('d@x.test').status_code, 429)                   # >5/jam per alamat
        self.assertEqual(len(self.mails), 5)

    def test_kode_tidak_lintas_tujuan(self):
        self.send('e@x.test', 'auth')
        c = self.code()
        self.assertEqual(self.verify('e@x.test', c, 'reset').status_code, 401)
        self.assertEqual(self.verify('f@x.test', c).status_code, 401)

    def test_akun_email_belum_terverifikasi_tidak_dimasuki(self):
        mkuser(40, 'victim@x.test', 0)                                              # data lama / akun penyerang
        self.send('victim@x.test')
        r = self.verify('victim@x.test', self.code())
        self.assertEqual(r.status_code, 200)
        uid = sql("SELECT id FROM hka_users WHERE gid LIKE 'em:%' AND email='victim@x.test'")[0][0]
        self.assertNotEqual(uid, 40)
        self.assertEqual(r.json['user']['id'], uid)

    def test_reset_tidak_membocorkan_keberadaan_akun(self):
        r = self.send('tidakada@x.test', 'reset')
        self.assertEqual((r.status_code, r.json['wait']), (200, 45))
        self.assertEqual(self.mails, [])                                            # tidak ada email terkirim
        self.assertEqual(self.verify('tidakada@x.test', 'AAAA-BBBB-CCCC', 'reset').status_code, 401)

    def test_reset_sandi_mencabut_sesi_dan_token_sekali_pakai(self):
        old = tok(1)
        self.send('a@x.test', 'reset')
        r = self.verify('a@x.test', self.code(), 'reset')
        self.assertEqual((r.status_code, r.json['mfa']), (200, False))
        rt = r.json['reset']
        weak = self.c.post('/hka/api/password/reset', json={'reset': rt, 'password': 'lemah'})
        self.assertEqual(weak.status_code, 400)                                     # token belum terpakai
        time.sleep(0.01)
        ok = self.c.post('/hka/api/password/reset', json={'reset': rt, 'password': 'Sandi-Baru1!'})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(self.c.get('/hka/api/me', headers=old).status_code, 401)   # semua sesi lama dicabut
        self.assertEqual(self.c.post('/hka/api/password/reset', json={'reset': rt, 'password': 'Sandi-Baru2!'}).status_code, 401)
        h, s = sql('SELECT pw_hash,pw_salt FROM hka_users WHERE id=1')[0]
        self.assertEqual(h, S._hash('Sandi-Baru1!', s))
        self.assertEqual(self.c.post('/hka/api/password/reset', json={'reset': 'x.y', 'password': 'Sandi-Baru1!'}).status_code, 401)

    def test_reset_wajib_2fa_tapi_pemulihan_tidak(self):
        sql('UPDATE hka_users SET totp_on=1 WHERE id=1')
        self.send('a@x.test', 'reset')
        r = self.verify('a@x.test', self.code(), 'reset')
        self.assertTrue(r.json['mfa'])
        self.assertEqual(self.c.post('/hka/api/password/reset', json={'reset': r.json['reset'], 'password': 'Sandi-Baru1!', 'mfa': '000000'}).status_code, 401)
        self.fresh()
        self.send('a@x.test', 'recover')
        r = self.verify('a@x.test', self.code(), 'recover')
        self.assertFalse(r.json['mfa'])                                             # pemulihan: 2FA tetap berlaku saat login berikutnya
        self.assertEqual(self.c.post('/hka/api/password/reset', json={'reset': r.json['reset'], 'password': 'Sandi-Baru1!'}).status_code, 200)

    def test_verifikasi_dan_ganti_email(self):
        mkuser(1, 'a@x.test', 0)
        mkdev(1)
        self.assertEqual(self.c.post('/hka/api/email/start', json={'email': 'a@x.test'}).status_code, 401)
        r = self.c.post('/hka/api/email/start', json={'email': 'a@x.test', 'lang': 'en'}, headers=tok(1))
        self.assertEqual(r.status_code, 200)
        self.assertIn('Your code', self.mails[-1][2])
        c = self.code()
        self.assertEqual(self.c.post('/hka/api/email/confirm', json={'email': 'a@x.test', 'code': 'AAAA-BBBB-CCCC'}, headers=tok(1)).status_code, 401)
        self.assertEqual(self.c.post('/hka/api/email/confirm', json={'email': 'a@x.test', 'code': c}, headers=tok(2)).status_code, 401)  # akun lain
        r = self.c.post('/hka/api/email/confirm', json={'email': 'a@x.test', 'code': c}, headers=tok(1))
        self.assertEqual((r.status_code, r.json['user']['emailOk']), (200, True))
        self.fresh()
        sql('DELETE FROM hka_rl')
        self.c.post('/hka/api/email/start', json={'email': 'ganti@x.test'}, headers=tok(1))
        r = self.c.post('/hka/api/email/confirm', json={'email': 'ganti@x.test', 'code': self.code()}, headers=tok(1))
        self.assertEqual(r.json['user']['email'], 'ganti@x.test')

    def test_email_milik_akun_terverifikasi_lain_ditolak(self):
        r = self.c.post('/hka/api/email/start', json={'email': 'b@x.test'}, headers=tok(1))   # b@x.test = akun 2 (terverifikasi)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.mails, [])


class IzinAgent(Base):
    def setUp(self):
        super().setUp()
        H._setstate(policy={})
        H._TL.agent = False

    def tearDown(self):
        H._TL.agent = False
        H._setstate(policy={})

    def test_hanya_admin_dan_validasi(self):
        mkuser(9, 'z@x.test', 1)
        mkdev(9)
        self.assertEqual(self.c.put('/hka/api/host/policy', json={'policy': {'dep': 'no'}}, headers=tok(9)).status_code, 403)
        self.assertEqual(self.c.put('/hka/api/host/policy', json={'policy': {'dep': 'no'}}).status_code, 401)
        for bad in ({'dep': 'boleh'}, {'xx': 'ok'}, {}, 'str'):
            self.assertEqual(self.c.put('/hka/api/host/policy', json={'policy': bad}, headers=tok(1)).status_code, 400, bad)
        r = self.c.put('/hka/api/host/policy', json={'policy': {'dep': 'no'}}, headers=tok(1))
        self.assertEqual((r.status_code, r.json['policy']['dep'], r.json['policy']['out']), (200, 'no', 'no'))
        r = self.c.put('/hka/api/host/policy', json={'reset': True}, headers=tok(1))
        self.assertEqual(r.json['policy']['dep'], 'ask')

    def test_server_menegakkan_blokir_untuk_agent(self):
        R.set_policy(1, {'dep': 'no', 'srv': 'no', 'del': 'no'})
        self.assertIsNone(R.deny_cmd('npm', ['i']))                                  # bukan agent: tidak terpengaruh
        H._TL.agent = True
        for c, a in (('npm', ['i']), ('pip', ['install', 'x']), ('python3', ['-m', 'pip', 'i']), ('host', ['start', 'a.py']), ('rm', ['a']), ('host', ['delete', 'a'])):
            self.assertIn('diblokir', R.deny_cmd(c, a) or '', (c, a))
        self.assertIsNone(R.deny_cmd('ls', []))
        R.set_policy(1, {'dep': 'ask'})                                              # 'ask' hanya ditegakkan client
        self.assertIsNone(R.deny_cmd('npm', ['i']))

    def test_caps_memuat_policy(self):
        with mock.patch.object(H, 'caps', return_value={}):
            r = self.c.get('/hka/api/host/caps', headers=tok(1))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json['policy']['dep'], 'ask')


class Sqli(Base):
    def test_path_berisi_sql_tidak_mengubah_query(self):
        for p in ("/home/user/a'; DROP TABLE hka_files;--", "/home/user/%", "/home/user/_"):
            self.c.put('/hka/api/files', json={'files': {p: 'x'}}, headers=tok(1))
            self.c.delete('/hka/api/blob?path=' + p, headers=tok(1))
        self.assertGreaterEqual(len(sql("SELECT name FROM sqlite_master WHERE name='hka_files'")), 1)
        self.c.put('/hka/api/files', json={'files': {'/home/user/keep.txt': 'k'}}, headers=tok(2))
        self.c.delete('/hka/api/blob?path=/home/user/%25', headers=tok(1))           # LIKE wildcard tak menghapus milik akun lain / sibling
        self.assertEqual(self.c.get('/hka/api/files', headers=tok(2)).json['files'].get('/home/user/keep.txt'), 'k')


if __name__ == '__main__':
    unittest.main()
