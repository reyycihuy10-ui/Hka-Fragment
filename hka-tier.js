/* hka-tier.js: halaman paket di /tier/ (Pro dan Free).
   Dimuat setelah hka-app.js. proOpen() di hka-app.js menyerahkan tampilan ke window.hkTier;
   data dan aksi bayar diambil dari window.hkTierCtx() yang dibuat di hka-app.js. */
(() => {
'use strict';
const D = document;
const RM = !!(window.matchMedia && matchMedia('(prefers-reduced-motion:reduce)').matches);
const DEF = {price: 25000, days: 30, free: {ai: 200, quota: 100034150, exp: 3}, pro: {ai: 1000, quota: 1073741824}};
let root = null, shown = false, pushed = false, st = {}, first = true, pl = null, plT = 0, lastFocus = null;

const C = () => { try { return window.hkTierCtx && window.hkTierCtx(); } catch (e) { return null; } };
const isT = () => /^\/tier\/?$/.test(location.pathname);
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const num = n => Number(n).toLocaleString('id-ID');
const idr = n => 'Rp' + num(n);
const fb = n => n >= 1073741824
  ? (+(n / 1073741824).toFixed(1)).toLocaleString('id-ID') + ' GB'
  : (+(n / 1048576).toFixed(1)).toLocaleString('id-ID') + ' MB';

/* ikon: kotak 20x20, garis 1.6, ujung lurus. Dibuat sendiri, bukan dari set ikon umum. */
const IP = {
  chat: 'M3 4h14v9H9l-4 3v-3H3z',
  models: 'M3 3h6v6H3zM11 3h6v6h-6zM3 11h6v6H3zM11 11h6v6h-6z',
  agent: 'M3 4h14v12H3zM6 8l3 2-3 2M11 12h3',
  queue: 'M3 5h14M3 10h10M3 15h6',
  sliders: 'M3 6h14M3 14h14M7 3v6M13 11v6',
  perm: 'M10 2l6 2v5c0 4-3 7-6 9-3-2-6-5-6-9V4zM7 10l2 2 4-4',
  banner: 'M3 4h14v12H3zM3 13l4-4 3 3 2-2 5 5',
  folders: 'M2 5h6l2 2h8v9H2z',
  exp: 'M10 3v9M6 8l4 4 4-4M3 16h14',
  help: 'M3 4h14v10H9l-4 3v-3H3zM10 7v3.5M10 12.2v.6',
  disk: 'M3 4h14v4H3zM3 12h14v4H3zM5.5 5.5H7V7H5.5zM5.5 13.5H7V15H5.5z',
  hist: 'M4 10a6 6 0 1 0 2-4.5M4 3v4h4M10 6v4l3 2',
  code: 'M7 6l-4 4 4 4M13 6l4 4-4 4M11 4l-2 12',
  ok: 'M4 10l4 4 8-8',
  back: 'M12 4l-6 6 6 6M6 10h11'
};
const ic = k => '<svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="butt" stroke-linejoin="miter" aria-hidden="true"><path d="' + IP[k] + '"/></svg>';

function plans(c) {
  const T = (c && c.TIER) || {}, t = T.plans || pl || DEF;
  return {
    price: T.price || t.price || DEF.price,
    days: T.days || t.days || DEF.days,
    free: Object.assign({}, DEF.free, t.free),
    pro: Object.assign({}, DEF.pro, t.pro)
  };
}

function build() {
  if (root) return;
  if (!D.getElementById('hkTierCss')) {
    const s = D.createElement('style');
    s.id = 'hkTierCss';
    s.textContent = CSS;
    D.head.appendChild(s);
  }
  root = D.createElement('div');
  root.id = 'hkTier';
  root.setAttribute('role', 'dialog');
  root.setAttribute('aria-modal', 'true');
  root.tabIndex = -1;
  root.setAttribute('aria-label', 'Paket HKA');
  D.body.appendChild(root);
  root.addEventListener('click', e => {
    const b = e.target.closest('[data-t]');
    if (!b) return;
    const k = b.dataset.t, c = C();
    if (k === 'back' || k === 'no') close();
    else if (k === 'login') { close(); if (c) c.login(); }
    else if (k === 'pay' && c) c.pay(b);
  });
}

function row(i, k, t, d) {
  return '<li style="--i:' + i + '"><span class="ti">' + ic(k) + '</span><div><b>' + t + '</b>' + (d ? '<small>' + d + '</small>' : '') + '</div></li>';
}
function chk(i, t, d) {
  return '<li style="--i:' + i + '"><span class="tk">' + ic('ok') + '</span><div><b>' + t + '</b>' + (d ? '<small>' + d + '</small>' : '') + '</div></li>';
}

function render() {
  const c = C();
  if (!c || !root) return;
  if (!(c.TIER && c.TIER.plans) && !pl && !plT && window.HKA && window.HKA.api) {
    plT = 1;
    window.HKA.api('GET', '/plans').then(j => { if (j && j.free) { pl = j; if (shown) render(); } }).catch(() => {});
  }
  const T = c.TIER, p = plans(c), user = c.user(), pro = !!(user && T.pro);
  const ended = !!(user && !T.pro && T.until > 0);
  const used = (T.ai && T.ai.used) || 0;
  const lim = user && T.ok ? ((T.ai && T.ai.limit) || (pro ? p.pro.ai : p.free.ai)) : p.free.ai;
  const meter = user && T.ok
    ? '<div class="tm" role="img" aria-label="' + used + ' dari ' + lim + ' pesan AI terpakai"><i style="width:' + Math.min(100, Math.round(used / Math.max(1, lim) * 100)) + '%"></i></div>'
      + '<p class="tu">' + num(used) + ' dari ' + num(lim) + ' pesan AI minggu ini. Reset Senin 00.00 WIB.</p>'
    : '';
  const cta = !user ? 'Masuk untuk membeli'
    : pro ? 'Perpanjang ' + p.days + ' hari, ' + idr(p.price)
    : ended ? 'Beli lagi, ' + idr(p.price)
    : 'Bayar ' + idr(p.price) + ' untuk ' + p.days + ' hari';
  const PI = c.PAYIC || {};
  const chip = (k, n) => '<i>' + (PI[k] ? '<img src="' + PI[k] + '" alt="">' : '') + n + '</i>';
  const bank = '<i><svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M2 8l8-5 8 5M4 8v7M8 8v7M12 8v7M16 8v7M2 17h16"/></svg>Bank</i>';

  let n = 0;
  const g1 = [
    row(n++, 'chat', num(p.pro.ai) + ' pesan AI per minggu', 'Free: ' + num(p.free.ai) + ' pesan'),
    row(n++, 'models', 'HKA Code (Kilo), GitHub Copilot, Kilo Code, dan AI kustom'),
    row(n++, 'agent', 'Mode Agent', 'Agent bekerja langsung di berkas proyek. Free memakai mode chat'),
    row(n++, 'queue', 'Antrean prioritas', 'Permintaan AI didahulukan saat server ramai'),
    row(n++, 'sliders', 'Pengaturan AI lanjutan', 'Temperature, effort, maks token'),
    row(n++, 'perm', 'Izin agent', 'Bebas, Tanya, atau Blokir')
  ].join('');
  const g2 = [
    row(n++, 'banner', 'Banner akun', 'Gambar, GIF, atau video dengan posisi bisa diatur'),
    row(n++, 'folders', 'Banyak proyek', 'Kelola beberapa proyek sekaligus'),
    row(n++, 'exp', 'Export proyek tanpa batas', 'Free: ' + p.free.exp + ' kali per bulan'),
    row(n++, 'help', 'Bantuan prioritas', 'Laporanmu ditangani lebih dulu')
  ].join('');
  const g3 = [
    row(n++, 'disk', 'Penyimpanan ' + fb(p.pro.quota), 'Free: ' + fb(p.free.quota)),
    row(n++, 'hist', 'Backup dan riwayat versi', '5 backup terakhir dan versi tiap berkas'),
    row(n++, 'code', 'Alat developer AI', 'Code review, debugging, refactoring, analisis keamanan')
  ].join('');

  const fr = [
    chk(0, num(p.free.ai) + ' pesan AI per minggu', 'Reset Senin 00.00 WIB'),
    chk(1, 'OpenAI, Claude, Gemini, DeepSeek, Qwen'),
    chk(2, 'Mode asisten (chat)'),
    chk(3, 'Penyimpanan ' + fb(p.free.quota)),
    chk(4, 'Export proyek ' + p.free.exp + ' kali per bulan'),
    chk(5, 'Bantuan dengan antrean biasa')
  ].join('');

  root.innerHTML =
    '<div class="tw">'
    + '<header class="th"><button class="tx" data-t="back" aria-label="Kembali">' + ic('back') + '</button><h1>Paket</h1></header>'
    + (st.why ? '<p class="tn" role="status">' + esc(st.why) + '</p>' : '')
    + '<div class="tc">'
    + '<article class="tp pro">'
    +   '<div class="tt"><h2>Pro</h2>' + (pro ? '<span class="ts">Aktif sampai ' + (T.until ? c.tDate(T.until) : 'selamanya') + '</span>' : ended ? '<span class="ts off">Habis ' + c.tDate(T.until) + '</span>' : '') + '</div>'
    +   '<p class="td">Semua AI, alat developer, banner, banyak proyek, dan penyimpanan ' + fb(p.pro.quota) + '.</p>'
    +   '<div class="tq"><b id="hkTierP" data-v="' + p.price + '">' + idr(p.price) + '</b><span>/ ' + p.days + ' hari</span></div>'
    +   '<button class="tb main" id="hkPay" data-t="' + (user ? 'pay' : 'login') + '">' + cta + '</button>'
    +   '<p class="te" id="hkErr" role="alert" hidden></p>'
    +   (st.opt && st.opt.no ? '<button class="tl" data-t="no">' + esc(st.opt.no) + '</button>' : '')
    +   (pro ? meter : '')
    +   '<div class="tg"><h3>AI</h3><ul class="tr">' + g1 + '</ul></div>'
    +   '<div class="tg"><h3>Akun dan proyek</h3><ul class="tr">' + g2 + '</ul></div>'
    +   '<div class="tg"><h3>Cloud dan alat developer</h3><ul class="tr">' + g3 + '</ul></div>'
    +   '<p class="tz">Segera: sesi terminal tambahan, background tasks, sinkronisasi tambahan.</p>'
    +   '<div class="ty"><span>Metode pembayaran</span><div>' + chip('qris', 'QRIS') + chip('gopay', 'GoPay') + chip('dana', 'DANA') + bank + '</div></div>'
    +   '<p class="tf">Dibayar lewat Midtrans. Perpanjang kapan saja, sisa masa aktif ditambah ' + p.days + ' hari.</p>'
    + '</article>'
    + '<article class="tp free">'
    +   '<div class="tt"><h2>Free</h2>' + (!pro ? '<span class="ts">Paket kamu</span>' : '') + '</div>'
    +   '<p class="td">Aktif otomatis untuk semua akun. Saat Pro habis, akun kembali ke paket ini.</p>'
    +   '<div class="tq"><b>Rp0</b><span>/ bulan</span></div>'
    +   '<button class="tb ghost" disabled>' + (pro ? 'Aktif lagi saat Pro habis' : 'Paket Anda saat ini') + '</button>'
    +   (!pro ? meter : '')
    +   '<ul class="tr tfr">' + fr + '</ul>'
    + '</article>'
    + '</div></div>';

  if (first && shown) countUp(p.price);
}

function countUp(to) {
  first = false;
  const el = D.getElementById('hkTierP');
  if (!el || RM) return;
  const t0 = performance.now(), dur = 650;
  (function f(t) {
    const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
    el.textContent = idr(Math.round(to * e));
    if (k < 1) requestAnimationFrame(f); else el.textContent = idr(to);
  })(t0);
}

function open(o, quiet) {
  st = o || {};
  build();
  lastFocus = D.activeElement;
  first = true;
  shown = true;
  render();
  if (!quiet && !isT()) { try { history.pushState({hkTier: 1}, '', '/tier/'); pushed = true; } catch (e) { pushed = false; } } else if (!quiet) pushed = false;
  D.documentElement.style.overflow = 'hidden';
  root.scrollTop = 0;
  requestAnimationFrame(() => {
    root.classList.add('on');
    root.focus({preventScroll: true});
  });
}
function hide() {
  if (!root) return;
  root.classList.remove('on');
  D.documentElement.style.overflow = '';
  shown = false;
  if (lastFocus && lastFocus.focus) try { lastFocus.focus({preventScroll: true}); } catch (e) {}
}
function close() {
  if (!shown) return;
  hide();
  if (pushed) { pushed = false; history.back(); }
  else if (isT()) history.replaceState(null, '', '/dash');
}

addEventListener('popstate', () => {
  if (isT()) { if (!shown) open({}, true); }
  else if (shown) { pushed = false; hide(); }
});
addEventListener('keydown', e => { if (e.key === 'Escape' && shown) close(); });
addEventListener('hka-tier', () => { if (shown) render(); });

window.hkTier = (why, opt) => open({why: why || '', opt: opt || null});
window.hkTierClose = close;

/* buka langsung bila alamat awal /tier/ (tunggu hka-app.js siap) */
if (isT()) {
  let n = 0;
  const t = setInterval(() => {
    if (C() || ++n > 150) { clearInterval(t); if (C() && isT()) open({}, true); }
  }, 100);
}

const CSS = `
#hkTier{--bg:#f6f6f7;--cd:#fff;--ln:rgba(22,23,26,.14);--tx:#16171a;--mu:#5e626a;--ac:#e11d48;--wk:#ececef;
position:fixed;inset:0;z-index:9999;overflow-y:auto;overscroll-behavior:contain;background:var(--bg);color:var(--tx);font-family:inherit;
visibility:hidden;opacity:0;transform:translateY(24px);transition:transform .3s cubic-bezier(.2,.8,.2,1),opacity .2s,visibility 0s .3s}
[data-theme=dark] #hkTier{--bg:#0b0b0e;--cd:#131318;--ln:rgba(255,255,255,.12);--tx:#f1f1f4;--mu:#9a9aa6;--wk:#23232a}
#hkTier:focus{outline:none}
#hkTier.on{visibility:visible;opacity:1;transform:none;transition-delay:0s}
#hkTier .tw{max-width:560px;margin:0 auto;padding:calc(14px + env(safe-area-inset-top)) 16px calc(40px + env(safe-area-inset-bottom))}
#hkTier .th{display:flex;align-items:center;gap:12px;margin-bottom:18px}
#hkTier .th h1{margin:0;font-size:17px;font-weight:700;letter-spacing:-.01em}
#hkTier .tx{width:40px;height:40px;display:grid;place-items:center;border:1px solid var(--ln);background:var(--cd);color:var(--tx);border-radius:10px;cursor:pointer;padding:0}
#hkTier button:focus-visible{outline:2px solid var(--ac);outline-offset:2px}
#hkTier .tn{margin:0 0 14px;padding:11px 13px;border:1px solid var(--ln);border-radius:10px;background:var(--cd);font-size:13.5px;line-height:1.45}
#hkTier .tc{display:grid;gap:16px}
#hkTier .tp{background:var(--cd);border:1px solid var(--ln);border-radius:14px;padding:20px 18px}
#hkTier .tp.pro{border-color:var(--ac)}
#hkTier .tt{display:flex;align-items:baseline;justify-content:space-between;gap:10px}
#hkTier .tt h2{margin:0;font-size:22px;font-weight:700;letter-spacing:-.02em}
#hkTier .ts{font-size:12.5px;color:var(--mu)}#hkTier .ts.off{color:var(--ac)}
#hkTier .td{margin:8px 0 0;font-size:14px;line-height:1.5;color:var(--mu)}
#hkTier .tq{display:flex;align-items:baseline;gap:8px;margin:18px 0 14px}
#hkTier .tq b{font-size:40px;line-height:1;font-weight:700;letter-spacing:-.03em;font-variant-numeric:tabular-nums}
#hkTier .tq span{font-size:14px;color:var(--mu)}
#hkTier .tb{display:block;width:100%;min-height:48px;padding:12px 14px;border-radius:10px;font:inherit;font-weight:700;font-size:15px;cursor:pointer;border:1px solid transparent;transition:transform .12s ease,opacity .15s}
#hkTier .tb:active:not(:disabled){transform:scale(.98)}
#hkTier .tb.main{background:var(--ac);color:#fff}
#hkTier .tb.ghost{background:transparent;color:var(--mu);border-color:var(--ln);cursor:default;font-weight:600}
#hkTier .tb:disabled{opacity:1}#hkTier .tb.main:disabled{opacity:.6;cursor:wait}
#hkTier .tb.ld::after{content:"";display:inline-block;width:13px;height:13px;margin-left:8px;border:2px solid rgba(255,255,255,.45);border-top-color:#fff;border-radius:50%;vertical-align:-2px;animation:hkTspin .8s linear infinite}
@keyframes hkTspin{to{transform:rotate(360deg)}}
#hkTier .te{margin:10px 0 0;padding:9px 12px;border:1px solid var(--ac);border-radius:10px;font-size:13px;line-height:1.4;color:var(--ac)}#hkTier .te[hidden]{display:none}
#hkTier .tl{display:block;margin:10px auto 0;padding:8px 10px;background:none;border:0;color:var(--mu);font:inherit;font-size:13.5px;text-decoration:underline;cursor:pointer}
#hkTier .tm{height:6px;margin-top:16px;border-radius:3px;background:var(--wk);overflow:hidden}
#hkTier .tm i{display:block;height:100%;background:var(--ac);transform-origin:left;animation:hkTgrow .7s .25s cubic-bezier(.2,.8,.2,1) both}
@keyframes hkTgrow{from{transform:scaleX(0)}}
#hkTier .tu{margin:8px 0 0;font-size:12.5px;color:var(--mu)}
#hkTier .tg{margin-top:22px;padding-top:18px;border-top:1px solid var(--ln)}
#hkTier .tg h3{margin:0 0 12px;font-size:12.5px;font-weight:700;color:var(--mu)}
#hkTier .tr{list-style:none;margin:0;padding:0;display:grid;gap:14px}
#hkTier .tfr{margin-top:20px;padding-top:18px;border-top:1px solid var(--ln)}
#hkTier .tr li{display:grid;grid-template-columns:24px 1fr;gap:12px;align-items:start;opacity:0;transform:translateY(8px)}
#hkTier.on .tr li{animation:hkTrow .38s cubic-bezier(.2,.8,.2,1) both;animation-delay:calc(var(--i) * 32ms + 140ms)}
@keyframes hkTrow{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
#hkTier .tr b{display:block;font-size:14.5px;font-weight:600;line-height:1.35}
#hkTier .tr small{display:block;margin-top:2px;font-size:12.5px;line-height:1.4;color:var(--mu)}
#hkTier .ti{color:var(--tx);display:grid;place-items:center;height:22px}
#hkTier .tk{color:var(--ac);display:grid;place-items:center;height:22px}
#hkTier .tz{margin:18px 0 0;font-size:12.5px;line-height:1.45;color:var(--mu)}
#hkTier .ty{margin-top:18px}#hkTier .ty span{display:block;margin-bottom:8px;font-size:12.5px;font-weight:700;color:var(--mu)}
#hkTier .ty div{display:flex;flex-wrap:wrap;gap:8px}
#hkTier .ty i{font-style:normal;display:inline-flex;align-items:center;gap:6px;height:32px;padding:0 10px;border-radius:8px;background:#fff;color:#1b1b22;font-size:12px;font-weight:700;border:1px solid rgba(22,23,26,.12)}
#hkTier .ty img{height:16px;width:auto;max-width:34px;object-fit:contain}
#hkTier .tf{margin:14px 0 0;font-size:12.5px;line-height:1.45;color:var(--mu)}
@media(min-width:1000px){#hkTier .tw{max-width:1020px;padding-top:calc(28px + env(safe-area-inset-top))}#hkTier .tc{grid-template-columns:1.25fr 1fr;align-items:start}#hkTier .tp{padding:26px 24px}}
@media(prefers-reduced-motion:reduce){#hkTier,#hkTier *{animation:none!important;transition:none!important}#hkTier .tr li{opacity:1;transform:none}#hkTier .tm i{transform:none}}

/* kartu Tier di Pengaturan: rata, tanpa gradasi dan glow */
.hkpc{background:#131318!important;border:1px solid rgba(255,255,255,.12)!important;box-shadow:none!important}
.hkpc .t{font-weight:700}
.hkbar i{background:#e11d48!important}
.hkpc button.up{background:#e11d48!important;box-shadow:none!important}
.hkpb,#acc.hkpro::after{background:#e11d48!important;box-shadow:none!important}
`;
})();
