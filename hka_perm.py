"""Registri hak akses HKA Host: 14 fitur, status NYATA (bukan klaim), pencabutan oleh admin.

Status tiap fitur dihitung dari kenyataan:
  aktif       fitur ada, alat yang dibutuhkan terpasang, tidak dicabut
  sebagian    fitur ada tetapi cakupannya lebih sempit dari "hak" yang diminta (lihat catatan)
  alat-kurang fitur ada, tetapi alat wajibnya belum terpasang di server
  dicabut     dimatikan admin (host perms revoke <fitur>)
  belum-ada   HKA belum punya fitur ini
Penegakan:
  keras  server memeriksa sebelum menjalankan (endpoint dan perintah yang lewat server)
  lunak  hanya pagar di shell interaktif (fungsi shell menimpa nama perintah); BUKAN batas keamanan
  tidak  tidak ada gerbang server (fitur berjalan di browser atau lewat alat di terminal)
"""
import json
import os
import shutil
import subprocess
import sys
import time

import hka_host as H

# key, nama, hak (sesuai tabel), ada, penegakan, alat_wajib(salah satu), alat_info, catatan, bisa_dicabut
F = [
    ('file_explorer', 'File Explorer', 'Baca, buat, edit, hapus, rename, pindahkan', True, 'keras', [], [],
     'Gerbang: /host/fs, /file, /fsop, /sync, /pull dan perintah berkas di terminal server.', True),
    ('editor', 'Code Editor', 'Edit seluruh bahasa pemrograman', True, 'tidak', [], [],
     'Berjalan di browser; menyunting teks apa pun. Sorotan sintaks hanya untuk bahasa yang dikenali editor.', False),
    ('terminal', 'Terminal', 'Jalankan command dan shell', True, 'keras', ['bash', 'sh'], ['bash', 'sh', 'python3', 'node'],
     'Gerbang: /host/exec, /exec_stream, /pty. Semua eksekusi dan shell nyata (PTY) hanya jika server punya bwrap.', True),
    ('git', 'Git', 'Clone, commit, branch, merge, push', True, 'keras', ['git'], ['git'],
     'Perintah git lewat server (keras) dan shell interaktif (lunak). Clone/push butuh jaringan; push butuh kredensial di URL remote (tanpa SSH key).', True),
    ('packages', 'Package Manager', 'npm, pnpm, yarn, pip, cargo, dll.', True, 'keras', ['npm', 'pip', 'pnpm', 'yarn', 'cargo'], ['npm', 'npx', 'pnpm', 'yarn', 'pip', 'cargo'],
     'Cukup SALAH SATU terpasang. Alat yang tidak terpasang di server tidak bisa dipakai. Shell interaktif: pagar lunak.', True),
    ('debugger', 'Debugger', 'Breakpoint, inspect, stack trace', 'sebagian', 'tidak', [], ['pdb(python -m pdb)', 'node inspect'],
     'Yang ada: stack trace dengan tautan klik ke berkas/baris (terminal penuh). Breakpoint dan inspect hanya lewat pdb atau node inspect di terminal penuh; tidak ada UI debugger.', False),
    ('browser', 'Browser', 'Buka website dan localhost', 'sebagian', 'tidak', [], [],
     'Yang ada: pratinjau HTML di editor. Membuka website lain dan localhost server host (proxy) belum ada.', False),
    ('server', 'Local Server', 'Start, stop, restart server', True, 'keras', ['python3', 'node'], ['python3', 'node', 'npm'],
     'host start/stop/restart/delete. Dibatasi memori, CPU waktu, dan jumlah program per pengguna.', True),
    ('testing', 'Testing', 'Unit, integration, E2E', 'sebagian', 'tidak', [], ['pytest', 'jest', 'vitest', 'playwright'],
     'Dijalankan lewat terminal dengan alat yang terpasang. E2E butuh browser headless yang tidak disediakan HKA.', False),
    ('search', 'Search', 'Cari file, simbol, dan teks seluruh proyek', 'sebagian', 'tidak', [], ['grep', 'find'],
     'Cari teks dan nama berkas: ada (editor dan terminal). Pencarian simbol (fungsi/kelas) belum ada.', False),
    ('formatter', 'Formatter', 'Prettier, ESLint, Black, dan lainnya', 'sebagian', 'tidak', [], ['prettier', 'eslint', 'black', 'ruff'],
     'Tidak ada tombol format bawaan; jalankan alat yang terpasang lewat terminal.', False),
    ('extensions', 'Extensions', 'Instal dan gunakan ekstensi yang diizinkan', False, 'tidak', [], [],
     'HKA belum punya sistem ekstensi.', False),
    ('upload', 'File Upload', 'Baca dan proses ZIP serta file proyek', True, 'keras', [], [],
     'Gerbang: /host/upload, /zip dan perintah zip/unzip. ZIP diproses dengan zipfile Python (tanpa biner zip).', True),
    ('diagnostics', 'Diagnostics', 'Baca log, error, dan penggunaan resource', True, 'keras', [], [],
     'Gerbang: /host/ps, /logs, /audit dan host ps/logs. Metrik dari /proc.', True),
]
BYKEY = {f[0]: f for f in F}
_TC = {'t': 0, 'v': {}}
PY_MODS = ('pytest', 'black', 'ruff', 'pdb')

