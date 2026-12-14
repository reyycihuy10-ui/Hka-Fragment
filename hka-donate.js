/* HKA Donasi: modul mandiri dengan router sendiri untuk /donate/*.
   Dimuat setelah hka-app.js. Satu-satunya kaitan ke aplikasi: tombol nav [data-v=donate],
   section #vDon, dan atribut #app[data-view=donate] yang diatur setView(). */
(function () {
'use strict';

var BASE = '/donate';
var FALLBACK = { url: 'https://saweria.co/hkaproduction', handle: 'hkaproduction' };
var QR = { src: '/hka-donate-qr.png', w: 1407, h: 1440 };
var SAW = 'https://saweria.co';
var PRESETS = [5000, 10000, 25000, 50000, 100000];
var DRAFT_KEY = 'hka_donate_draft';

var host = null, app = null;
var cfg = { state: 'loading', url: FALLBACK.url, handle: FALLBACK.handle };
var active = false, curId = null, prevTitle = '';
var draft = { amount: 25000, custom: '', msg: '' };
var qrState = 'loading';
var toastT = 0;

/* ---------- util ---------- */
function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
function rp(n) { try { return 'Rp ' + new Intl.NumberFormat('id-ID').format(n); } catch (e) { return 'Rp ' + n; } }
function ico(d, extra) { return '<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"' + (extra || '') + '>' + d + '</svg>'; }
var IC = {
  heart: '<path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/>',
  qr: '<path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h2v2h-2zM18 14h2v6h-6v-2M14 18h2"/>',
  copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/>',
  down: '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
  share: '<path d="M12 15V4M8 8l4-4 4 4M5 13v5a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-5"/>',
  ext: '<path d="M14 4h6v6M20 4l-9 9M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>',
  back: '<path d="M15 5l-7 7 7 7"/>',
  retry: '<path d="M20 12a8 8 0 1 1-2.5-5.8M20 4v5h-5"/>'
};
function load() { try { var d = JSON.parse(localStorage.getItem(DRAFT_KEY) || 'null'); if (d && typeof d === 'object') { if (PRESETS.indexOf(d.amount) > -1 || d.amount === 0) draft.amount = d.amount; draft.custom = String(d.custom || '').replace(/\D/g, '').slice(0, 9); draft.msg = String(d.msg || '').slice(0, 500); } } catch (e) {} }
function save() { try { localStorage.setItem(DRAFT_KEY, JSON.stringify(draft)); } catch (e) {} }
function amountNow() { if (draft.amount) return draft.amount; var n = parseInt(draft.custom, 10); return n > 0 ? n : 0; }
function apiRoot() { var a = String(window.HKA_API || '').replace(/\/+$/, ''); return a ? (/\/api$/.test(a) ? a : a.replace(/\/hka$/, '') + '/hka/api') : '/hka/api'; }
function okUrl(u) { return typeof u === 'string' && u.indexOf(SAW + '/') === 0 && u.length < 120; }

/* ---------- router mandiri ---------- */
var ROUTES = [
  { id: 'home', path: '/', label: 'Dukung', title: 'Dukung HKA Fragment', lead: 'Donasi satu kali lewat Saweria membantu HKA Fragment terus dikembangkan.', draw: pHome },
  { id: 'qr', path: '/qr/', label: 'QR Code', title: 'QR Code donasi', lead: 'Pindai dengan kamera ponsel. QR ini membuka halaman donasi Saweria hkaproduction.', draw: pQr },
  { id: 'cara', path: '/cara/', label: 'Cara donasi', title: 'Cara donasi', lead: 'Empat langkah, semuanya diselesaikan di halaman Saweria.', draw: pCara },
  { id: 'faq', path: '/faq/', label: 'FAQ', title: 'Pertanyaan seputar donasi', lead: 'Jawaban singkat soal pembayaran, data, dan QR Code.', draw: pFaq }
];
var NOTFOUND = { id: '404', path: '', label: '', title: 'Halaman tidak ditemukan', lead: 'Alamat donasi ini tidak ada.', draw: pMissing };
function href(r) { return BASE + r.path; }
function byId(id) { for (var i = 0; i < ROUTES.length; i++) if (ROUTES[i].id === id) return ROUTES[i]; return null; }
function parse(pathname) {
  var p = String(pathname || '').replace(/\/+$/, '');
  if (p === BASE) return ROUTES[0];
  if (p.indexOf(BASE + '/') !== 0) return null;
  var rest = p.slice(BASE.length) + '/';
  for (var i = 0; i < ROUTES.length; i++) if (ROUTES[i].path === rest) return ROUTES[i];
  return NOTFOUND;
}
function go(id, replace) {
  var r = byId(id) || ROUTES[0], h = href(r);
  if (location.pathname !== h) { try { history[replace ? 'replaceState' : 'pushState'](null, '', h); } catch (e) {} }
  draw(r, true);
}
function sync(focus) {
  if (!active) return;
  draw(parse(location.pathname) || ROUTES[0], focus);
}

/* ---------- gaya ---------- */
var CSS = [
'[data-view=donate] #vDon{display:block}',
'.dn{max-width:1040px;margin:0 auto;padding:12px 16px 56px;color:var(--t1)}',
'.dn *{box-sizing:border-box}',
'.dn a,.dn button,.dn summary,.dn label.dn-chip,.dn select{cursor:pointer}',
'.dn button:disabled{cursor:not-allowed}',
'.dn a:focus-visible,.dn button:focus-visible,.dn summary:focus-visible,.dn input:focus-visible,.dn textarea:focus-visible,.dn-chip:focus-within{outline:2px solid var(--t1);outline-offset:2px}',
'.dn-top{display:grid;gap:6px;padding:8px 0 16px}',
'.dn-top h1{margin:0;outline:none}',
'.dn-lead{margin:0;max-width:60ch;color:var(--t2);font:400 15px/1.5 var(--ui)}',
'.dn-tabs{display:flex;gap:4px;overflow-x:auto;padding:4px;margin:0 0 16px;background:var(--tray);border-radius:12px;scrollbar-width:none}',
'.dn-tabs::-webkit-scrollbar{display:none}',
'.dn-tabs a{flex:1 0 auto;display:grid;place-items:center;min-height:44px;padding:0 16px;border-radius:9px;color:var(--t2);font:500 14px var(--ui);text-decoration:none;white-space:nowrap;transition:background .16s var(--e),color .16s var(--e)}',
'.dn-tabs a:hover{color:var(--t1)}',
'.dn-tabs a[aria-current=page]{background:var(--card);color:var(--t1);box-shadow:0 1px 3px var(--sh)}',
'.dn-grid{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));align-items:start}',
'.dn-cols{display:grid;gap:16px;grid-template-columns:minmax(0,1fr)}',
'.dn-col{display:contents}',
'@media(min-width:760px){.dn-cols{grid-template-columns:repeat(2,minmax(0,1fr));align-items:start}.dn-col{display:grid;gap:16px;min-width:0;align-content:start}}',
'@media(max-width:759px){.dn-o1{order:1}.dn-o2{order:2}.dn-o3{order:3}.dn-o4{order:4}}',
'.dn-card{align-items:stretch!important;gap:14px!important}',
'.dn-card h2{margin:0;font:600 17px/1.3 var(--fig);letter-spacing:-.01em}',
'.dn-card p{margin:0;color:var(--t2);font:400 14px/1.55 var(--ui)}',
'.dn-kick{color:var(--t2);font:500 12px/1 var(--ui);letter-spacing:.02em}',
'.dn-act{display:flex;flex-wrap:wrap;gap:8px}',
'.dn .btn{min-height:44px;text-decoration:none}',
'.dn .btn .i{width:18px;height:18px}',
'.dn-cta{flex:1 1 220px}',
'.dn-field{display:grid;gap:6px}',
'.dn-field[hidden]{display:none}',
'.dn-field label,.dn-lab{font:500 13px var(--ui);color:var(--t1)}',
'.dn-row{display:flex;gap:8px}',
'.dn-in{flex:1;min-width:0;height:44px;padding:0 12px;border-radius:10px;border:1px solid var(--hs);background:var(--card);color:var(--t1);font:400 14px var(--mono)}',
'textarea.dn-in{height:auto;min-height:88px;padding:10px 12px;font:400 14px/1.5 var(--ui);resize:vertical}',
'.dn-skel{display:block;height:44px;border-radius:10px;background:linear-gradient(90deg,var(--tray),var(--hl),var(--tray));background-size:200% 100%;animation:dnSk 1.4s linear infinite}',
'@keyframes dnSk{to{background-position:-200% 0}}',
'.dn-note{font:400 13px/1.5 var(--ui);color:var(--t2)}',
'.dn-warn{padding:10px 12px;border-radius:10px;border:1px solid var(--hs);background:var(--tray);font:400 13px/1.5 var(--ui);color:var(--t1)}',
'.dn-warn[hidden]{display:none}',
'.dn-qrbox{position:relative;width:100%;max-width:340px;margin:0 auto;aspect-ratio:' + QR.w + '/' + QR.h + '}',
'.dn-qrbox.lg{max-width:420px}',
'.dn-qrbox img{display:block;width:100%;height:100%;object-fit:contain;image-rendering:auto}',
'.dn-qrbox img[hidden]{display:none}',
'.dn-qrbox .dn-skel{position:absolute;inset:0;height:auto;border-radius:16px}',
'.dn-qrerr{position:absolute;inset:0;display:grid;place-content:center;justify-items:center;gap:10px;padding:16px;text-align:center;border:1px dashed var(--hs);border-radius:16px;color:var(--t2);font:400 14px/1.5 var(--ui)}',
'.dn-chips{display:flex;flex-wrap:wrap;gap:8px}',
'.dn-chip{position:relative;display:grid;place-items:center;min-height:44px;padding:0 14px;border-radius:10px;border:1px solid var(--hs);background:var(--card);color:var(--t1);font:500 14px var(--ui);transition:background .16s var(--e),color .16s var(--e),border-color .16s var(--e)}',
'.dn-chip:hover{background:var(--tray)}',
'.dn-chip input{position:absolute;inset:0;opacity:0;margin:0;cursor:pointer}',
'.dn-chip.on{background:var(--ink);color:var(--onink);border-color:var(--ink)}',
'.dn-list{margin:0;padding:0;list-style:none;display:grid;gap:12px}',
'.dn-list li{display:grid;grid-template-columns:auto 1fr;gap:12px;align-items:start;font:400 14px/1.55 var(--ui);color:var(--t2)}',
'.dn-list b{color:var(--t1);font-weight:600}',
'.dn-n{display:grid;place-items:center;width:28px;height:28px;border-radius:9px;background:var(--tray);color:var(--t1);font:600 13px var(--ui)}',
'.dn-faq{display:grid;gap:8px}',
'.dn-faq details{border:1px solid var(--hl);border-radius:12px;background:var(--card);overflow:hidden}',
'.dn-faq summary{display:flex;justify-content:space-between;gap:12px;align-items:center;min-height:52px;padding:0 16px;font:500 15px var(--ui);list-style:none}',
'.dn-faq summary::-webkit-details-marker{display:none}',
'.dn-faq summary::after{content:"+";font:400 20px var(--ui);color:var(--t2)}',
'.dn-faq details[open] summary::after{content:"\\2212"}',
'.dn-faq .dn-a{padding:0 16px 16px;font:400 14px/1.6 var(--ui);color:var(--t2)}',
'.dn-links{display:flex;flex-wrap:wrap;gap:0 20px}',
'.dn-links a,.dn-foot a{display:inline-flex;align-items:center;min-height:44px}',
'.dn-links a,.dn-a a,.dn-foot a{color:var(--t1);text-underline-offset:3px}',
'.dn-foot{margin-top:24px;padding-top:8px;border-top:1px solid var(--hl);display:flex;flex-wrap:wrap;gap:0 16px;align-items:center;justify-content:space-between;font:400 13px/1.5 var(--ui);color:var(--t2)}',
'.dn-toast{position:fixed;left:50%;bottom:calc(24px + env(safe-area-inset-bottom,0px));transform:translate(-50%,8px);max-width:calc(100% - 32px);padding:10px 16px;border-radius:10px;background:var(--ink);color:var(--onink);font:500 14px var(--ui);opacity:0;pointer-events:none;transition:opacity .18s var(--e),transform .18s var(--e);z-index:90}',
'.dn-toast.on{opacity:1;transform:translate(-50%,0)}',
'@media(max-width:520px){.dn{padding:8px 12px 48px}.dn-cta{flex-basis:100%}.dn-row{flex-direction:column}.dn-row .dn-in{flex:0 0 auto;width:100%}.dn-row .btn{width:100%}}',
'@media(prefers-reduced-motion:reduce){.dn *{animation:none!important;transition:none!important}}'
].join('\n');

/* ---------- potongan tampilan ---------- */
function linkField(id) {
  if (cfg.state === 'loading') return '<span class="dn-skel" role="status" aria-label="Memuat tautan donasi"></span>';
  return '<div class="dn-row"><input class="dn-in" id="' + id + '" type="text" readonly value="' + esc(cfg.url) + '" aria-label="Tautan donasi Saweria">' +
    '<button class="btn sec" type="button" data-act="copy-link" aria-label="Salin tautan donasi">' + ico(IC.copy) + '<span>Salin</span></button></div>' +
    (cfg.state === 'error' ? '<p class="dn-note">Server tidak menjawab, jadi tautan bawaan dipakai.</p>' : '');
}
function qrBlock(lg) {
  var alt = 'QR Code donasi Saweria ' + cfg.handle + ', dibaca sebagai ' + cfg.url;
  return '<div class="dn-qrbox' + (lg ? ' lg' : '') + '" data-qr>' +
    (qrState === 'loading' ? '<span class="dn-skel" role="status" aria-label="Memuat QR Code"></span>' : '') +
    (qrState === 'error' ? '<div class="dn-qrerr" role="alert"><span>QR Code gagal dimuat.</span><button class="btn sec" type="button" data-act="qr-retry">' + ico(IC.retry) + '<span>Muat ulang QR</span></button><a href="' + esc(cfg.url) + '" target="_blank" rel="noopener noreferrer">Buka tautan Saweria</a></div>' : '') +
    '<img src="' + QR.src + '" width="' + QR.w + '" height="' + QR.h + '" alt="' + esc(alt) + '" decoding="async"' + (qrState === 'ok' ? '' : ' hidden') + (lg ? ' fetchpriority="high"' : '') + ' data-qrimg></div>';
}
function openBtn(cls) {
  return '<a class="btn ink ' + (cls || '') + '" href="' + esc(cfg.url) + '" target="_blank" rel="noopener noreferrer" data-act="open">' + ico(IC.heart) + '<span>Donasi lewat Saweria</span></a>';
}
function qrTools() {
  return '<div class="dn-act"><a class="btn sec" href="' + QR.src + '" download="hka-donasi-qr.png">' + ico(IC.down) + '<span>Unduh QR</span></a>' +
    (navigator.share ? '<button class="btn sec" type="button" data-act="share">' + ico(IC.share) + '<span>Bagikan</span></button>' : '') + '</div>';
}
function offlineBanner() { return '<p class="dn-warn" data-off role="status"' + (navigator.onLine === false ? '' : ' hidden') + '>Kamu sedang offline. Tautan Saweria baru bisa dibuka setelah tersambung.</p>'; }
function chips() {
  var h = '';
  PRESETS.forEach(function (n) {
    var on = draft.amount === n;
    h += '<label class="dn-chip' + (on ? ' on' : '') + '"><input type="radio" name="dnAmt" value="' + n + '"' + (on ? ' checked' : '') + '>' + rp(n) + '</label>';
  });
  h += '<label class="dn-chip' + (draft.amount === 0 ? ' on' : '') + '"><input type="radio" name="dnAmt" value="0"' + (draft.amount === 0 ? ' checked' : '') + '>Nominal lain</label>';
  return h;
}

/* ---------- halaman ---------- */
function pHome() {
  var a = '<section class="cd dn-card dn-o1" aria-labelledby="dnA"><span class="dn-kick">Donasi satu kali</span><h2 id="dnA">Dukung lewat halaman Saweria</h2>' +
    '<p>Kamu memilih nominal, metode bayar, dan menulis pesan langsung di Saweria. Pembayaran tidak lewat server HKA.</p>' +
    offlineBanner() +
    '<div class="dn-act">' + openBtn('dn-cta') + '<a class="btn sec" href="' + BASE + '/qr/" data-dr="qr">' + ico(IC.qr) + '<span>Lihat QR Code</span></a></div>' +
    '<div class="dn-field" data-link="dnLink"><span class="dn-lab">Tautan donasi</span>' + linkField('dnLink') + '</div></section>';
  var q = '<section class="cd dn-card dn-o2" aria-labelledby="dnQ"><span class="dn-kick">Pindai dari ponsel lain</span><h2 id="dnQ">QR Code</h2>' + qrBlock(false) + qrTools() + '</section>';
  return '<div class="dn-cols"><div class="dn-col">' + a + pPrep() + '</div><div class="dn-col">' + q + pFacts() + '</div></div>';
}
function pPrep() {
  var n = amountNow();
  return '<section class="cd dn-card dn-o3" aria-labelledby="dnP"><span class="dn-kick">Opsional</span><h2 id="dnP">Siapkan nominal dan pesan</h2>' +
    '<p>Pilih angka dan tulis pesan di sini, lalu salin dan tempel di formulir Saweria.</p>' +
    '<fieldset style="border:0;margin:0;padding:0;min-width:0"><legend class="dn-lab" style="padding:0 0 8px">Nominal</legend><div class="dn-chips" data-chips>' + chips() + '</div></fieldset>' +
    '<div class="dn-field" data-custom' + (draft.amount === 0 ? '' : ' hidden') + '><label for="dnCus">Nominal lain (Rp)</label><input class="dn-in" id="dnCus" type="text" inputmode="numeric" autocomplete="off" placeholder="Contoh: 15000" value="' + esc(draft.custom) + '"></div>' +
    '<div class="dn-act"><button class="btn sec" type="button" data-act="copy-amt"' + (n ? '' : ' disabled') + '>' + ico(IC.copy) + '<span data-amtlab>' + (n ? 'Salin ' + rp(n) : 'Isi nominal dulu') + '</span></button></div>' +
    '<div class="dn-field"><label for="dnMsg">Pesan untuk developer</label><textarea class="dn-in" id="dnMsg" rows="3" placeholder="Tulis pesan dukunganmu">' + esc(draft.msg) + '</textarea></div>' +
    '<div class="dn-act"><button class="btn sec" type="button" data-act="copy-msg">' + ico(IC.copy) + '<span>Salin pesan</span></button></div>' +
    '<p class="dn-note">Disimpan hanya di perangkat ini.</p></section>';
}
function pFacts() {
  return '<section class="cd dn-card dn-o4" aria-labelledby="dnF"><span class="dn-kick">Sebelum membayar</span><h2 id="dnF">Yang perlu kamu tahu</h2>' +
    '<ul class="dn-list">' +
    '<li><span class="dn-n" aria-hidden="true">1</span><span><b>Pembayaran diproses Saweria.</b> HKA tidak menerima atau menyimpan data kartu, e-wallet, maupun rekening kamu.</span></li>' +
    '<li><span class="dn-n" aria-hidden="true">2</span><span><b>Metode bayar.</b> Saweria umumnya menyediakan QRIS, GoPay, OVO, DANA, LinkAja, dan transfer bank. Daftar yang tampil mengikuti Saweria.</span></li>' +
    '<li><span class="dn-n" aria-hidden="true">3</span><span><b>Nominal dan biaya.</b> Batas jumlah serta potongan biaya mengikuti ketentuan Saweria. Cek di halaman pembayaran.</span></li>' +
    '<li><span class="dn-n" aria-hidden="true">4</span><span><b>Periksa alamat.</b> Pastikan browser menampilkan <b>saweria.co/' + esc(cfg.handle) + '</b> sebelum membayar.</span></li></ul></section>';
}
function pQr() {
  return '<div class="dn-grid"><section class="cd dn-card" aria-labelledby="dnQ2"><h2 id="dnQ2">Pindai untuk membuka Saweria</h2>' + qrBlock(true) + qrTools() +
    '<div class="dn-act">' + openBtn('dn-cta') + '</div></section>' +
    '<section class="cd dn-card" aria-labelledby="dnQ3"><h2 id="dnQ3">Cara memindai</h2><ul class="dn-list">' +
    '<li><span class="dn-n" aria-hidden="true">1</span><span>Buka kamera ponsel atau aplikasi pemindai QR.</span></li>' +
    '<li><span class="dn-n" aria-hidden="true">2</span><span>Arahkan ke QR Code sampai muncul tautan <b>saweria.co/' + esc(cfg.handle) + '</b>.</span></li>' +
    '<li><span class="dn-n" aria-hidden="true">3</span><span>Ketuk tautan, lalu lanjutkan donasi di halaman Saweria.</span></li></ul>' +
    '<p class="dn-note">Tidak terbaca? Naikkan kecerahan layar, dekatkan kamera, atau pakai tautan donasi di bawah.</p>' +
    '<div class="dn-field" data-link="dnLink2"><span class="dn-lab">Tautan donasi</span>' + linkField('dnLink2') + '</div>' + offlineBanner() + '</section></div>';
}
function pCara() {
  return '<div class="dn-grid"><section class="cd dn-card" aria-labelledby="dnC"><h2 id="dnC">Langkah donasi</h2><ul class="dn-list">' +
    '<li><span class="dn-n" aria-hidden="true">1</span><span><b>Buka halaman donasi.</b> Ketuk tombol Donasi lewat Saweria, atau pindai QR Code.</span></li>' +
    '<li><span class="dn-n" aria-hidden="true">2</span><span><b>Isi nama dan pesan.</b> Tempel pesan yang sudah kamu siapkan kalau mau.</span></li>' +
    '<li><span class="dn-n" aria-hidden="true">3</span><span><b>Tentukan nominal dan metode bayar.</b> Pilih dari opsi yang ditampilkan Saweria.</span></li>' +
    '<li><span class="dn-n" aria-hidden="true">4</span><span><b>Selesaikan pembayaran.</b> Ikuti instruksi di aplikasi atau halaman metode yang kamu pilih.</span></li></ul>' +
    '<div class="dn-act">' + openBtn('dn-cta') + '</div>' + offlineBanner() + '</section>' +
    '<section class="cd dn-card" aria-labelledby="dnC2"><h2 id="dnC2">Informasi dari Saweria</h2>' +
    '<p>Ketentuan pembayaran, biaya, dan privasi ditetapkan Saweria. Baca sebelum donasi.</p>' +
    '<div class="dn-links"><a href="' + SAW + '/terms" target="_blank" rel="noopener noreferrer">Syarat dan Ketentuan</a><a href="' + SAW + '/privacy" target="_blank" rel="noopener noreferrer">Kebijakan Privasi</a><a href="' + SAW + '/faq" target="_blank" rel="noopener noreferrer">FAQ Saweria</a></div>' +
    '</section></div>';
}
var FAQ = [
  ['Ke mana donasi saya masuk?', 'Ke akun Saweria <b>hkaproduction</b>. HKA Fragment hanya menampilkan tautan dan QR Code, pembayarannya terjadi di Saweria.'],
  ['Apakah HKA menyimpan data pembayaran saya?', 'Tidak. HKA tidak memproses pembayaran dan tidak menerima data kartu, e-wallet, atau rekening. Semua itu ditangani Saweria dan penyedia pembayaran yang kamu pilih.'],
  ['Apakah ada biaya tambahan?', 'Rincian biaya mengikuti ketentuan Saweria. Periksa di halaman pembayaran sebelum menyelesaikan donasi.'],
  ['Bisakah donasi dibatalkan atau dikembalikan?', 'Kebijakan pengembalian dana ditentukan Saweria dan penyedia pembayaran. Baca Syarat dan Ketentuan Saweria atau hubungi dukungan Saweria.'],
  ['QR Code tidak terbaca, bagaimana?', 'Naikkan kecerahan layar, dekatkan kamera, dan pastikan QR tidak terpotong. Kalau tetap gagal, pakai tombol Donasi lewat Saweria atau salin tautannya.'],
  ['Bagaimana memastikan tautannya benar?', 'Alamat yang benar adalah <b>saweria.co/hkaproduction</b>. Cek alamat di bilah browser sebelum memasukkan data pembayaran.']
];
function pFaq() {
  var h = '<div class="dn-faq">';
  FAQ.forEach(function (f, i) { h += '<details' + (i === 0 ? ' open' : '') + '><summary>' + esc(f[0]) + '</summary><div class="dn-a">' + f[1] + '</div></details>'; });
  return h + '</div><div class="dn-act" style="margin-top:16px">' + openBtn() + '</div>' + offlineBanner();
}
function pMissing() {
  return '<section class="cd dn-card" role="alert"><h2>Alamat tidak dikenal</h2><p>Bagian donasi yang kamu minta tidak ada. Kembali ke halaman utama donasi.</p>' +
    '<div class="dn-act"><a class="btn ink" href="' + BASE + '/" data-dr="home">' + ico(IC.back) + '<span>Ke halaman donasi</span></a></div></section>';
}

/* ---------- render ---------- */
function draw(r, focus) {
  if (!host) return;
  var first = curId === null;
  curId = r.id;
  var tabs = ROUTES.map(function (t) { return '<a href="' + href(t) + '" data-dr="' + t.id + '"' + (t.id === r.id ? ' aria-current="page"' : '') + '>' + esc(t.label) + '</a>'; }).join('');
  host.innerHTML = '<div class="dn"><header class="dn-top"><h1 id="dnH" tabindex="-1">' + esc(r.title) + '</h1><p class="dn-lead">' + esc(r.lead) + '</p></header>' +
    (r.id === '404' ? '' : '<nav class="dn-tabs" aria-label="Bagian donasi">' + tabs + '</nav>') +
    '<div class="dn-body">' + r.draw() + '</div>' +
    '<footer class="dn-foot"><span>Pembayaran diproses oleh Saweria.</span><span><a href="' + SAW + '/terms" target="_blank" rel="noopener noreferrer">Ketentuan Saweria</a></span></footer>' +
    '<div class="dn-toast" id="dnToast" role="status" aria-live="polite"></div></div>';
  document.title = r.title + ' | Hka Fragment';
  host.scrollTop = 0;
  if (focus && !first) { var h = host.querySelector('#dnH'); if (h) h.focus({ preventScroll: true }); }
  var img = host.querySelector('[data-qrimg]');
  if (img) bindImg(img);
}
function bindImg(img) {
  if (qrState === 'ok') { img.hidden = false; return; }
  img.onload = function () { qrState = 'ok'; repaintQr(); };
  img.onerror = function () { qrState = 'error'; repaintQr(); };
  if (img.complete && img.naturalWidth > 0) { qrState = 'ok'; repaintQr(); }
}
function repaintQr() {
  if (!host) return;
  var boxes = host.querySelectorAll('[data-qr]');
  Array.prototype.forEach.call(boxes, function (b) {
    var lg = b.classList.contains('lg'), t = document.createElement('div');
    t.innerHTML = qrBlock(lg);
    var n = t.firstChild; b.parentNode.replaceChild(n, b);
    var im = n.querySelector('[data-qrimg]'); if (im && qrState === 'loading') bindImg(im);
  });
}
function repaintLinks() {
  if (!host) return;
  Array.prototype.forEach.call(host.querySelectorAll('[data-link]'), function (f) {
    f.innerHTML = '<span class="dn-lab">Tautan donasi</span>' + linkField(f.getAttribute('data-link'));
  });
  Array.prototype.forEach.call(host.querySelectorAll('a[data-act=open]'), function (a) { a.href = cfg.url; });
}

/* ---------- aksi ---------- */
function toast(m) {
  var t = host && host.querySelector('#dnToast'); if (!t) return;
  t.textContent = m; t.classList.add('on'); clearTimeout(toastT);
  toastT = setTimeout(function () { t.classList.remove('on'); }, 2200);
}
function copy(text, ok) {
  function fb() {
    try { var ta = document.createElement('textarea'); ta.value = text; ta.setAttribute('readonly', ''); ta.style.cssText = 'position:fixed;top:0;left:0;opacity:0'; document.body.appendChild(ta); ta.select(); var r = document.execCommand('copy'); ta.remove(); toast(r ? ok : 'Gagal menyalin. Salin manual.'); } catch (e) { toast('Gagal menyalin. Salin manual.'); }
  }
  if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(function () { toast(ok); }, fb); else fb();
}
function refreshAmt() {
  var b = host && host.querySelector('[data-act=copy-amt]'); if (!b) return;
  var n = amountNow(); b.disabled = !n;
  var l = b.querySelector('[data-amtlab]'); if (l) l.textContent = n ? 'Salin ' + rp(n) : 'Isi nominal dulu';
}
function onClick(e) {
  var t = e.target; if (!t || !t.closest) return;
  var a = t.closest('a[data-dr]');
  if (a && !(e.metaKey || e.ctrlKey || e.shiftKey || e.button === 1)) { e.preventDefault(); go(a.getAttribute('data-dr')); return; }
  var b = t.closest('[data-act]'); if (!b) return;
  var act = b.getAttribute('data-act');
  if (act === 'copy-link') copy(cfg.url, 'Tautan disalin');
  else if (act === 'copy-amt') { var n = amountNow(); if (n) copy(String(n), 'Nominal ' + rp(n) + ' disalin'); }
  else if (act === 'copy-msg') { if (!draft.msg.trim()) toast('Tulis pesan dulu'); else copy(draft.msg, 'Pesan disalin'); }
  else if (act === 'qr-retry') { qrState = 'loading'; repaintQr(); var im = host.querySelector('[data-qrimg]'); if (im) { im.src = QR.src + '?r=' + Date.now(); } }
  else if (act === 'share') {
    if (!navigator.share) return;
    navigator.share({ title: 'Dukung HKA Fragment', text: 'Donasi untuk HKA Fragment lewat Saweria', url: cfg.url }).catch(function (err) { if (err && err.name !== 'AbortError') toast('Gagal membagikan'); });
  } else if (act === 'open' && navigator.onLine === false) { toast('Kamu sedang offline'); }
}
function onChange(e) {
  var t = e.target;
  if (t.name === 'dnAmt') {
    draft.amount = parseInt(t.value, 10) || 0; save();
    Array.prototype.forEach.call(host.querySelectorAll('.dn-chip'), function (c) { var i = c.querySelector('input'); c.classList.toggle('on', i.checked); });
    var cu = host.querySelector('[data-custom]'); if (cu) { cu.hidden = draft.amount !== 0; if (draft.amount === 0) { var f = cu.querySelector('input'); if (f) f.focus(); } }
    refreshAmt();
  }
}
function onInput(e) {
  var t = e.target;
  if (t.id === 'dnCus') { var v = t.value.replace(/\D/g, '').slice(0, 9); if (v !== t.value) t.value = v; draft.custom = v; save(); refreshAmt(); }
  else if (t.id === 'dnMsg') { draft.msg = t.value.slice(0, 500); save(); }
}
function syncOnline() {
  if (!host) return;
  Array.prototype.forEach.call(host.querySelectorAll('[data-off]'), function (p) { p.hidden = navigator.onLine !== false; });
}

/* ---------- config ---------- */
function fetchCfg() {
  cfg.state = 'loading';
  var ctl = typeof AbortController === 'function' ? new AbortController() : null, to = setTimeout(function () { if (ctl) ctl.abort(); }, 6000);
  fetch(apiRoot() + '/donate/config', { headers: { Accept: 'application/json' }, signal: ctl ? ctl.signal : undefined })
    .then(function (r) { if (!r.ok) throw new Error('http ' + r.status); return r.json(); })
    .then(function (j) { if (!okUrl(j && j.url)) throw new Error('config'); cfg.url = j.url; cfg.handle = String(j.handle || FALLBACK.handle).replace(/[^a-z0-9_.-]/gi, '').slice(0, 40) || FALLBACK.handle; cfg.state = 'ok'; })
    .catch(function () { cfg.url = FALLBACK.url; cfg.handle = FALLBACK.handle; cfg.state = 'error'; })
    .then(function () { clearTimeout(to); repaintLinks(); });
}

/* ---------- siklus hidup ---------- */
function enter() {
  if (active) return;
  active = true; prevTitle = document.title;
  draw(parse(location.pathname) || ROUTES[0], false);
}
function leave() {
  if (!active) return;
  active = false; curId = null; document.title = prevTitle || 'Hka Fragment';
}
function init() {
  app = document.getElementById('app'); host = document.getElementById('vDon');
  if (!app || !host) { console.error('hka-donate: #app atau #vDon tidak ada'); return; }
  load();
  var st = document.createElement('style'); st.id = 'hka-donate-css'; st.textContent = CSS; document.head.appendChild(st);
  host.addEventListener('click', onClick); host.addEventListener('change', onChange); host.addEventListener('input', onInput);
  addEventListener('popstate', function () { if (!parse(location.pathname)) return; if (!active && app.dataset.view !== 'donate') return; sync(true); });
  addEventListener('online', syncOnline); addEventListener('offline', syncOnline);
  new MutationObserver(function () { if (app.dataset.view === 'donate') enter(); else leave(); }).observe(app, { attributes: true, attributeFilter: ['data-view'] });
  window.hkaDonate = { open: function (id) { var nb = document.querySelector('#nv [data-v=donate]'); if (app.dataset.view !== 'donate' && nb) nb.click(); Promise.resolve().then(function () { go(id || 'home'); }); }, route: function () { return curId; }, routes: ROUTES.map(function (r) { return href(r); }) };
  fetchCfg();
  if (app.dataset.view === 'donate') enter();
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
