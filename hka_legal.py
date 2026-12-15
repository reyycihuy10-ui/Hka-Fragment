"""Halaman resmi HKA Fragment: /docs /terms /privacy /security /acceptable-use.

Taruh file ini (dan hka_legal_content.py) sejajar dengan hka_server.py. create_app() di hka_server.py
memanggil attach(app) otomatis. Tanpa file ini server tetap jalan normal.

Informasi pengelola TIDAK dikarang. Isi lewat env; yang kosong tampil sebagai penanda [HURUF BESAR] di halaman:
  HKA_LEGAL_ENTITY     nama pengelola / pengendali data pribadi
  HKA_LEGAL_ADDRESS    alamat pengelola
  HKA_LEGAL_EMAIL      email kontak umum
  HKA_LEGAL_PRIVACY    email pelindungan data pribadi
  HKA_LEGAL_SECURITY   email atau URL pelaporan kerentanan
  HKA_LEGAL_EFFECTIVE  tanggal berlaku (mis. 1 Januari 2027)
  HKA_LEGAL_COURT      pengadilan negeri domisili hukum
  HKA_LEGAL_HOSTING    nama penyedia hosting
  HKA_LEGAL_REGION     lokasi server / negara
  HKA_LEGAL_BACKUP     masa simpan cadangan
  HKA_LEGAL_PSE        nomor tanda daftar PSE Lingkup Privat (bila ada)
  HKA_LEGAL_DPO        pejabat/petugas pelindungan data pribadi (bila ada)
  HKA_LEGAL_BASIS      dasar pemrosesan (Pasal 20 UU PDP) yang ditetapkan pengelola
  HKA_LEGAL_TRANSFER   dasar transfer data lintas negara (Pasal 56 UU PDP)
  HKA_LEGAL_NOTIFY     saluran pemberitahuan perubahan dokumen
  HKA_LEGAL_SLA        target waktu respons laporan keamanan
"""
import html
import os
import re

from flask import Response

HERE = os.path.dirname(os.path.abspath(__file__))
E = os.environ.get
UPDATED = '15 Desember 2026'
VERSION = '0.3'

LABELS = {
    'ENTITY': 'NAMA PENGELOLA / PENGENDALI DATA PRIBADI',
    'ADDRESS': 'ALAMAT PENGELOLA',
    'EMAIL': 'EMAIL KONTAK',
    'EMAIL_PRIVACY': 'EMAIL PELINDUNGAN DATA PRIBADI',
    'EMAIL_SECURITY': 'KANAL LAPORAN KEAMANAN',
    'EFFECTIVE': 'TANGGAL BERLAKU',
    'COURT': 'PENGADILAN NEGERI DOMISILI HUKUM',
    'HOSTING': 'PENYEDIA HOSTING',
    'REGION': 'LOKASI SERVER / NEGARA',
    'BACKUP': 'MASA SIMPAN CADANGAN',
    'PSE': 'NOMOR TANDA DAFTAR PSE (JIKA ADA)',
    'DPO': 'PEJABAT/PETUGAS PDP (JIKA ADA)',
    'BASIS': 'DASAR PEMROSESAN YANG DIKONFIRMASI PENGELOLA',
    'TRANSFER': 'DASAR TRANSFER LINTAS NEGARA YANG DIKONFIRMASI PENGELOLA',
    'NOTIFY': 'SALURAN PEMBERITAHUAN PERUBAHAN',
    'SLA': 'TARGET WAKTU RESPONS DAN PERBAIKAN',
}
ENVS = {
    'ENTITY': 'HKA_LEGAL_ENTITY', 'ADDRESS': 'HKA_LEGAL_ADDRESS', 'EMAIL': 'HKA_LEGAL_EMAIL',
    'EMAIL_PRIVACY': 'HKA_LEGAL_PRIVACY', 'EMAIL_SECURITY': 'HKA_LEGAL_SECURITY',
    'EFFECTIVE': 'HKA_LEGAL_EFFECTIVE', 'COURT': 'HKA_LEGAL_COURT', 'HOSTING': 'HKA_LEGAL_HOSTING',
    'REGION': 'HKA_LEGAL_REGION', 'BACKUP': 'HKA_LEGAL_BACKUP', 'PSE': 'HKA_LEGAL_PSE', 'DPO': 'HKA_LEGAL_DPO',
    'BASIS': 'HKA_LEGAL_BASIS', 'TRANSFER': 'HKA_LEGAL_TRANSFER', 'NOTIFY': 'HKA_LEGAL_NOTIFY', 'SLA': 'HKA_LEGAL_SLA',
}

