#!/usr/bin/env python3
"""Cek kesiapan server HKA + Copilot. Jalankan di folder HKA:  python3 copilot_preflight.py [--download]
Tidak mengubah apa pun kecuali --download (unduh runtime Copilot ~230 MB)."""
import glob, importlib.util, os, platform, shutil, socket, subprocess, sys, urllib.request

ok = lambda m: print('  [OK]    ' + m)
bad = lambda m: (print('  [GAGAL] ' + m), P.append(m))
warn = lambda m: print('  [CEK]   ' + m)
P = []
E = os.environ.get
_envf = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
if os.path.exists(_envf):  # baca .env sederhana (tidak menimpa env yang sudah ada)
    for _l in open(_envf, encoding='utf-8', errors='replace'):
        _l = _l.strip()
        if _l and not _l.startswith('#') and '=' in _l:
            _k, _v = _l.split('=', 1)
            os.environ.setdefault(_k.replace('export ', '').strip(), _v.strip().strip('"').strip("'"))
print('== Python & platform')
v = sys.version_info
(ok if v >= (3, 11) else bad)('Python %d.%d.%d %s' % (v[0], v[1], v[2], '' if v >= (3, 11) else '- butuh >= 3.11 untuk microsoft-copilot-sdk'))
print('   OS: %s %s' % (platform.system(), platform.machine()))
if platform.system() != 'Linux' or platform.machine() not in ('x86_64', 'AMD64', 'aarch64', 'arm64'):
    bad('Runtime Copilot butuh Linux x86_64/arm64 (bukan Android/Termux)')
else:
    ok('Linux %s' % platform.machine())
lc = platform.libc_ver()[0]
try:
    ld = subprocess.run(['ldd', '--version'], capture_output=True, text=True).stdout + subprocess.run(['ldd', '--version'], capture_output=True, text=True).stderr
except Exception:
    ld = ''
if 'musl' in ld.lower():
    bad('libc = musl (Alpine). Runtime Copilot butuh glibc. Pilih image Python berbasis Debian/Ubuntu.')
else:
    ok('libc: %s' % (lc or 'glibc'))

print('== File proyek')
for f in ('hka_server.py', 'hka_host.py', 'hka_copilot.py', 'HkaFragment.html'):
    (ok if os.path.exists(f) else bad)(f + ('' if os.path.exists(f) else ' tidak ada di folder ini'))

print('== Paket Python')
for mod, pipn in (('flask', 'flask'), ('copilot', 'microsoft-copilot-sdk'), ('pydantic', 'pydantic')):
    (ok if importlib.util.find_spec(mod) else bad)('%s%s' % (pipn, '' if importlib.util.find_spec(mod) else '  ->  pip install ' + pipn))

print('== Environment')
if os.path.exists(_envf) and not importlib.util.find_spec('dotenv'):
    bad('.env ada tapi python-dotenv belum terpasang  ->  pip install python-dotenv')
(ok if E('HKA_SECRET') else warn)('HKA_SECRET %s' % ('terisi' if E('HKA_SECRET') else 'kosong (wajib di produksi)'))
(ok if E('HKA_ADMIN') else bad)('HKA_ADMIN %s' % ('terisi' if E('HKA_ADMIN') else 'kosong. Isi email/username/id:N akunmu agar Copilot bisa dipakai'))
(ok if E('HKA_GH_CLIENT_ID') else bad)('HKA_GH_CLIENT_ID %s' % ('terisi' if E('HKA_GH_CLIENT_ID') else 'kosong (OAuth App GitHub, Device Flow aktif)'))
pt = E('PORT') or E('HKA_PORT') or E('SERVER_PORT')
(ok if pt else warn)('port: %s' % (pt or 'tidak terdeteksi, isi HKA_PORT sesuai port yang diberi panel'))

print('== Sumber daya')
try:
    d = shutil.disk_usage('.')
    (ok if d.free > 700e6 else bad)('disk bebas %.0f MB (butuh >= 700 MB: runtime ~230 MB + data)' % (d.free / 1e6))
except Exception as ex:
    warn('disk: %s' % ex)
lim = None
for pth in ('/sys/fs/cgroup/memory.max', '/sys/fs/cgroup/memory/memory.limit_in_bytes'):
    try:
        x = open(pth).read().strip()
        if x.isdigit() and int(x) < 1 << 50:
            lim = int(x)
            break
    except Exception:
        pass
if lim is None:
    try:
        lim = int([l for l in open('/proc/meminfo') if l.startswith('MemTotal')][0].split()[1]) * 1024
    except Exception:
        pass
if lim:
    (ok if lim >= 480e6 else bad)('batas RAM %.0f MB (runtime Copilot idle sekitar 50 MB; pemakaian saat bekerja belum diukur)' % (lim / 1e6))
else:
    warn('batas RAM tidak terbaca')

print('== Jaringan keluar')
for h in ('github.com', 'api.github.com'):
    try:
        urllib.request.urlopen('https://%s' % h, timeout=8)
        ok(h)
    except urllib.error.HTTPError:
        ok(h + ' (terjangkau)')
    except Exception as ex:
        bad('%s tidak terjangkau: %s' % (h, ex))

print('== Runtime Copilot')
rt = glob.glob(os.path.expanduser('~/.cache/copilot-sdk/cli/*/prebuilds/*/copilot-runtime'))
if rt:
    ok('sudah ada: ' + rt[0])
elif '--download' in sys.argv and importlib.util.find_spec('copilot'):
    print('   mengunduh (beberapa menit)...')
    r = subprocess.run([sys.executable, '-m', 'copilot', 'download-runtime'])
    (ok if r.returncode == 0 else bad)('unduh runtime rc=%s' % r.returncode)
else:
    warn('belum ada. Akan diunduh otomatis saat server start, atau jalankan: python3 copilot_preflight.py --download')

print()
print('SIAP' if not P else 'BELUM SIAP, %d masalah:\n - ' % len(P) + '\n - '.join(P))
sys.exit(1 if P else 0)
