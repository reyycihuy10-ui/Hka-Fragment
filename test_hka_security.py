"""Jalankan: python -m unittest test_hka_security -v   (taruh sejajar hka_server.py)"""
import base64, json, os, shutil, subprocess, tempfile, threading, unittest
from unittest import mock

T = tempfile.mkdtemp()
K1 = 'k1:' + base64.urlsafe_b64encode(b'1' * 32).decode()
K2 = 'k2:' + base64.urlsafe_b64encode(b'2' * 32).decode()
os.environ.update(HKA_DB=os.path.join(T, 'h.db'), HKA_DATA=os.path.join(T, 'd'), HKA_HOST_DIR=os.path.join(T, 'host'),
                  HKA_SECRET='test-secret', HKA_ENC_KEYS=K1, DATABASE_URL='', HKA_ADMIN='id:1')

import hka_crypto as C
import hka_host as H
import hka_perm as R
import hka_pty as P
import hka_server as S
from flask import Flask

KEY = 'sk-test-1234567890abcdWXYZ'
app = Flask(__name__)
app.register_blueprint(S.bp)


def sql(q, a=()):
    c = S._connect()
    r = c.execute(q, a).fetchall()
    c.commit()
    c.close()
    return r


class Sandbox(unittest.TestCase):
    def setUp(self):
        H._ISO.clear()
        self.addCleanup(H._ISO.clear)

    def test_tanpa_bwrap_tidak_ada_proses(self):
        os.makedirs(H._safe(1, 'workspace'), exist_ok=True)
        with mock.patch.object(H.shutil, 'which', return_value=None), mock.patch.object(H.subprocess, 'Popen') as p:
            self.assertRaises(H.SandboxError, H._fg, 1, 'workspace', ['python3', '-c', '1'])
            open(os.path.join(H._safe(1, 'workspace'), 'a.py'), 'w').close()
            self.assertRaises(H.SandboxError, H._spawn, 1, 'x', {'cmd': ['python', 'a.py'], 'cwd': 'workspace'})
            p.assert_not_called()

    def test_uji_bwrap_gagal_tetap_tertutup(self):
        with mock.patch.object(H.shutil, 'which', return_value='/usr/bin/bwrap'), \
             mock.patch.object(H.subprocess, 'run', return_value=mock.Mock(returncode=1, stdout=b'')):
            self.assertEqual(H._iso(), 'none')
            self.assertRaises(H.SandboxError, H._wrap, ['x'], T, {'PATH': '/bin'})

    def test_argumen_sandbox(self):
        H._ISO.update(m='bwrap', size=True)
        root = H._root(1)
        a, env = H._wrap(['python3'], root, {'PATH': '/bin'}, False, root, die=True, cpu=35)
        for f in ('--unshare-net', '--unshare-pid', '--clearenv', '--cap-drop', '--die-with-parent', '--size'):
            self.assertIn(f, a)
        self.assertNotIn('--new-session', a)
        self.assertEqual(env, {'PATH': '/bin'})
        i = a.index(os.path.join(root, '.hka'))
        self.assertEqual(a[i - 1], '--tmpfs')
        j = a.index('/bin/sh')
        r = subprocess.run(a[j:-1] + ['echo', 'ok'], capture_output=True, text=True)
        self.assertEqual((r.stdout, r.stderr), ('ok\n', ''))

    def test_agent_tanpa_network_dan_tanpa_ubah_hosting(self):
        H._ISO.update(m='bwrap', size=False)
        seen = []
        H._TL.agent, H._TL.netok = True, False
        try:
            with mock.patch.object(H.subprocess, 'Popen', side_effect=lambda a, **k: seen.append(a) or (_ for _ in ()).throw(OSError('stop'))):
                H._fg(1, 'workspace', ['python3'])
            self.assertIn('--unshare-net', seen[0])
            self.assertRaises(ValueError, H.exec_line, 1, '', 'host start a.py', {'username': 'a', 'email': 'a@x', 'id': 1})
        finally:
            H._TL.agent = False

    def test_members_mencakup_sesi_baru(self):
        p = subprocess.Popen(['/bin/sh', '-c', 'setsid sleep 3 & sleep 3'], start_new_session=True)
        try:
            import time
            time.sleep(0.5)
            self.assertGreaterEqual(len(H._members(p.pid)), 3)
        finally:
            for x in H._members(p.pid):
                os.kill(x['pid'], 9)
            p.wait()