ORDER = [
    ('docs', '/docs', 'Dokumentasi'),
    ('terms', '/terms', 'Ketentuan Penggunaan'),
    ('privacy', '/privacy', 'Kebijakan Privasi'),
    ('security', '/security', 'Kebijakan Keamanan'),
    ('acceptable-use', '/acceptable-use', 'Kebijakan Penggunaan Wajar'),
]

# Nilai bawaan dari pengelola (10 Des 2026). Env HKA_LEGAL_* menimpa nilai ini.
# Nilai "Belum ada kebijakan" artinya pengelola belum menetapkan kebijakan untuk butir tersebut.
DEFAULTS = {
    'ENTITY': 'HKA PRODUCTION',
    'ADDRESS': 'dirahasiakan demi privasi; hubungi pengelola melalui email kontak',
    'EMAIL': 'reyycihuy10@gmail.com',
    'EMAIL_PRIVACY': 'reyycihuy10@gmail.com',
    'EMAIL_SECURITY': 'reyycihuy10@gmail.com',
    'EFFECTIVE': '10 Desember 2026',
    'HOSTING': 'Wispbyte',
    'REGION': 'Rumania (menurut pengelola; belum diverifikasi)',
    'NOTIFY': 'pembaruan pada halaman dokumen ini, dengan tanggal pembaruan di bagian atas halaman',
    'COURT': 'Belum ada kebijakan',
    'BACKUP': 'Belum ada kebijakan',
    'PSE': 'Belum ada kebijakan',
    'DPO': 'Belum ada kebijakan',
    'BASIS': 'Belum ada kebijakan',
    'TRANSFER': 'Belum ada kebijakan',
    'SLA': 'Belum ada kebijakan',
}

_asset = {}


def _fragment_assets():
    """Logo dan ikon diambil dari HkaFragment.html supaya identik dengan aplikasi."""
    if _asset:
        return _asset
    logo = icon = ''
    try:
        with open(os.path.join(HERE, 'HkaFragment.html'), encoding='utf-8') as f:
            s = f.read()
        m = re.search(r'--hkm:(url\(data:[^)]+\))', s)
        logo = m.group(1) if m else ''
        m = re.search(r'<link rel="icon" type="image/png" href="(data:[^"]+)"', s)
        icon = m.group(1) if m else ''
    except OSError:
        pass
    _asset.update(logo=logo, icon=icon)
    return _asset


class _Ctx:
    def __init__(self):
        self.missing = set()


def _val(key, ctx):
    v = (E(ENVS[key]) or DEFAULTS.get(key, '')).strip()
    if v:
        ev = html.escape(v)
        if key.startswith('EMAIL') and '@' in v and ' ' not in v:
            return '<a href="mailto:%s">%s</a>' % (ev, ev)
        if key == 'EMAIL_SECURITY' and v.startswith('https://'):
            return '<a href="%s" rel="noopener">%s</a>' % (ev, ev)
        return ev
    ctx.missing.add(key)
    return '<mark class="ph" title="Belum diisi oleh pemilik HKA Fragment">[%s]</mark>' % LABELS[key]


def _link(m, ctx):
    t, u = m.group(1), m.group(2)
    if not re.match(r'^(/|#|https://|mailto:)', u):
        return m.group(0)
    ext = u.startswith('https://')
    return '<a href="%s"%s>%s</a>' % (html.escape(u, quote=True), ' target="_blank" rel="noopener noreferrer"' if ext else '', t)


def _free(m, ctx):
    ctx.missing.add('FREE')
    return '<mark class="ph" title="Keputusan Pengelola yang belum diisi">[%s]</mark>' % m.group(1).upper()