# perintah di exec_line -> fitur
CMD2PERM = {'git': 'git', 'npm': 'packages', 'npx': 'packages', 'pnpm': 'packages', 'yarn': 'packages', 'cargo': 'packages', 'pip': 'packages',
            'zip': 'upload', 'unzip': 'upload',
            'ls': 'file_explorer', 'cat': 'file_explorer', 'head': 'file_explorer', 'tail': 'file_explorer', 'mkdir': 'file_explorer', 'touch': 'file_explorer',
            'rm': 'file_explorer', 'mv': 'file_explorer', 'cp': 'file_explorer', 'cd': 'file_explorer', 'wc': 'file_explorer', 'grep': 'file_explorer', 'find': 'file_explorer'}
HOST_SUB = {'start': 'server', 'restart': 'server', 'stop': 'server', 'delete': 'server', 'rm': 'server', 'set': 'server', 'env': 'server',
            'ps': 'diagnostics', 'logs': 'diagnostics', 'stats': 'diagnostics', 'status': 'diagnostics', 'audit': 'diagnostics', 'ls': 'diagnostics'}
# nama perintah yang dipagari (lunak) di shell interaktif bila fitur dicabut
GUARD = {'git': ['git'], 'packages': ['npm', 'npx', 'pnpm', 'yarn', 'pip', 'pip3', 'cargo']}


def _revoked():
    return H._state().get('perms_off') or {}


def ok(key):
    return key not in _revoked()


def deny(key):
    """None bila boleh; pesan bila dicabut."""
    if key in BYKEY and key in _revoked():
        return 'Hak akses "%s" dicabut oleh admin. Aktifkan lagi: host perms grant %s' % (BYKEY[key][1], key)
    return None


def deny_cmd(c, r):
    """Gerbang untuk exec_line: kembalikan pesan bila perintah butuh fitur yang dicabut."""
    k = CMD2PERM.get(c)
    if c in ('python', 'python3') and '-m' in r and r[r.index('-m') + 1:][:1] in (['pip'], ['ensurepip']):
        k = 'packages'
    if c == 'host' and r:
        k = HOST_SUB.get(r[0])
    return deny_policy(c, r) or (deny(k) if k else None)


# ---- izin agent (ok/ask/no), diatur admin; sama dengan AGPD di client ----
POLICY_DEF = {'ws': 'ok', 'dep': 'ask', 'srv': 'ask', 'cfg': 'ask', 'net': 'ask', 'del': 'ask', 'out': 'no', 'sec': 'no', 'acc': 'no', 'db': 'no'}
POLICY_LBL = {'dep': 'Instal dependencies', 'srv': 'Menjalankan server', 'del': 'Hapus file proyek'}


def policy():
    s = H._state().get('policy') or {}
    return {k: (s[k] if s.get(k) in ('ok', 'ask', 'no') else d) for k, d in POLICY_DEF.items()}


def set_policy(uid, upd=None, reset=False):
    st = {} if reset else dict(H._state().get('policy') or {})
    if not reset:
        if not isinstance(upd, dict) or not upd:
            raise ValueError('izin kosong')
        for k, v in upd.items():
            if k not in POLICY_DEF or v not in ('ok', 'ask', 'no'):
                raise ValueError('izin tidak valid')
            st[k] = v
    H._setstate(policy=st)
    H._audit(uid, 'policy-reset' if reset else 'policy-set', json.dumps(st, separators=(',', ':')))
    return policy()


def deny_policy(c, r):
    """Server ikut menegakkan izin 'no' untuk perintah dari agent. 'ask' (persetujuan) hanya bisa ditegakkan client."""
    if not getattr(H._TL, 'agent', False):
        return None
    p = policy()
    k = None
    if CMD2PERM.get(c) == 'packages' or (c in ('python', 'python3') and '-m' in r and r[r.index('-m') + 1:][:1] in (['pip'], ['ensurepip'])):
        k = 'dep'
    elif c == 'host' and r and r[0] in ('start', 'restart'):
        k = 'srv'
    elif c == 'rm' or (c == 'host' and r and r[0] in ('delete', 'rm')):
        k = 'del'
    if k and p.get(k) == 'no':
        return 'Izin agent "%s" diblokir oleh admin.' % POLICY_LBL[k]
    return None


def _which(n):
    return shutil.which(n)


