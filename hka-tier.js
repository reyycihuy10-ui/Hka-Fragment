/* hka-tier.js: halaman paket di /tier/ (Pro dan Free).
   Dimuat setelah hka-app.js. proOpen() di hka-app.js menyerahkan tampilan ke window.hkTier;
   data dan aksi bayar diambil dari window.hkTierCtx() yang dibuat di hka-app.js.
   Semua kelas berawalan kt- dan gaya aplikasi direset di dalam #hkTier supaya CSS lain tidak bocor. */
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

/* ikon: kotak 20x20, garis lurus. Warna, garis, dan ukuran diatur lewat CSS (.kt-svg). */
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
  close: 'M5 5l10 10M15 5L5 15',
  bank: 'M2 8l8-5 8 5M4 8v7M8 8v7M12 8v7M16 8v7M2 17h16'
};
const ic = k => '<svg class="kt-svg" viewBox="0 0 20 20" aria-hidden="true"><path d="' + IP[k] + '"/></svg>';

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
  root.setAttribute('aria-label', 'Paket HKA');
  root.tabIndex = -1;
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

const row = (i, k, t, d) =>
  '<div class="kt-row" style="--i:' + i + '"><span class="kt-ic">' + ic(k) + '</span><span class="kt-tx"><span class="kt-rt">' + t + '</span>' + (d ? '<span class="kt-rd">' + d + '</span>' : '') + '</span></div>';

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
    ? '<div class="kt-meter" role="img" aria-label="' + used + ' dari ' + lim + ' pesan AI terpakai"><span style="width:' + Math.min(100, Math.round(used / Math.max(1, lim) * 100)) + '%"></span></div>'
      + '<div class="kt-use">' + num(used) + ' dari ' + num(lim) + ' pesan AI minggu ini. Reset Senin 00.00 WIB.</div>'
    : '';
  const cta = !user ? 'Masuk untuk membeli'
    : pro ? 'Perpanjang ' + p.days + ' hari'
    : ended ? 'Beli lagi'
    : 'Upgrade ke Pro';
  const PI = c.PAYIC || {};
  const chip = (k, n) => '<span class="kt-chip">' + (PI[k] ? '<img class="kt-pi" src="' + PI[k] + '" alt="">' : '') + n + '</span>';
  const bank = '<span class="kt-chip"><svg class="kt-svg kt-sm" viewBox="0 0 20 20" aria-hidden="true"><path d="' + IP.bank + '"/></svg>Bank</span>';

  let n = 0;
  const pr = [
    row(n++, 'chat', num(p.pro.ai) + ' pesan AI per minggu', 'Free: ' + num(p.free.ai) + ' pesan'),
    row(n++, 'models', 'HKA Code (Kilo), GitHub Copilot, Kilo Code, dan AI kustom'),
    row(n++, 'agent', 'Mode Agent', 'Agent bekerja langsung di berkas proyek'),
    row(n++, 'queue', 'Antrean prioritas', 'Permintaan AI didahulukan saat server ramai'),
    row(n++, 'sliders', 'Pengaturan AI lanjutan', 'Temperature, effort, maks token'),
    row(n++, 'perm', 'Izin agent: Bebas, Tanya, Blokir'),
    row(n++, 'banner', 'Banner akun', 'Gambar, GIF, atau video dengan posisi bisa diatur'),
    row(n++, 'folders', 'Banyak proyek', 'Kelola beberapa proyek sekaligus'),
    row(n++, 'exp', 'Export proyek tanpa batas', 'Free: ' + p.free.exp + ' kali per bulan'),
    row(n++, 'disk', 'Penyimpanan ' + fb(p.pro.quota), 'Free: ' + fb(p.free.quota)),
    row(n++, 'hist', 'Backup dan riwayat versi', '5 backup terakhir dan versi tiap berkas'),
    row(n++, 'code', 'Code review, debugging, refactoring, dan analisis keamanan AI'),
    row(n++, 'help', 'Bantuan prioritas', 'Laporanmu ditangani lebih dulu')
  ].join('');
  let m = 0;
  const fr = [
    row(m++, 'chat', num(p.free.ai) + ' pesan AI per minggu', 'Reset Senin 00.00 WIB'),
    row(m++, 'models', 'OpenAI, Claude, Gemini, DeepSeek, Qwen'),
    row(m++, 'agent', 'Mode asisten (chat)'),
    row(m++, 'disk', 'Penyimpanan ' + fb(p.free.quota)),
    row(m++, 'exp', 'Export proyek ' + p.free.exp + ' kali per bulan'),
    row(m++, 'help', 'Bantuan dengan antrean biasa')
  ].join('');

  root.innerHTML =
    '<div class="kt-wrap">'
    + '<div class="kt-top"><div class="kt-h1" role="heading" aria-level="1">Pilih paket HKA</div>'
    +   '<button class="kt-x" data-t="back" aria-label="Tutup">' + ic('close') + '</button></div>'
    + (st.why ? '<div class="kt-note" role="status">' + esc(st.why) + '</div>' : '')
    + '<div class="kt-cards">'
    + '<div class="kt-card kt-pro" style="--c:0">'
    +   '<div class="kt-name"><span class="kt-nm">Pro</span>'
    +     (pro ? '<span class="kt-st">Aktif sampai ' + (T.until ? c.tDate(T.until) : 'selamanya') + '</span>' : ended ? '<span class="kt-st kt-off">Habis ' + c.tDate(T.until) + '</span>' : '')
    +   '</div>'
    +   '<div class="kt-sub">Semua AI dan alat developer</div>'
    +   '<div class="kt-desc">Buka semua model, Mode Agent, banner, banyak proyek, dan penyimpanan ' + fb(p.pro.quota) + '.</div>'
    +   '<button class="kt-btn kt-main" id="hkPay" data-t="' + (user ? 'pay' : 'login') + '">' + cta + '</button>'
    +   '<div class="kt-err" id="hkErr" role="alert" hidden></div>'
    +   (st.opt && st.opt.no ? '<button class="kt-link" data-t="no">' + esc(st.opt.no) + '</button>' : '')
    +   '<div class="kt-price"><span class="kt-big" id="hkTierP">' + idr(p.price) + '</span><span class="kt-per">/ ' + p.days + ' hari</span></div>'
    +   (pro ? meter : '')
    +   '<div class="kt-list">' + pr + '</div>'
    +   '<div class="kt-soon">Segera: sesi terminal tambahan, background tasks, sinkronisasi tambahan.</div>'
    +   '<div class="kt-pay"><span class="kt-pl">Metode pembayaran</span><span class="kt-chips">' + chip('qris', 'QRIS') + chip('gopay', 'GoPay') + chip('dana', 'DANA') + bank + '</span></div>'
    +   '<div class="kt-fine">Dibayar lewat Midtrans. Perpanjang kapan saja, sisa masa aktif ditambah ' + p.days + ' hari. Tanpa langganan otomatis.</div>'
    + '</div>'
    + '<div class="kt-card kt-free" style="--c:1">'
    +   '<div class="kt-name"><span class="kt-nm">Free</span>' + (!pro ? '<span class="kt-st">Paket kamu</span>' : '') + '</div>'
    +   '<div class="kt-sub">Coba HKA</div>'
    +   '<div class="kt-desc">Aktif otomatis untuk semua akun. Saat Pro habis, akun kembali ke paket ini.</div>'
    +   '<button class="kt-btn kt-ghost" disabled>' + (pro ? 'Aktif lagi saat Pro habis' : 'Paket Anda saat ini') + '</button>'
    +   '<div class="kt-price"><span class="kt-big">Rp0</span><span class="kt-per">/ bulan</span></div>'
    +   (!pro ? meter : '')
    +   '<div class="kt-list">' + fr + '</div>'
    + '</div>'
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
    root.classList.add('kt-on');
    root.focus({preventScroll: true});
  });
}
function hide() {
  if (!root) return;
  root.classList.remove('kt-on');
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
#hkTier{--bg:#f6f6f7;--cd:#ffffff;--pc:#fff1f4;--ln:rgba(22,23,26,.14);--tx:#16171a;--mu:#5e626a;--ac:#e11d48;--wk:#e6e6ea;
position:fixed;inset:0;z-index:9999;overflow-y:auto;overscroll-behavior:contain;background:var(--bg);color:var(--tx);
font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;font-size:16px;line-height:1.4;text-align:left;
visibility:hidden;opacity:0;transform:translateY(24px);transition:transform .3s cubic-bezier(.2,.8,.2,1),opacity .2s,visibility 0s .3s}
[data-theme=dark] #hkTier{--bg:#0b0b0e;--cd:#131318;--pc:#1a1418;--ln:rgba(255,255,255,.12);--tx:#f1f1f4;--mu:#9a9aa6;--wk:#2a2a32}
#hkTier:focus{outline:none}
#hkTier.kt-on{visibility:visible;opacity:1;transform:none;transition-delay:0s}
/* reset: buang gaya aplikasi yang bocor ke elemen di dalam halaman ini */
#hkTier div,#hkTier span,#hkTier button,#hkTier img{all:revert;box-sizing:border-box}
#hkTier .kt-wrap{display:block;max-width:560px;margin:0 auto;padding:calc(18px + env(safe-area-inset-top)) 16px calc(48px + env(safe-area-inset-bottom))}
#hkTier .kt-top{display:flex;align-items:flex-start;justify-content:space-between;gap:12px;margin-bottom:22px}
#hkTier .kt-h1{display:block;font-size:26px;line-height:1.2;font-weight:700;letter-spacing:-.02em;padding-top:4px}
#hkTier .kt-x{display:grid;place-items:center;flex:none;width:40px;height:40px;padding:0;border:0;border-radius:50%;background:transparent;color:var(--tx);cursor:pointer;font:inherit}
#hkTier .kt-x:hover{background:var(--wk)}
#hkTier .kt-svg{display:block;width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:butt;stroke-linejoin:miter}
#hkTier .kt-svg.kt-sm{width:16px;height:16px}
#hkTier button:focus-visible{outline:2px solid var(--ac);outline-offset:2px}
#hkTier .kt-note{display:block;margin:0 0 16px;padding:12px 14px;border:1px solid var(--ln);border-radius:14px;background:var(--cd);font-size:14px;line-height:1.45}
#hkTier .kt-cards{display:grid;gap:18px}
#hkTier .kt-card{display:block;padding:24px 20px 26px;border-radius:28px;border:1px solid var(--ln);background:var(--cd);
opacity:0;transform:translateY(14px)}
#hkTier.kt-on .kt-card{animation:ktUp .45s cubic-bezier(.2,.8,.2,1) both;animation-delay:calc(var(--c) * 90ms + 60ms)}
#hkTier .kt-pro{background:var(--pc);border-color:var(--ac)}
@keyframes ktUp{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
#hkTier .kt-name{display:flex;align-items:baseline;justify-content:space-between;gap:10px}
#hkTier .kt-nm{display:block;font-size:24px;font-weight:700;letter-spacing:-.02em}
#hkTier .kt-st{display:block;font-size:13px;color:var(--mu);text-align:right}
#hkTier .kt-st.kt-off{color:var(--ac)}
#hkTier .kt-sub{display:block;margin-top:18px;font-size:19px;line-height:1.3;font-weight:700;letter-spacing:-.01em}
#hkTier .kt-desc{display:block;margin-top:8px;font-size:15px;line-height:1.5;color:var(--mu)}
#hkTier .kt-btn{display:block;width:100%;min-height:52px;margin-top:20px;padding:13px 16px;border:1px solid transparent;border-radius:999px;font:inherit;font-size:16px;font-weight:700;text-align:center;cursor:pointer;transition:transform .12s ease,opacity .15s}
#hkTier .kt-btn:active:not(:disabled){transform:scale(.98)}
#hkTier .kt-main{background:var(--ac);color:#fff}
#hkTier .kt-main:disabled{opacity:.6;cursor:wait}
#hkTier .kt-ghost{background:transparent;color:var(--mu);border-color:var(--ln);cursor:default;font-weight:600}
#hkTier .kt-btn.ld::after{content:"";display:inline-block;width:14px;height:14px;margin-left:8px;border:2px solid rgba(255,255,255,.45);border-top-color:#fff;border-radius:50%;vertical-align:-2px;animation:ktSpin .8s linear infinite}
@keyframes ktSpin{to{transform:rotate(360deg)}}
#hkTier .kt-err{display:block;margin-top:12px;padding:10px 12px;border:1px solid var(--ac);border-radius:12px;font-size:14px;line-height:1.4;color:var(--ac)}
#hkTier .kt-err[hidden]{display:none}
#hkTier .kt-link{display:block;margin:12px auto 0;padding:8px 10px;border:0;background:none;color:var(--mu);font:inherit;font-size:14px;text-decoration:underline;cursor:pointer}
#hkTier .kt-price{display:flex;align-items:baseline;gap:8px;margin-top:24px}
#hkTier .kt-big{display:block;font-size:44px;line-height:1;font-weight:700;letter-spacing:-.03em;font-variant-numeric:tabular-nums;color:var(--tx)}
#hkTier .kt-per{display:block;font-size:15px;color:var(--mu)}
#hkTier .kt-meter{display:block;height:6px;margin-top:18px;border-radius:3px;background:var(--wk);overflow:hidden}
#hkTier .kt-meter span{display:block;height:100%;background:var(--ac);transform-origin:left;animation:ktGrow .7s .3s cubic-bezier(.2,.8,.2,1) both}
@keyframes ktGrow{from{transform:scaleX(0)}}
#hkTier .kt-use{display:block;margin-top:8px;font-size:13px;color:var(--mu)}
#hkTier .kt-list{display:grid;gap:20px;margin-top:26px}
#hkTier .kt-row{display:grid;grid-template-columns:24px 1fr;gap:14px;align-items:start;opacity:0;transform:translateY(8px)}
#hkTier.kt-on .kt-row{animation:ktUp .4s cubic-bezier(.2,.8,.2,1) both;animation-delay:calc(var(--i) * 30ms + 220ms)}
#hkTier .kt-ic{display:grid;place-items:center;height:24px;color:var(--mu)}
#hkTier .kt-pro .kt-ic{color:var(--ac)}
#hkTier .kt-tx{display:block}
#hkTier .kt-rt{display:block;font-size:16px;line-height:1.4;font-weight:500}
#hkTier .kt-rd{display:block;margin-top:2px;font-size:13.5px;line-height:1.4;color:var(--mu)}
#hkTier .kt-soon{display:block;margin-top:22px;font-size:13px;line-height:1.45;color:var(--mu)}
#hkTier .kt-pay{display:block;margin-top:22px}
#hkTier .kt-pl{display:block;margin-bottom:10px;font-size:13px;font-weight:700;color:var(--mu)}
#hkTier .kt-chips{display:flex;flex-wrap:wrap;gap:8px}
#hkTier .kt-chip{display:inline-flex;align-items:center;gap:6px;height:34px;padding:0 12px;border-radius:10px;background:#fff;color:#1b1b22;font-size:13px;font-weight:700;border:1px solid rgba(22,23,26,.12)}
#hkTier .kt-pi{display:block;width:auto;height:16px;max-width:36px;object-fit:contain}
#hkTier .kt-fine{display:block;margin-top:16px;font-size:13px;line-height:1.5;color:var(--mu)}
@media(min-width:1000px){#hkTier .kt-wrap{max-width:1040px;padding-top:calc(32px + env(safe-area-inset-top))}#hkTier .kt-cards{grid-template-columns:1.25fr 1fr;align-items:start;gap:22px}}
@media(prefers-reduced-motion:reduce){#hkTier,#hkTier *{animation:none!important;transition:none!important}#hkTier .kt-card,#hkTier .kt-row{opacity:1;transform:none}}

/* kartu Tier di Pengaturan: rata, tanpa gradasi dan glow */
.hkpc{background:#131318!important;border:1px solid rgba(255,255,255,.12)!important;box-shadow:none!important}
.hkpc .t{font-weight:700}
.hkbar i{background:#e11d48!important}
.hkpc button.up{background:#e11d48!important;box-shadow:none!important}
.hkpb,#acc.hkpro::after{background:#e11d48!important;box-shadow:none!important}
`;
})();