def inline(t, ctx):
    t = html.escape(t, quote=False)
    t = re.sub(r'\[\[(.+?)\]\]', lambda m: _free(m, ctx), t)
    t = re.sub(r'`([^`]+)`', r'<code>\1</code>', t)
    t = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', t)
    t = re.sub(r'\[([^\]]+)\]\(([^)\s]+)\)', lambda m: _link(m, ctx), t)
    t = re.sub(r'\{([A-Z_]+)\}', lambda m: _val(m.group(1), ctx) if m.group(1) in ENVS else m.group(0), t)
    return t


def _slug(t, used):
    s = re.sub(r'[^a-z0-9]+', '-', t.lower()).strip('-') or 'bagian'
    base, n = s, 2
    while s in used:
        s = '%s-%d' % (base, n)
        n += 1
    used.add(s)
    return s


def render(md, ctx):
    """Markdown ringan: ## judul, ### sub, - daftar, 1. daftar, > catatan, >! peringatan, | tabel |, paragraf."""
    out, toc, used = [], [], set()
    para, items, kind, rows = [], [], None, []

    def flush():
        nonlocal para, items, kind, rows
        if para:
            out.append('<p>%s</p>' % inline(' '.join(para), ctx))
        if items:
            tag = 'ol' if kind == 'ol' else 'ul'
            out.append('<%s>%s</%s>' % (tag, ''.join('<li>%s</li>' % inline(i, ctx) for i in items), tag))
        if rows:
            head, body = rows[0], rows[1:]
            th = ''.join('<th scope="col">%s</th>' % inline(c, ctx) for c in head)
            tr = ''.join('<tr>%s</tr>' % ''.join('<td>%s</td>' % inline(c, ctx) for c in r) for r in body)
            out.append('<div class="tw"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (th, tr))
        para, items, kind, rows = [], [], None, []

    for raw in md.strip('\n').split('\n'):
        line = raw.rstrip()
        if not line.strip():
            flush()
            continue
        if line.startswith('## '):
            flush()
            t = line[3:].strip()
            i = _slug(t, used)
            toc.append((2, i, t))
            out.append('<h2 id="%s">%s</h2>' % (i, inline(t, ctx)))
        elif line.startswith('### '):
            flush()
            t = line[4:].strip()
            i = _slug(t, used)
            toc.append((3, i, t))
            out.append('<h3 id="%s">%s</h3>' % (i, inline(t, ctx)))
        elif line.startswith('>! '):
            flush()
            out.append('<aside class="warn" role="note">%s</aside>' % inline(line[3:], ctx))
        elif line.startswith('> '):
            flush()
            out.append('<aside class="note" role="note">%s</aside>' % inline(line[2:], ctx))
        elif line.startswith('- '):
            if kind != 'ul':
                flush()
                kind = 'ul'
            items.append(line[2:].strip())
        elif re.match(r'^\d+\. ', line):
            if kind != 'ol':
                flush()
                kind = 'ol'
            items.append(re.sub(r'^\d+\. ', '', line).strip())
        elif line.startswith('|'):
            if kind != 'tb':
                flush()
                kind = 'tb'
            cells = [c.strip() for c in line.strip().strip('|').split('|')]
            if not all(re.fullmatch(r':?-{2,}:?', c) for c in cells):
                rows.append(cells)
        else:
            if kind in ('ul', 'ol', 'tb'):
                flush()
            para.append(line.strip())
    flush()
    return '\n'.join(out), toc


CSS = """
:root{color-scheme:dark;--bg:#050507;--card:#101114;--tray:#16171A;--t1:#EDEEF0;--t2:#9B9FA7;--hl:rgba(255,255,255,.08);--hs:rgba(255,255,255,.16);--ac:#fafafa;--onac:#09090b;--warn:#E9B15C;--wbg:rgba(233,177,92,.1);--ph:#FFD27A;--phb:rgba(255,210,122,.14);--code:#16171A;--ui:"SF Pro Text",-apple-system,BlinkMacSystemFont,"One UI Sans","Samsung Sans","Segoe UI",Roboto,system-ui,sans-serif;--fig:"SF Pro Display","SF Pro Text",-apple-system,BlinkMacSystemFont,"One UI Sans","Segoe UI",Roboto,system-ui,sans-serif;--mono:ui-monospace,"JetBrains Mono",Menlo,Consolas,monospace;--hdr:60px}
[data-theme=light]{color-scheme:light;--bg:#f2f2f3;--card:#fff;--tray:#e9e9eb;--t1:#0a0e1f;--t2:rgba(10,14,31,.68);--hl:rgba(10,14,31,.1);--hs:rgba(10,14,31,.2);--ac:#18181b;--onac:#fff;--warn:#8A5A12;--wbg:rgba(180,120,20,.1);--ph:#7A4B00;--phb:rgba(220,150,20,.18);--code:#e9e9eb}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%;scroll-behavior:smooth;scroll-padding-top:calc(var(--hdr) + 16px)}
body{margin:0;background:var(--bg);color:var(--t1);font:16px/1.7 var(--ui);padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left)}
a{color:var(--t1);text-underline-offset:3px;text-decoration-thickness:1px}a:hover{text-decoration-thickness:2px}
:focus-visible{outline:2px solid var(--t1);outline-offset:3px;border-radius:6px}
.skip{position:absolute;left:12px;top:-60px;background:var(--ac);color:var(--onac);padding:10px 14px;border-radius:10px;z-index:30}.skip:focus{top:10px}
header.top{position:sticky;top:0;z-index:20;background:color-mix(in srgb,var(--bg) 88%,transparent);backdrop-filter:blur(16px) saturate(1.6);-webkit-backdrop-filter:blur(16px) saturate(1.6);border-bottom:1px solid var(--hl)}
.bar{max-width:1120px;margin:0 auto;height:var(--hdr);display:flex;align-items:center;gap:20px;padding:0 20px}
.logo{display:block;flex:none;width:72px;height:18px;background:var(--t1);-webkit-mask:var(--hkm) left center/contain no-repeat;mask:var(--hkm) left center/contain no-repeat;text-indent:-9999px;overflow:hidden}
.logo.t{background:none;-webkit-mask:none;mask:none;text-indent:0;font:800 18px var(--fig);width:auto}
nav.m{display:flex;gap:4px;overflow-x:auto;scrollbar-width:none;margin-left:auto;-webkit-overflow-scrolling:touch}nav.m::-webkit-scrollbar{display:none}
nav.m a{flex:none;text-decoration:none;color:var(--t2);padding:8px 12px;border-radius:999px;font-size:14px;line-height:1.2;white-space:nowrap}
nav.m a:hover{color:var(--t1);background:var(--hl)}nav.m a[aria-current=page]{color:var(--t1);background:var(--hl);font-weight:600}
.wrap{max-width:1120px;margin:0 auto;padding:32px 20px 56px;display:grid;grid-template-columns:minmax(0,1fr);gap:28px}
.hero h1{font:700 clamp(28px,5vw,42px)/1.15 var(--fig);letter-spacing:-.02em;margin:0 0 12px}
.hero p{margin:0;color:var(--t2);max-width:62ch}
.meta{display:flex;flex-wrap:wrap;gap:6px 18px;margin-top:16px;font-size:14px;color:var(--t2)}.meta b{color:var(--t1);font-weight:600}
.draft{margin:0 0 4px;padding:14px 16px;border:1px solid var(--warn);background:var(--wbg);border-radius:14px;color:var(--t1);font-size:15px}
.draft b{color:var(--warn)}
details.toc{border:1px solid var(--hl);border-radius:14px;background:var(--card)}
details.toc summary{cursor:pointer;padding:14px 16px;font-weight:600;list-style:none;display:flex;justify-content:space-between;align-items:center}
details.toc summary::-webkit-details-marker{display:none}details.toc summary::after{content:"+";color:var(--t2);font-size:20px;line-height:1}details.toc[open] summary::after{content:"\\2212"}
.toc ol{list-style:none;margin:0;padding:0 16px 14px;display:grid;gap:2px;counter-reset:t}
.toc li.s{padding-left:18px}.toc a{display:block;padding:6px 0;color:var(--t2);text-decoration:none;font-size:14.5px;line-height:1.4}.toc a:hover{color:var(--t1)}
.toc li.h>a::before{counter-increment:t;content:counter(t) ". ";color:var(--t2)}
article.doc{min-width:0;counter-reset:h2;max-width:74ch}
.doc h2{counter-increment:h2;font:650 clamp(21px,3.4vw,26px)/1.25 var(--fig);letter-spacing:-.01em;margin:44px 0 12px;padding-top:28px;border-top:1px solid var(--hl)}
.doc h2:first-child{margin-top:0;padding-top:0;border-top:0}.doc h2::before{content:counter(h2) ". ";color:var(--t2);font-weight:500}
.doc h3{font:600 18px/1.35 var(--fig);margin:28px 0 8px}
.doc p,.doc li{color:var(--t1)}.doc p{margin:0 0 14px}
.doc ul,.doc ol{margin:0 0 16px;padding-left:22px}.doc li{margin:5px 0;padding-left:2px}
.doc code{font:13.5px/1.5 var(--mono);background:var(--code);border:1px solid var(--hl);border-radius:6px;padding:1px 6px;word-break:break-word}
.note,.warn{margin:0 0 18px;padding:14px 16px;border-radius:14px;font-size:15px;line-height:1.6;border:1px solid var(--hl);background:var(--card)}
.warn{border-color:var(--warn);background:var(--wbg)}
mark.ph{background:var(--phb);color:var(--ph);border-radius:6px;padding:1px 6px;font-weight:600;font-size:.94em}
.tw{overflow-x:auto;margin:0 0 18px;border:1px solid var(--hl);border-radius:14px;background:var(--card);-webkit-overflow-scrolling:touch}
table{border-collapse:collapse;width:100%;min-width:520px;font-size:14.5px;line-height:1.5}
th,td{text-align:left;vertical-align:top;padding:11px 14px;border-bottom:1px solid var(--hl)}th{font-weight:600;color:var(--t2);white-space:nowrap}tr:last-child td{border-bottom:0}
.pn{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:48px}
.pn a{display:block;padding:14px 16px;border:1px solid var(--hl);border-radius:14px;background:var(--card);text-decoration:none}.pn a:hover{border-color:var(--hs)}
.pn small{display:block;color:var(--t2);font-size:12.5px}.pn .nx{text-align:right;grid-column:2}
footer.ft{border-top:1px solid var(--hl);padding:28px 20px calc(36px + env(safe-area-inset-bottom))}
.ft div{max-width:1120px;margin:0 auto;display:flex;flex-wrap:wrap;gap:10px 22px;font-size:14px;color:var(--t2)}.ft a{color:var(--t2)}.ft a:hover{color:var(--t1)}.ft .sp{flex:1 1 100%}
@media(min-width:960px){.wrap{grid-template-columns:250px minmax(0,1fr);gap:48px;padding-top:44px}.hero{grid-column:1/-1}.draft{grid-column:1/-1}
 details.toc{position:sticky;top:calc(var(--hdr) + 20px);align-self:start;max-height:calc(100vh - var(--hdr) - 40px);overflow:auto;border:0;background:none}
 details.toc summary{display:none}.toc ol{padding:0}}
@media(max-width:520px){.bar{padding:0 14px;gap:10px}.wrap{padding:22px 16px 40px}.logo{width:60px}.pn{grid-template-columns:1fr}.pn .nx{grid-column:1}body{font-size:15.5px}}
@media print{header.top,details.toc,.pn,.skip{display:none}body{background:#fff;color:#000}.doc a{color:#000}}
"""

THEME_JS = ("(function(){try{var t=JSON.parse(localStorage.getItem('hka')||'{}').theme;"
            "if(t!=='light'&&t!=='dark')t=matchMedia('(prefers-color-scheme: light)').matches?'light':'dark';"
            "document.documentElement.setAttribute('data-theme',t)}catch(e){}})();")


def build(slug):
    from hka_legal_content import DOCS
    meta = DOCS[slug]
    ctx = _Ctx()
    body, toc = render(meta['body'], ctx)
    a = _fragment_assets()
    ids = [s for s, _, _ in ORDER]
    i = ids.index(slug)
    prev_ = ORDER[i - 1] if i > 0 else None
    next_ = ORDER[i + 1] if i < len(ORDER) - 1 else None
    nav = ''.join('<a href="%s"%s>%s</a>' % (p, ' aria-current="page"' if s == slug else '', t) for s, p, t in ORDER)
    h2n = 0
    tl = []
    for lvl, ident, t in toc:
        if lvl == 2:
            h2n += 1
            tl.append('<li class="h"><a href="#%s">%s</a></li>' % (ident, inline(t, ctx)))
        else:
            tl.append('<li class="s"><a href="#%s">%s</a></li>' % (ident, inline(t, ctx)))
    pn = ''
    if prev_:
        pn += '<a href="%s" rel="prev"><small>Sebelumnya</small>%s</a>' % (prev_[1], prev_[2])
    if next_:
        pn += '<a class="nx" href="%s" rel="next"><small>Berikutnya</small>%s</a>' % (next_[1], next_[2])
    eff = _val('EFFECTIVE', ctx)
    banner = ''
    if ctx.missing:
        banner = ('<p class="draft" role="note"><b>Dokumen belum final.</b> Beberapa informasi pengelola masih berupa '
                  'penanda berwarna (mis. <mark class="ph">[ALAMAT PENGELOLA]</mark>) dan harus dilengkapi oleh pemilik '
                  'HKA Fragment sebelum dokumen ini dipublikasikan sebagai dokumen resmi.</p>')
    logo = '<a class="logo" href="/" aria-label="HKA Fragment, kembali ke aplikasi">HKA</a>'
    root = (':root{--hkm:%s}' % a['logo']) if a.get('logo') else ''
    icon = '<link rel="icon" type="image/png" href="%s">' % a['icon'] if a.get('icon') else ''
    foot = ' · '.join('<a href="%s">%s</a>' % (p, t) for _, p, t in ORDER)
    desc = html.escape(meta['desc'], quote=True)
    page = (
        '<!doctype html><html lang="id" data-theme="dark"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        '<title>%s · HKA Fragment</title><meta name="description" content="%s"><meta name="color-scheme" content="dark light">'
        '<meta name="theme-color" content="#050507">%s<script>%s</script><style>%s%s</style></head><body>'
        '<a class="skip" href="#isi">Lompat ke isi</a>'
        '<header class="top"><div class="bar">%s<nav class="m" aria-label="Dokumen HKA Fragment">%s</nav></div></header>'
        '<main class="wrap" id="isi"><div class="hero"><h1>%s</h1><p>%s</p>'
        '<div class="meta"><span>Terakhir diperbarui: <b>%s</b></span><span>Berlaku sejak: <b>%s</b></span><span>Versi aplikasi: <b>%s</b></span></div></div>%s'
        '<details class="toc" open><summary>Daftar isi</summary><nav aria-label="Daftar isi"><ol>%s</ol></nav></details>'
        '<article class="doc">%s<div class="pn">%s</div></article></main>'
        '<footer class="ft"><div><span class="sp">HKA Fragment · Versi %s · <a href="/">Kembali ke aplikasi</a></span><span>%s</span></div></footer>'
        '<script>(function(){var d=document.querySelector("details.toc");if(d&&matchMedia("(max-width:959px)").matches)d.open=false})();</script>'
        '</body></html>'
    ) % (html.escape(meta['title']), desc, icon, THEME_JS, root, CSS, logo, nav, html.escape(meta['title']),
         html.escape(meta['desc']), UPDATED, eff, VERSION, banner, ''.join(tl), body, pn, VERSION, foot)
    return page, bool(ctx.missing)


_cache = {}


def _view(slug):
    def v():
        key = (slug, tuple((E(e) or '') for e in ENVS.values()), UPDATED)
        if key not in _cache:
            _cache[key] = build(slug)[0]
        r = Response(_cache[key], mimetype='text/html')
        r.headers['Cache-Control'] = 'public, max-age=300'
        r.headers['X-Content-Type-Options'] = 'nosniff'
        r.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        r.headers['Content-Security-Policy'] = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                                                "img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
        return r
    v.__name__ = 'legal_' + slug.replace('-', '_')
    return v


def attach(app):
    for slug, path, _ in ORDER:
        app.add_url_rule(path, 'legal_' + slug, _view(slug), strict_slashes=False)