class PtyDanPerm(unittest.TestCase):
    def setUp(self):
        H._ISO.clear()
        self.addCleanup(H._ISO.clear)

    def test_pty_tanpa_bwrap_tertutup_walau_env_unsafe(self):
        H._ISO['m'] = 'none'
        with mock.patch.dict(os.environ, HKA_TERM_UNSAFE='1'), mock.patch.object(P.subprocess, 'Popen') as p:
            self.assertFalse(P.state()['ok'])
            self.assertRaises(H.SandboxError, P._spawn, 1, '', 80, 24)
            p.assert_not_called()

    def test_pty_tidak_mati_bersama_thread_request(self):
        H._ISO.update(m='bwrap', size=False)
        self.assertNotIn('--die-with-parent', H._wrap(['sh'], T, {'PATH': '/bin'}, True, tty=True)[0])

    def test_cabut_paket_mencakup_python_m_pip(self):
        with mock.patch.object(R, '_revoked', return_value={'packages': True}):
            self.assertTrue(R.deny_cmd('python3', ['-u', '-m', 'pip', 'install', 'x']))
            self.assertIsNone(R.deny_cmd('python3', ['-m', 'http.server']))

    def test_modul_perm_hilang_tetap_menolak(self):
        import sys
        with mock.patch.dict(sys.modules, {'hka_perm': None}), mock.patch.object(H, '_state', return_value={'perms_off': {'terminal': True}}):
            self.assertTrue(H._pdeny('terminal'))
            self.assertIsNone(H._pdeny('git'))