def _pymod(m):
    py = _which('python3') or sys.executable
    try:
        return subprocess.run([py, '-c', 'import importlib.util as u,sys;sys.exit(0 if u.find_spec(%r) else 1)' % m], timeout=8, capture_output=True).returncode == 0
    except Exception:
        return False


def _tools():
    if time.time() - _TC['t'] < 30 and _TC['v']:
        return _TC['v']
    v = {}
    names = set()
    for f in F:
        names.update(f[5]); names.update(f[6])
    for n in names:
        if n.startswith('pdb') or n in PY_MODS:
            continue
        v[n] = _which(n)
    for m in ('pytest', 'black', 'ruff'):
        v[m] = ('python3 -m %s' % m) if _pymod(m) else (_which(m))
    v['pdb(python -m pdb)'] = 'python3 -m pdb' if _which('python3') else None
    _TC['t'], _TC['v'] = time.time(), v
    return v


def listing():
    tl, rv, out = _tools(), _revoked(), []
    for key, nama, hak, ada, tegak, need, info, note, can in F:
        alat = {n: (tl.get(n) or None) for n in info}
        for n in need:
            alat.setdefault(n, tl.get(n) or None)
        if ada is False:
            st = 'belum-ada'
        elif key in rv:
            st = 'dicabut'
        elif need and not any(tl.get(n) for n in need):
            st = 'alat-kurang'
        elif ada == 'sebagian':
            st = 'sebagian'
        else:
            st = 'aktif'
        out.append({'key': key, 'nama': nama, 'hak': hak, 'status': st, 'ada': ada, 'penegakan': tegak, 'alat': alat, 'catatan': note, 'bisa_dicabut': can and ada is not False, 'dicabut': key in rv})
    return out


def set_perm(uid, key, grant):
    if key not in BYKEY:
        raise ValueError('fitur tidak dikenal: %s (lihat: host perms)' % key)
    f = BYKEY[key]
    if not f[8] or f[3] is False:
        raise ValueError('"%s" tidak punya gerbang server, jadi tidak bisa dicabut/diberikan di sini' % f[1])
    st = H._state()
    off = dict(st.get('perms_off') or {})
    if grant:
        off.pop(key, None)
    else:
        off[key] = True
    H._setstate(perms_off=off)
    H._audit(uid, 'perm-' + ('grant' if grant else 'revoke'), key)
    extra = ''
    if not grant and key == 'terminal':
        try:
            import hka_pty
            n = hka_pty.kill_all('hak akses Terminal dicabut')
            extra = ' %d sesi terminal ditutup.' % n if n else ''
        except Exception:
            pass
    return '%s: %s.%s' % (f[1], 'diberikan' if grant else 'dicabut', extra)


def guard_cmd():
    """Potongan shell yang memagari (lunak) perintah dari fitur yang dicabut."""
    parts = []
    for k in _revoked():
        for n in GUARD.get(k, []):
            parts.append("%s() { echo '%s: dicabut oleh admin (hak akses %s)' >&2; return 126; }" % (n, n, k))
    return '; '.join(parts)


def table():
    ic = {'aktif': '[ok] ', 'sebagian': '[~ ] ', 'alat-kurang': '[! ] ', 'dicabut': '[X ] ', 'belum-ada': '[--] '}
    lines = []
    for x in listing():
        alat = ', '.join('%s%s' % (n, '' if p else '(tidak ada)') for n, p in x['alat'].items())
        lines.append('%s%-16s %-11s gerbang:%-5s %s' % (ic[x['status']], x['key'], x['status'], x['penegakan'], x['hak']))
        if alat:
            lines.append('     alat: ' + alat)
    lines.append('Cabut/beri: host perms revoke|grant <fitur>. Keterangan: [ok] aktif [~] sebagian [!] alat kurang [X] dicabut [--] belum ada')
    return '\n'.join(lines)


def attach(bp, auth, err):
    from flask import jsonify, request

    @bp.route('/api/host/perms', methods=['GET'])
    @auth(False, 'perm', 120, 60)
    def perms_get(u):
        return jsonify(items=listing(), iso=H._iso())

    @bp.route('/api/host/policy', methods=['PUT'])
    @auth(False, 'polw', 30, 60)
    def policy_set(u):
        d = request.get_json(silent=True) or {}
        try:
            return jsonify(policy=set_policy(u['id'], d.get('policy'), bool(d.get('reset'))))
        except ValueError as ex:
            return err(str(ex), 400)

    @bp.route('/api/host/perms', methods=['POST'])
    @auth(True, 'permw', 30, 60)
    def perms_set(u):
        d = request.get_json(silent=True) or {}
        try:
            msg = set_perm(u['id'], str(d.get('key') or ''), bool(d.get('grant')))
        except ValueError as ex:
            return err(str(ex), 400)
        return jsonify(message=msg, items=listing())
