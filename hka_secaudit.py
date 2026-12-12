"""Cek konfigurasi keamanan HKA di server (hanya baca, tidak mengubah apa pun).
Jalankan di server produksi:  python hka_secaudit.py
Keluar kode 1 bila ada temuan [GAGAL]. Tidak mencetak nilai rahasia."""
import os
import stat
import sys
import urllib.parse

E = os.environ.get
HERE = os.path.dirname(os.path.abspath(__file__))
res = []


def add(s, k, msg):
    res.append((s, k, msg))


def env_checks():
    sec = E('HKA_SECRET', '')
    add('OK' if len(sec) >= 32 else 'GAGAL', 'HKA_SECRET', 'panjang %d (minimal 32 karakter acak)' % len(sec))
    add('OK' if E('HKA_TRUST_PROXY') == '1' else 'PERINGATAN', 'HKA_TRUST_PROXY',
        'aktif' if E('HKA_TRUST_PROXY') == '1' else 'belum 1: di balik proxy semua pengguna berbagi satu bucket rate limit')
    og = E('HKA_ORIGIN', '*')
    add('OK' if og.strip() != '*' else 'PERINGATAN', 'HKA_ORIGIN', 'allowlist' if og.strip() != '*' else 'masih "*": isi asal yang benar-benar dipakai')
    add('OK' if E('HKA_MFA_REQUIRED', '1') != '0' else 'PERINGATAN', 'HKA_MFA_REQUIRED', '2FA wajib' if E('HKA_MFA_REQUIRED', '1') != '0' else '2FA tidak wajib')
    add('OK' if (E('HKA_ENC_KEYS') or E('HKA_ENC_KEY_FILE')) else 'PERINGATAN', 'HKA_ENC_KEYS', 'kunci enkripsi API key terisi' if (E('HKA_ENC_KEYS') or E('HKA_ENC_KEY_FILE')) else 'kosong: API key baru tidak disimpan (fail closed)')
    add('OK' if E('HKA_RELAY_ALLOW_PRIVATE') != '1' else 'GAGAL', 'HKA_RELAY_ALLOW_PRIVATE', 'mati' if E('HKA_RELAY_ALLOW_PRIVATE') != '1' else 'AKTIF: proteksi SSRF dimatikan')
    smtp = bool(E('HKA_SMTP_HOST') and E('HKA_SMTP_FROM'))
    add('OK' if smtp else 'PERINGATAN', 'HKA_SMTP_HOST/FROM', 'SMTP terisi (kode email aktif)' if smtp else 'kosong: masuk/reset/verifikasi lewat kode email menjawab 503')
    try:
        days = int(E('HKA_TOKEN_DAYS', 7))
    except ValueError:
        days = -1
    add('OK' if 0 < days <= 14 else 'PERINGATAN', 'HKA_TOKEN_DAYS', str(days))
    try:
        import cryptography  # noqa
        add('OK', 'cryptography', 'terpasang')
    except ImportError:
        add('GAGAL', 'cryptography', 'tidak terpasang: enkripsi API key tidak berfungsi')
    for p in (E('HKA_DATA', os.path.join(HERE, 'hkadata')), E('HKA_DB', os.path.join(HERE, 'hka.db'))):
        if os.path.exists(p):
            m = stat.S_IMODE(os.stat(p).st_mode)
            add('OK' if not m & 0o077 else 'PERINGATAN', 'izin ' + os.path.basename(p), oct(m) + (' (hanya pemilik)' if not m & 0o077 else ' (terbaca grup/lain)'))


def pg_checks(url):
    u = urllib.parse.urlparse(url)
    sm = urllib.parse.parse_qs(u.query).get('sslmode', [''])[0]
    remote = (u.hostname or '') not in ('localhost', '127.0.0.1', '::1')
    add('OK' if (not remote or sm in ('require', 'verify-ca', 'verify-full')) else 'GAGAL', 'DATABASE_URL sslmode', sm or '(tidak diset)')
    try:
        import psycopg2
        c = psycopg2.connect(url, connect_timeout=10)
    except Exception as ex:
        add('PERINGATAN', 'koneksi PostgreSQL', 'gagal (%s)' % type(ex).__name__)
        return
    try:
        cur = c.cursor()
        cur.execute('SELECT current_user, rolsuper, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname=current_user')
        n, su, cr, cd = cur.fetchone()
        add('OK' if not (su or cr or cd) else 'GAGAL', 'hak role DB', 'superuser=%s createrole=%s createdb=%s' % (su, cr, cd))
        cur.execute("SELECT has_database_privilege(current_user, current_database(), 'CREATE')")
        add('INFO', 'CREATE di database', str(cur.fetchone()[0]) + ' (app perlu CREATE/ALTER untuk migrasi otomatis di _init)')
        cur.execute('SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()')
        r = cur.fetchone()
        add('OK' if r and r[0] else 'GAGAL', 'koneksi memakai TLS', str(bool(r and r[0])))
    except Exception as ex:
        add('PERINGATAN', 'pemeriksaan role/TLS', 'tidak bisa dibaca (%s)' % type(ex).__name__)
    finally:
        c.close()
    add('BELUM TERVERIFIKASI', 'backup & retensi DB', 'periksa di dashboard penyedia DB (tidak terlihat dari aplikasi)')


if __name__ == '__main__':
    env_checks()
    url = E('DATABASE_URL', '').strip()
    if url.startswith(('postgres://', 'postgresql://')):
        pg_checks(url)
    else:
        add('INFO', 'database', 'SQLite (DATABASE_URL kosong)')
    for s, k, m in res:
        print('[%s] %s: %s' % (s, k, m))
    sys.exit(1 if any(s == 'GAGAL' for s, _, _ in res) else 0)