class Keys(unittest.TestCase):
    def setUp(self):
        os.environ['HKA_ENC_KEYS'] = K1
        sql('DELETE FROM hka_users')
        sql("INSERT INTO hka_users(id,gid,email) VALUES(1,'g1','a@x.test')")
        self.c = app.test_client()
        p = mock.patch.object(S, '_user', return_value={'id': 1})
        p.start()
        self.addCleanup(p.stop)

    def put(self, data, ts=2):
        return self.c.put('/hka/api/ai-settings', json={'data': data, 'ts': ts})

    def raw(self):
        return sql('SELECT ai_set FROM hka_users WHERE id=1')[0][0]

    def test_terenkripsi_dan_tersamar(self):
        r = self.put({'c': {'openai': {'key': KEY}}, 'ws': {'k': {'tavily': {'key': 'tvly-secret-999999'}}}})
        g = self.c.get('/hka/api/ai-settings')
        for t in (self.raw(), r.get_data(True), g.get_data(True)):
            self.assertNotIn(KEY, t)
            self.assertNotIn('tvly-secret-999999', t)
        self.assertIn('enc:v1:k1:', self.raw())
        self.assertEqual(g.json['data']['c']['openai']['key'], 'hkaref:c.openai:sk-t~WXYZ')
        before = self.raw()
        self.put(g.json['data'], 3)             # simpan ulang referensi: ciphertext tidak berubah
        self.assertEqual(self.raw(), before)
        self.put({'c': {'openai': {}}}, 4)      # hapus
        self.assertNotIn('enc:', self.raw())

    def test_resolve_terikat_host_dan_uid(self):
        self.put({'c': {'openai': {'key': KEY}}, 'ws': {'k': {'serpapi': {'key': 'serp-key-123456'}}}})
        st = json.loads(self.raw())
        h = {'authorization': 'Bearer hkaref:c.openai:sk-t~WXYZ'}
        self.assertEqual(C.resolve(1, st, 'https://api.openai.com/v1/chat', h)[1]['authorization'], 'Bearer ' + KEY)
        u = C.resolve(1, st, 'https://serpapi.com/search?api_key=hkaref%3Aws.serpapi%3Aserp~3456&q=a', {})[0]
        self.assertIn('api_key=serp-key-123456', u)
        for url in ('https://evil.example/v1', 'http://api.openai.com/v1', 'https://api.openai.com.evil.example/'):
            self.assertRaises(C.CryptoError, C.resolve, 1, st, url, h)
        self.assertRaises(C.CryptoError, C.resolve, 2, st, 'https://api.openai.com/v1', h)
        with mock.patch.object(S, '_pubhost', return_value=True), mock.patch.object(S._opener, 'open') as o:
            r = self.c.post('/hka/api/ai-proxy', json={'url': 'https://evil.example/', 'headers': h})
            self.assertEqual(r.status_code, 400)
            o.assert_not_called()

    def test_error_provider_disensor(self):
        self.put({'c': {'openai': {'key': KEY}}})
        import io, urllib.error
        e = urllib.error.HTTPError('u', 401, 'no', {'Content-Type': 'application/json'}, io.BytesIO(('bad key ' + KEY).encode()))
        with mock.patch.object(S, '_pubhost', return_value=True), mock.patch.object(S._opener, 'open', side_effect=e):
            r = self.c.post('/hka/api/ai-proxy', json={'url': 'https://api.openai.com/v1/models', 'method': 'GET',
                                                       'headers': {'authorization': 'Bearer hkaref:c.openai:x'}})
        self.assertEqual(r.status_code, 401)
        self.assertNotIn(KEY, r.get_data(True))

    def test_tanpa_kunci_fail_closed(self):
        os.environ['HKA_ENC_KEYS'] = ''
        r = self.put({'c': {'openai': {'key': KEY, 'model': 'm'}}})
        self.assertEqual(r.json['skipped'], ['c.openai'])
        self.assertNotIn(KEY, self.raw())
        self.assertIn('"model":"m"', self.raw())

    def test_migrasi_dan_rotasi(self):
        legacy = json.dumps({'c': {'openai': {'key': KEY}, 'other': {'base': 'http://10.0.0.1', 'key': 'local-key-123456'}}, 'persona': 'x'})
        sql('UPDATE hka_users SET ai_set=? WHERE id=1', (legacy,))
        os.environ['HKA_ENC_KEYS'] = ''
        self.put(json.loads(legacy))            # tanpa kunci: data lama tetap utuh
        self.assertIn(KEY, self.raw())
        os.environ['HKA_ENC_KEYS'] = K1
        c = S._connect()
        self.assertEqual(C.migrate(c, False), (1, []))
        self.assertEqual(C.migrate(c, False), (0, []))
        self.assertNotIn(KEY, self.raw())
        self.assertNotIn('local-key-123456', self.raw())
        os.environ['HKA_ENC_KEYS'] = K2 + ',' + K1
        self.assertEqual(C.migrate(c, False), (1, []))
        self.assertNotIn(':k1:', self.raw())
        os.environ['HKA_ENC_KEYS'] = K2
        d = json.loads(self.raw())
        self.assertEqual(C._plain(1, 'c.openai', d['c']['openai'])[0], KEY)
        self.assertEqual(C._plain(1, 'c.other', d['c']['other'])[0], 'local-key-123456')
        self.assertEqual(d['persona'], 'x')
        os.environ['HKA_ENC_KEYS'] = K1         # kunci salah: tidak menimpa apa pun
        before = self.raw()
        self.assertEqual(C.migrate(c, False), (0, [1]))
        self.assertEqual(self.raw(), before)
        c.close()

    def test_rebind_saat_akun_digabung(self):
        self.put({'c': {'openai': {'key': KEY}}})
        d = json.loads(C.rebind(1, 7, self.raw()))
        self.assertEqual(C._plain(7, 'c.openai', d['c']['openai'])[0], KEY)


if __name__ == '__main__':
    unittest.main()
