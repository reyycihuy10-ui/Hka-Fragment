/* hka-media.js — format lampiran AI (prioritas 1-2), thumbnail ikon gambar/video,
   pratinjau HTML yang menautkan berkas editor (css/js/modul/gambar), info viewer.
   Dimuat SETELAH hka-app.js. Memakai: F, BIN, HOME, cur, flush, toast, fmt, AT, aiAtR, aiImg, aiUC, aiPick, files, bRun, pvShim. */
(() => {
'use strict';
const $q = s => document.querySelector(s);
const ext = n => (String(n).split('.').pop() || '').toLowerCase();
const u8 = async f => new Uint8Array(await f.arrayBuffer());
const tdec = (b, e) => new TextDecoder(e || 'utf-8').decode(b);
const cap = (t, n) => t.length > n ? t.slice(0, n) + '\n…(dipotong)' : t;
const dur = s => { s = Math.max(0, Math.round(s || 0)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
const dirOf = p => p.slice(0, p.lastIndexOf('/'));
const txtItem = (f, t, n) => ({ k: 'txt', n: n || f.name, b: cap(t, 60000) });
const b64 = s => { const b = new TextEncoder().encode(s); let r = ''; for (let i = 0; i < b.length; i += 8192) r += String.fromCharCode.apply(null, b.subarray(i, i + 8192)); return btoa(r); };
const b64u = u => { let r = ''; for (let i = 0; i < u.length; i += 8192) r += String.fromCharCode.apply(null, u.subarray(i, i + 8192)); return btoa(r); };
const LB = {};
const lib = u => LB[u] || (LB[u] = new Promise((ok, no) => { const s = document.createElement('script'); s.src = u; s.onload = ok; s.onerror = () => { delete LB[u]; no(Error('Gagal memuat pustaka dari CDN, cek internet')); }; document.head.appendChild(s); }));

/* ================= ZIP kecil (Blob) ================= */
async function zlist(b) {
  const n = b.size, t = new Uint8Array(await b.slice(Math.max(0, n - 66000), n).arrayBuffer()), v = new DataView(t.buffer);
  let e = -1; for (let i = t.length - 22; i >= 0; i--) if (v.getUint32(i, true) === 0x06054b50) { e = i; break; }
  if (e < 0) throw Error('Bukan berkas ZIP');
  const c = v.getUint16(e + 10, true), cs = v.getUint32(e + 12, true), co = v.getUint32(e + 16, true);
  const cd = new Uint8Array(await b.slice(co, co + cs).arrayBuffer()), d = new DataView(cd.buffer), out = []; let o = 0;
  for (let i = 0; i < c && o + 46 <= cd.length; i++) {
    if (d.getUint32(o, true) !== 0x02014b50) break;
    const nl = d.getUint16(o + 28, true), el = d.getUint16(o + 30, true), cm = d.getUint16(o + 32, true), name = tdec(cd.subarray(o + 46, o + 46 + nl));
    out.push({ name, m: d.getUint16(o + 10, true), cz: d.getUint32(o + 20, true), size: d.getUint32(o + 24, true), lo: d.getUint32(o + 42, true), dir: name.endsWith('/') });
    o += 46 + nl + el + cm;
  }
  return out;
}
async function zget(b, x) {
  if (x.m !== 0 && x.m !== 8) throw Error('Kompresi ZIP tidak didukung');
  const h = new DataView(await b.slice(x.lo, x.lo + 30).arrayBuffer()), s = x.lo + 30 + h.getUint16(26, true) + h.getUint16(28, true), r = b.slice(s, s + x.cz);
  const bl = x.m === 0 ? r : await new Response(r.stream().pipeThrough(new DecompressionStream('deflate-raw'))).blob();
  return new Uint8Array(await bl.arrayBuffer());
}

/* ================= ekstraksi teks ================= */
const NM = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" };
const ent = s => s.replace(/&(#x?[0-9a-f]+|amp|lt|gt|quot|apos);/gi, (m, g) => { const k = g.toLowerCase(); if (NM[k]) return NM[k]; try { return k[1] === 'x' ? String.fromCodePoint(parseInt(k.slice(2), 16)) : String.fromCodePoint(+k.slice(1)); } catch (e) { return ''; } });
const num = s => +(String(s).match(/(\d+)\.\w+$/) || [0, 0])[1];
const TXE = /\.(txt|md|json|js|mjs|ts|tsx|jsx|css|html?|xml|ya?ml|py|csv|tsv|sql|ini|cfg|toml|sh|java|kt|php|c|h|cpp|rb|go|rs|svg|log|gradle|properties)$/i;

function strs(b, min = 6, max = 30000) {
  const a = tdec(b, 'latin1').match(new RegExp('[\\x20-\\x7e\\t]{' + min + ',}', 'g')) || [];
  const w = tdec(b, 'utf-16le').match(new RegExp('[\\x20-\\x7e\\u00a0-\\u024f]{' + min + ',}', 'g')) || [];
  const seen = new Set(), out = []; let n = 0;
  for (const s of [...a, ...w]) { const t = s.trim(); if (t.length < min || seen.has(t)) continue; seen.add(t); out.push(t); n += t.length + 1; if (n > max) break; }
  return out.join('\n');
}
function binNote(f, e, b) {
  let o = '[Ringkasan berkas biner ' + f.name + ' (' + e + ', ' + fmt(f.size) + '). Teks yang terbaca dari isinya, bisa tidak lengkap.]\n';
  if (tdec(b.subarray(0, 15), 'latin1') === 'SQLite format 3') {
    const pg = new DataView(b.buffer, b.byteOffset).getUint16(16); o += 'SQLite, ukuran halaman ' + (pg === 1 ? 65536 : pg) + '. Skema:\n';
    const sc = tdec(b, 'latin1').match(/CREATE (?:TABLE|VIEW|INDEX)[^\0]{8,600}/g) || []; o += [...new Set(sc.map(s => s.split(/[\r\0]/)[0]))].slice(0, 80).join('\n') + '\n\nTeks lain:\n';
  }
  return cap(o + strs(b), 30000);
}
function rtf(s) {
  for (let i = 0; i < 4; i++) s = s.replace(/\{\\(?:fonttbl|colortbl|stylesheet|info|pict|header|footer)\b[^{}]*(?:\{[^{}]*\}[^{}]*)*\}/g, '');
  return s.replace(/\\'([0-9a-f]{2})/gi, (m, h) => String.fromCharCode(parseInt(h, 16))).replace(/\{\\\*[^{}]*\}/g, '').replace(/\\(par|line)\b ?/g, '\n').replace(/\\tab\b ?/g, '\t').replace(/\\u(-?\d+)\??/g, (m, n) => String.fromCharCode(+n < 0 ? +n + 65536 : +n)).replace(/\\[a-z]+-?\d* ?/gi, '').replace(/[{}]/g, '').replace(/\\(.)/g, '$1').trim();
}
const col = r => { let n = 0; for (const ch of r.replace(/\d+/g, '')) n = n * 26 + ch.charCodeAt(0) - 64; return n - 1; };

async function arcText(f, list, get) {
  let o = 'Arsip ' + f.name + ' (' + fmt(f.size) + ', ' + list.length + ' entri)\n' + list.slice(0, 150).map(x => (x.dir ? '[dir] ' : '') + x.name + (x.dir ? '' : ' (' + fmt(x.size) + ')')).join('\n');
  if (list.length > 150) o += '\n… dan ' + (list.length - 150) + ' lainnya';
  let n = 0;
  for (const x of list) {
    if (x.dir || !TXE.test(x.name) || x.size > 2e5 || n >= 6) continue;
    try { const t = tdec(await get(x)); if (t.includes('\0')) continue; o += '\n\n=== ' + x.name + ' ===\n' + cap(t, 12000); n++; } catch (e) { /* lewati */ }
    if (o.length > 55000) break;
  }
  return o;
}
async function zipAny(f, e) {
  let en; try { en = await zlist(f); } catch (x) { return txtItem(f, binNote(f, e, await u8(f))); }
  const N = n => en.find(x => x.name === n), T = async x => tdec(await zget(f, x));
  if (N('word/document.xml')) {
    const x = await T(N('word/document.xml'));
    return txtItem(f, ent(x.replace(/<w:tab\/>/g, '\t').replace(/<\/w:p>|<w:br\/>/g, '\n').replace(/<[^>]+>/g, '')));
  }
  if (N('ppt/presentation.xml')) {
    let o = ''; const sl = en.filter(x => /^ppt\/slides\/slide\d+\.xml$/.test(x.name)).sort((a, b) => num(a.name) - num(b.name));
    for (const s of sl) {
      o += '## Slide ' + num(s.name) + '\n' + ent((await T(s)).replace(/<\/a:p>/g, '\n').replace(/<[^>]+>/g, '')).trim() + '\n';
      const nt = N('ppt/notesSlides/notesSlide' + num(s.name) + '.xml'); if (nt) { const t = ent((await T(nt)).replace(/<\/a:p>/g, '\n').replace(/<[^>]+>/g, '')).trim(); if (t) o += 'Catatan: ' + t + '\n'; }
      o += '\n';
    }
    return txtItem(f, o);
  }
  if (N('xl/workbook.xml')) {
    const ss = N('xl/sharedStrings.xml') ? [...(await T(N('xl/sharedStrings.xml'))).matchAll(/<si>([\s\S]*?)<\/si>/g)].map(m => ent(m[1].replace(/<rPh[\s\S]*?<\/rPh>/g, '').replace(/<[^>]+>/g, ''))) : [];
    const nm = [...(await T(N('xl/workbook.xml'))).matchAll(/<sheet [^>]*?name="([^"]*)"/g)].map(m => ent(m[1]));
    const sh = en.filter(x => /^xl\/worksheets\/sheet\d+\.xml$/.test(x.name)).sort((a, b) => num(a.name) - num(b.name)); let o = '';
    for (let i = 0; i < sh.length && o.length < 58000; i++) {
      o += '## Sheet ' + (nm[i] || i + 1) + '\n'; let rn = 0;
      for (const r of (await T(sh[i])).matchAll(/<row[^>]*>([\s\S]*?)<\/row>/g)) {
        if (++rn > 1000) { o += '… (baris dipotong)\n'; break; }
        const cells = [];
        for (const c of r[1].matchAll(/<c ([^>]*?)(?:\/>|>([\s\S]*?)<\/c>)/g)) {
          const rf = (c[1].match(/\br="([A-Z]+\d+)"/) || [])[1], ty = (c[1].match(/\bt="(\w+)"/) || [])[1], body = c[2] || '';
          let v = (body.match(/<v>([\s\S]*?)<\/v>/) || [])[1];
          if (ty === 's') v = ss[+v]; else if (ty === 'inlineStr') v = ent(body.replace(/<[^>]+>/g, '')); else if (v != null) v = ent(v);
          if (rf && v != null) cells[col(rf)] = v;
        }
        o += Array.from(cells, x => x == null ? '' : x).join('\t') + '\n';
      }
      o += '\n';
    }
    return txtItem(f, o);
  }
  const sb = N('xl/sharedStrings.bin');
  if (sb) return txtItem(f, '[xlsb: teks dari tabel string]\n' + strs(await zget(f, sb)));
  if (N('content.xml') && N('mimetype')) {
    const x = await T(N('content.xml'));
    return txtItem(f, ent(x.replace(/<\/text:p>|<\/text:h>|<\/table:table-row>|<text:line-break\/>/g, '\n').replace(/<\/table:table-cell>|<text:tab\/>/g, '\t').replace(/<[^>]+>/g, '')));
  }
  const pg = en.filter(x => /\.fpage$/i.test(x.name)).sort((a, b) => num(a.name) - num(b.name));
  if (pg.length) { let o = ''; for (const p of pg) o += '## Halaman ' + num(p.name) + '\n' + [...(await T(p)).matchAll(/UnicodeString="([^"]*)"/g)].map(m => ent(m[1])).join(' ') + '\n\n'; return txtItem(f, o); }
  if (N('META-INF/container.xml') || e === 'epub') {
    let o = ''; const ch = en.filter(x => /\.(x?html?)$/i.test(x.name) && !/nav\.x?html?$/i.test(x.name)).sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    for (const c of ch) { o += ent((await T(c)).replace(/<(script|style)[\s\S]*?<\/\1>/gi, '').replace(/<\/(p|div|h\d|li|tr|br)>|<br\s*\/?>/gi, '\n').replace(/<[^>]+>/g, '')).replace(/\n{3,}/g, '\n\n').trim() + '\n\n'; if (o.length > 58000) break; }
    return txtItem(f, o);
  }
  const pv = en.filter(x => /(^|\/)(preview(-micro|-web)?|thumbnail)\.(jpe?g|png)$/i.test(x.name)).sort((a, b) => b.size - a.size)[0];
  if (pv) { const b = await zget(f, pv); return aiImg(new File([b], f.name + '.' + ext(pv.name), { type: /png$/i.test(pv.name) ? 'image/png' : 'image/jpeg' })); }
  return txtItem(f, await arcText(f, en, x => zget(f, x)));
}
function tarList(b) {
  const out = []; let o = 0;
  while (o + 512 <= b.length) {
    const h = b.subarray(o, o + 512); if (!h[0]) break;
    const name = tdec(h.subarray(0, 100)).replace(/\0[\s\S]*$/, ''), size = parseInt(tdec(h.subarray(124, 136)).replace(/\0[\s\S]*$/, '').trim() || '0', 8) || 0, ty = String.fromCharCode(h[156] || 48);
    out.push({ name, size, dir: ty === '5', o: o + 512 }); o += 512 + Math.ceil(size / 512) * 512;
  }
  return out;
}
const tarSum = async (f, b) => { const l = tarList(b); return txtItem(f, await arcText(f, l, async x => b.subarray(x.o, x.o + x.size))); };
async function gunzip(f, max = 40e6) {
  const rd = f.stream().pipeThrough(new DecompressionStream('gzip')).getReader(), ch = []; let n = 0;
  for (;;) { const { done, value } = await rd.read(); if (done) break; n += value.length; if (n > max) { rd.cancel(); throw Error('Isi arsip terlalu besar (>40 MB setelah dekompres)'); } ch.push(value); }
  const u = new Uint8Array(n); let p = 0; for (const c of ch) { u.set(c, p); p += c.length; } return u;
}
async function gzSum(f, e) {
  const b = await gunzip(f);
  if (e === 'tgz' || /\.tar\.gz$/i.test(f.name) || tdec(b.subarray(257, 262), 'latin1') === 'ustar') return tarSum(f, b);
  if (b.subarray(0, 4096).includes(0)) return txtItem(f, binNote(f, e, b));
  return txtItem(f, tdec(b));
}

/* ================= gambar ================= */
const RAW = new Set('dng cr2 cr3 nef arw orf rw2 raf'.split(' '));
async function rawJpeg(f) {
  const b = await u8(f), s = []; for (let i = 0; i < b.length - 3; i++) if (b[i] === 255 && b[i + 1] === 216 && b[i + 2] === 255) s.push(i);
  let best = null;
  for (let k = 0; k < s.length; k++) {
    const a = s[k]; let z = b.length; for (let j = k + 1; j < s.length; j++) if (s[j] > a + 65536) { z = s[j]; break; }
    let e = -1; for (let j = z - 2; j > a + 100; j--) if (b[j] === 255 && b[j + 1] === 217) { e = j + 2; break; }
    if (e > 0 && (!best || e - a > best[1] - best[0])) best = [a, e];
  }
  if (!best) throw Error('Tidak ada pratinjau JPEG di berkas RAW ini');
  return b.slice(best[0], best[1]);
}
async function imgAny(f, e) {
  if (RAW.has(e)) return aiImg(new File([await rawJpeg(f)], f.name.replace(/\.\w+$/, '') + '.jpg', { type: 'image/jpeg' }));
  if (e === 'heic' || e === 'heif' || /hei[cf]/.test(f.type)) {
    try { return await aiImg(f); } catch (x) {
      await lib('https://cdn.jsdelivr.net/npm/heic2any@0.0.4/dist/heic2any.min.js');
      const o = await window.heic2any({ blob: f, toType: 'image/jpeg', quality: .85 });
      return aiImg(new File([Array.isArray(o) ? o[0] : o], f.name + '.jpg', { type: 'image/jpeg' }));
    }
  }
  if (e === 'tif' || e === 'tiff') {
    try { return await aiImg(f); } catch (x) {
      await lib('https://cdn.jsdelivr.net/npm/utif@3.1.0/UTIF.js');
      const ab = await f.arrayBuffer(), ifd = window.UTIF.decode(ab); window.UTIF.decodeImage(ab, ifd[0]);
      const w = ifd[0].width, h = ifd[0].height, c = document.createElement('canvas'); c.width = w; c.height = h;
      const cx = c.getContext('2d'), id = cx.createImageData(w, h); id.data.set(window.UTIF.toRGBA8(ifd[0])); cx.putImageData(id, 0, 0);
      return aiImg(new File([await new Promise(r => c.toBlob(r, 'image/jpeg', .9))], f.name + '.jpg', { type: 'image/jpeg' }));
    }
  }
  return aiImg(f);
}

/* ================= video: lembar cuplikan ================= */
async function vid(f) {
  const u = URL.createObjectURL(f), v = document.createElement('video'); v.muted = true; v.playsInline = true; v.preload = 'auto'; v.src = u;
  try {
    await new Promise((ok, no) => { v.onloadeddata = ok; v.onerror = () => no(Error('Browser tidak bisa memutar format video ini')); setTimeout(() => no(Error('Video terlalu lama dimuat')), 20000); });
    const d = isFinite(v.duration) ? v.duration : 0, n = d > 0 ? Math.min(6, Math.max(1, Math.ceil(d / 2))) : 1, W = 480, H = Math.round(W * (v.videoHeight || 270) / (v.videoWidth || 480));
    const cols = n > 3 ? 3 : n, rows = Math.ceil(n / cols), c = document.createElement('canvas'); c.width = W * cols; c.height = H * rows;
    const x = c.getContext('2d'); x.fillStyle = '#000'; x.fillRect(0, 0, c.width, c.height); x.font = 'bold 20px sans-serif';
    for (let i = 0; i < n; i++) {
      const t = d ? Math.min(d - .05, d * (i + .5) / n) : 0;
      await new Promise(ok => { if (Math.abs(v.currentTime - t) < .01) return ok(); const to = setTimeout(ok, 5000); v.onseeked = () => { clearTimeout(to); ok(); }; v.currentTime = t; });
      const px = (i % cols) * W, py = Math.floor(i / cols) * H; x.drawImage(v, px, py, W, H); x.fillStyle = 'rgba(0,0,0,.6)'; x.fillRect(px, py, 76, 28); x.fillStyle = '#fff'; x.fillText(dur(t), px + 6, py + 21);
    }
    const url = c.toDataURL('image/jpeg', .8);
    return [{ k: 'img', n: f.name + ' (cuplikan)', mt: 'image/jpeg', b64: url.split(',')[1], u: url },
      { k: 'txt', n: f.name + '.info', b: 'Video ' + f.name + ': durasi ' + dur(d) + ', resolusi ' + v.videoWidth + '×' + v.videoHeight + ', ukuran ' + fmt(f.size) + '. Gambar terlampir berisi ' + n + ' cuplikan berurutan (cap waktu di pojok kiri atas). Audio tidak dianalisis.' }];
  } finally { URL.revokeObjectURL(u); }
}

/* ================= audio -> WAV 16 kHz mono ================= */
async function aud(f) {
  if (f.size > 25e6) throw Error('Audio terlalu besar (maks 25 MB)');
  const C = window.AudioContext || window.webkitAudioContext, ctx = new C(); let ab;
  try { ab = await ctx.decodeAudioData(await f.arrayBuffer()); } catch (x) { throw Error('Browser tidak bisa membaca format audio ini'); } finally { if (ctx.close) ctx.close(); }
  const MAX = 90, sec = Math.min(ab.duration, MAX), len = Math.floor(sec * 16000), oc = new OfflineAudioContext(1, len, 16000), s = oc.createBufferSource();
  s.buffer = ab; s.connect(oc.destination); s.start();
  const d = (await oc.startRendering()).getChannelData(0), buf = new ArrayBuffer(44 + len * 2), v = new DataView(buf);
  const w = (o, t) => { for (let i = 0; i < t.length; i++) v.setUint8(o + i, t.charCodeAt(i)); };
  w(0, 'RIFF'); v.setUint32(4, 36 + len * 2, true); w(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, 16000, true); v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, 'data'); v.setUint32(40, len * 2, true);
  for (let i = 0; i < len; i++) { const x = Math.max(-1, Math.min(1, d[i])); v.setInt16(44 + i * 2, x < 0 ? x * 32768 : x * 32767, true); }
  if (ab.duration > MAX) toast('Audio dipotong ke ' + MAX + ' detik pertama');
  return { k: 'aud', n: f.name, b: '[audio ' + dur(sec) + ']', b64: b64u(new Uint8Array(buf)) };
}

/* ================= PDF ================= */
async function pdf(f) {
  const V = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/';
  await lib(V + 'pdf.min.js'); const P = window.pdfjsLib;
  if (!P.GlobalWorkerOptions.workerSrc) P.GlobalWorkerOptions.workerSrc = URL.createObjectURL(new Blob([await (await fetch(V + 'pdf.worker.min.js')).text()], { type: 'text/javascript' }));
  const d = await P.getDocument({ data: await u8(f) }).promise, np = d.numPages; let t = '';
  for (let i = 1; i <= Math.min(np, 60); i++) { const c = await (await d.getPage(i)).getTextContent(); t += '\n--- Halaman ' + i + ' ---\n' + c.items.map(x => x.str + (x.hasEOL ? '\n' : '')).join(''); }
  if (t.replace(/--- Halaman \d+ ---|\s/g, '').length > 40) return txtItem(f, (np > 60 ? '(60 halaman pertama dari ' + np + ')\n' : '') + t);
  const out = [];
  for (let i = 1; i <= Math.min(np, 4); i++) {
    const pg = await d.getPage(i), v0 = pg.getViewport({ scale: 1 }), vp = pg.getViewport({ scale: 1400 / Math.max(v0.width, v0.height) }), c = document.createElement('canvas');
    c.width = vp.width; c.height = vp.height; await pg.render({ canvasContext: c.getContext('2d'), viewport: vp }).promise;
    const u = c.toDataURL('image/jpeg', .82); out.push({ k: 'img', n: f.name + ' h' + i, mt: 'image/jpeg', b64: u.split(',')[1], u });
  }
  toast('PDF tanpa teks (scan): ' + out.length + ' halaman pertama dikirim sebagai gambar'); return out;
}

/* ================= router lampiran AI ================= */
const S = s => new Set(s.split(' '));
const IMGS = S('png jpg jpeg jpe jfif gif apng webp bmp ico avif svg heic heif tif tiff dng cr2 cr3 nef arw orf rw2 raf'),
  VIDS = S('mp4 webm mov mkv avi m4v 3gp mpeg mpg ogv wmv flv'),
  AUDS = S('mp3 wav m4a aac ogg oga opus flac weba amr wma aiff aif'),
  ZIPS = S('zip jar apk aab docx xlsx xlsm xlsb pptx dotx xltx potx odt ods odp epub xps pages numbers key kmz 3mf'),
  NOARC = S('rar 7z bz2 xz zst lz4');
async function ingest(f) {
  const e = ext(f.name), t = f.type || '';
  if (VIDS.has(e) || /^video\//.test(t)) return vid(f);
  if (f.size > 35e6) throw Error('terlalu besar (maks 35 MB)');
  if (IMGS.has(e) || /^image\//.test(t)) return imgAny(f, e);
  if (AUDS.has(e) || /^audio\//.test(t)) return aud(f);
  if (e === 'pdf') return pdf(f);
  if (ZIPS.has(e)) return zipAny(f, e);
  if (e === 'tar') return tarSum(f, await u8(f));
  if (e === 'gz' || e === 'tgz') return gzSum(f, e);
  if (NOARC.has(e)) return { k: 'txt', n: f.name, b: 'Arsip .' + e + ' (' + fmt(f.size) + ') tidak bisa dibuka di browser. Ekstrak dulu lalu lampirkan isinya.' };
  const b = await u8(f);
  if (e === 'rtf') return txtItem(f, rtf(tdec(b)));
  if (b.subarray(0, 4096).includes(0)) return { k: 'txt', n: f.name, b: binNote(f, e, b) };
  return { k: 'txt', n: f.name, b: cap(tdec(b), 30000) };
}
aiPick = async function (fs) {
  for (const f of fs) {
    if (AT.length >= 6) { toast('Maksimal 6 lampiran'); break; }
    try { for (const x of [].concat(await ingest(f))) if (AT.length < 6) AT.push(x); } catch (x) { toast('Gagal membaca ' + f.name + ': ' + (x && x.message || '')); }
  }
  aiAtR();
};
const u0 = aiUC;
aiUC = function (m, f) {
  const r = u0(m, f); if (!m.au || !m.au.length) return r;
  const parts = Array.isArray(r) ? r : [{ type: 'text', text: r }];
  if (f === 'a') return [...parts, { type: 'text', text: m.au.map(a => '[Audio ' + a.n + ' dilampirkan, tetapi provider ini tidak menerima audio]').join('\n') }];
  return [...m.au.map(a => ({ type: 'input_audio', input_audio: { data: a.b64, format: 'wav' } })), ...parts];
};

/* ================= pratinjau HTML tertaut ================= */
const HM = 'https://hka.invalid';
const MT = { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif', webp: 'image/webp', svg: 'image/svg+xml', ico: 'image/x-icon', avif: 'image/avif', bmp: 'image/bmp', mp4: 'video/mp4', webm: 'video/webm', mp3: 'audio/mpeg', wav: 'audio/wav', ogg: 'audio/ogg', css: 'text/css', js: 'text/javascript', mjs: 'text/javascript', json: 'application/json', html: 'text/html', htm: 'text/html', txt: 'text/plain', woff2: 'font/woff2', woff: 'font/woff', ttf: 'font/ttf', otf: 'font/otf' };
const isRel = r => !!r && !/^\s*([a-z][a-z0-9+.-]*:|\/\/|#)/i.test(r);
const rsv = (ref, from) => { try { const u = new URL(ref, HM + encodeURI(from)); return u.origin === HM ? decodeURIComponent(u.pathname) : null; } catch (e) { return null; } };
const find = (p, mod) => { if (!p) return null; for (const b of [p, HOME + p]) for (const s of mod ? ['', '.js', '.mjs', '/index.js'] : ['']) if (F[b + s] != null || BIN[b + s]) return b + s; return null; };
const tk = {};
async function bUrl(p) {
  const c = tk[p]; if (c && c.e > Date.now()) return c.u;
  const H = window.HKA, r = await H.api('POST', '/dl-ticket', { path: p }), u = H.base() + '/blob?path=' + encodeURIComponent(p) + '&k=' + encodeURIComponent(r.k);
  tk[p] = { u, e: Date.now() + 400000 }; return u;
}
async function assetUrl(p) {
  if (BIN[p]) return bUrl(p);
  if (F[p] != null && F[p].length < 3e6) return 'data:' + (MT[ext(p)] || 'application/octet-stream') + ';charset=utf-8;base64,' + b64(F[p]);
  return null;
}
async function rep(s, re, fn) { const ms = [...s.matchAll(re)], rs = await Promise.all(ms.map(fn)); let i = 0; return s.replace(re, () => rs[i++]); }
async function css(t, p, seen, d) {
  d = d || 0; if (d > 6) return t;
  t = await rep(t, /@import\s+(?:url\(\s*)?(['"]?)([^'")\s;]+)\1\s*\)?[^;]*;/g, async m => { const q = isRel(m[2]) && find(rsv(m[2], p)); if (!q || F[q] == null || seen.has(q)) return ''; seen.add(q); return css(F[q], q, seen, d + 1); });
  return rep(t, /url\(\s*(['"]?)([^'")]+)\1\s*\)/g, async m => { if (!isRel(m[2])) return m[0]; const q = find(rsv(m[2], p)), u = q && await assetUrl(q); return u ? 'url("' + u + '")' : m[0]; });
}
const IMP = /(\bfrom\s*|\bimport\s*\(?\s*)(['"])([^'"\n]+)\2/g;
const vurl = p => HM + encodeURI(p);
function shimFn(M, B, H) {
  var O = 'https://hka.invalid', CT = { json: 'application/json', html: 'text/html', css: 'text/css', svg: 'image/svg+xml', js: 'text/javascript' };
  function R(u) { try { var x = new URL(u, O + encodeURI(B) + '/'); if (x.origin !== O) return null; var q = decodeURIComponent(x.pathname); if (q in M) return q; if ((H + q) in M) return H + q; } catch (e) { /* abaikan */ } return null; }
  var f0 = window.fetch;
  if (f0) window.fetch = function (u) { var k = typeof u === 'string' ? u : (u && u.url), q = k && R(k); if (q) return Promise.resolve(new Response(M[q], { status: 200, headers: { 'content-type': CT[q.split('.').pop().toLowerCase()] || 'text/plain' } })); return f0.apply(this, arguments); };
  document.addEventListener('click', function (e) {
    var a = e.target && e.target.closest && e.target.closest('a[href]'); if (!a || e.defaultPrevented) return;
    var h = a.getAttribute('href'); if (!h || h.charAt(0) === '#' || /^([a-z][a-z0-9+.-]*:|\/\/)/i.test(h)) return;
    e.preventDefault(); parent.postMessage({ hka: 'nav', href: h }, '*');
  }, true);
}
const jx = o => JSON.stringify(o).replace(/</g, '\\u003c');
async function pvBuild(p) {
  const doc = new DOMParser().parseFromString(F[p], 'text/html'), mods = {};
  const rw = (code, from) => code.replace(IMP, (m, a, q, s) => { if (!/^\.{0,2}\//.test(s)) return m; const r = find(rsv(s, from), 1); if (!r || F[r] == null) return m; collect(r); return a + q + vurl(r) + q; });
  const collect = r => { if (r in mods) return; mods[r] = ''; mods[r] = rw(F[r], r); };
  for (const l of [...doc.querySelectorAll('link[href]')]) {
    const rel = (l.getAttribute('rel') || '').toLowerCase(), h = l.getAttribute('href'); if (!isRel(h)) continue;
    const q = find(rsv(h, p)); if (!q) continue;
    if (rel.includes('stylesheet') && F[q] != null) { const s = doc.createElement('style'); s.textContent = (await css(F[q], q, new Set([q]))).replace(/<\/style/gi, '<\\/style'); l.replaceWith(s); }
    else { const u = await assetUrl(q); if (u) l.setAttribute('href', u); }
  }
  for (const s of doc.querySelectorAll('style')) s.textContent = (await css(s.textContent, p, new Set())).replace(/<\/style/gi, '<\\/style');
  for (const s of [...doc.querySelectorAll('script')]) {
    const src = s.getAttribute('src'), mod = (s.getAttribute('type') || '').toLowerCase() === 'module';
    if (src) {
      if (!isRel(src)) continue; const q = find(rsv(src, p), mod); if (!q || F[q] == null) continue;
      const n = doc.createElement('script');
      if (mod) { collect(q); n.type = 'module'; n.textContent = 'import "' + vurl(q) + '";'; s.replaceWith(n); }
      else {
        for (const a of s.attributes) if (!['src', 'integrity', 'crossorigin', 'defer', 'async'].includes(a.name)) n.setAttribute(a.name, a.value);
        n.textContent = F[q].replace(/<\/script/gi, '<\\/script');
        if (s.hasAttribute('defer') || s.hasAttribute('async')) { s.remove(); doc.body.appendChild(n); } else s.replaceWith(n);
      }
    } else if (mod) s.textContent = rw(s.textContent, p).replace(/<\/script/gi, '<\\/script');
  }
  for (const el of doc.querySelectorAll('[src],[poster]')) {
    if (el.tagName === 'SCRIPT') continue;
    for (const a of ['src', 'poster']) { const v = el.getAttribute(a); if (!v || !isRel(v)) continue; const q = find(rsv(v, p)); if (!q) continue; const u = await assetUrl(q); if (u) el.setAttribute(a, u); }
  }
  const files = {}; let tot = 0;
  for (const k of Object.keys(F).sort((a, b) => F[a].length - F[b].length)) { if (!/\.(json|txt|csv|tsv|md|xml|ya?ml|html?|svg|css|m?js)$/i.test(k) || tot + F[k].length > 1.5e6) continue; files[k] = F[k]; tot += F[k].length; }
  const add = (code, type) => { const s = doc.createElement('script'); if (type) s.type = type; s.textContent = code; doc.head.insertBefore(s, doc.head.firstChild); };
  add('(' + shimFn.toString() + ')(' + jx(files) + ',' + jx(dirOf(p)) + ',' + jx(HOME) + ')');
  const keys = Object.keys(mods);
  if (keys.length) { const im = {}; for (const k of keys) im[vurl(k)] = 'data:text/javascript;base64,' + b64(mods[k]); add(jx({ imports: im }), 'importmap'); }
  return '<!doctype html>' + doc.documentElement.outerHTML;
}
let pvCur = '';
if (typeof document !== 'undefined' && typeof bRun !== 'undefined' && bRun) {
  const old = bRun.onclick;
  bRun.onclick = async function (ev) {
    if (!/\.html?$/i.test(cur)) return old && old.call(this, ev);
    flush();
    try { const h = await pvBuild(cur); pvCur = cur; $q('#pf').srcdoc = pvShim(h); $q('#pv').classList.add('on'); }
    catch (x) { console.error(x); return old && old.call(this, ev); }
  };
  window.addEventListener('message', async e => {
    const fr = $q('#pf'); if (!fr || e.source !== fr.contentWindow || !e.data || e.data.hka !== 'nav') return;
    const h = String(e.data.href).split('#')[0].split('?')[0], q = h ? find(rsv(h, pvCur)) : pvCur;
    if (q && F[q] != null && /\.html?$/i.test(q)) { try { fr.srcdoc = pvShim(await pvBuild(q)); pvCur = q; } catch (x) { toast('Gagal memuat ' + q.split('/').pop()); } }
    else toast('Tautan tidak ada di editor: ' + h);
  });
}

/* ================= ikon thumbnail di daftar berkas ================= */
const IMGT = /\.(png|jpe?g|gif|webp|bmp|ico|avif)$/i, VIDT = /\.(mp4|webm|mov|m4v|ogv)$/i;
let io = null;
function thumbs() {
  if (!io) io = new IntersectionObserver(es => es.forEach(async e => {
    if (!e.isIntersecting) return; io.unobserve(e.target); const el = e.target;
    try { const u = await assetUrl(el.dataset.p); if (u) el.src = el.tagName === 'VIDEO' ? u + '#t=0.1' : u; } catch (x) { /* tetap ikon kosong */ }
  }), { root: $q('#fl'), rootMargin: '200px' });
  document.querySelectorAll('#fl .fi[data-p]:not([data-dir])').forEach(r => {
    const p = r.dataset.p, ic = r.querySelector('.ft'); if (!ic || !p) return; let el;
    if ((BIN[p] && IMGT.test(p)) || (F[p] != null && /\.svg$/i.test(p))) { el = document.createElement('img'); el.loading = 'lazy'; el.alt = ''; }
    else if (BIN[p] && VIDT.test(p)) { el = document.createElement('video'); el.muted = true; el.preload = 'metadata'; el.playsInline = true; }
    else return;
    el.className = 'ft th'; el.dataset.p = p; ic.replaceWith(el); io.observe(el);
  });
}
if (typeof document !== 'undefined') {
  const st = document.createElement('style'); st.textContent = '#fl .fi .ft.th{object-fit:cover;border-radius:6px;background:#8883;pointer-events:none}'; document.head.appendChild(st);
  const f0 = files; files = function () { const r = f0.apply(this, arguments); try { thumbs(); } catch (x) { /* abaikan */ } return r; };
  try { thumbs(); } catch (x) { /* abaikan */ }

  /* tombol gambar/video dari perangkat: diteruskan ke input unggah yang sudah ada */
  const up = $q('#upb');
  if (up) {
    up.insertAdjacentHTML('beforebegin', '<button class="ib" id="mkm" aria-label="Gambar atau video dari perangkat" title="Gambar atau video"><svg class="i" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="m21 16-5-5-8 8"/></svg></button><input type="file" id="iM" accept="image/*,video/*,.heic,.heif" multiple hidden>');
    $q('#mkm').onclick = () => $q('#iM').click();
    $q('#iM').onchange = e => { const t = $q('#iF'), dt = new DataTransfer(); [...e.target.files].forEach(x => dt.items.add(x)); t.files = dt.files; t.dispatchEvent(new Event('change')); e.target.value = ''; };
  }

  /* viewer: dimensi/durasi + isi dokumen untuk jenis yang tadinya tanpa pratinjau */
  const B = $q('#bvB');
  if (B) new MutationObserver(async () => {
    const s = $q('#bvS'), i = B.querySelector('img'), v = B.querySelector('video'), s0 = s.textContent.split(' · ')[0];
    if (i && !i.dataset.m) { i.dataset.m = 1; i.addEventListener('load', () => { s.textContent = s0 + ' · ' + i.naturalWidth + '×' + i.naturalHeight; }); }
    if (v && !v.dataset.m) { v.dataset.m = 1; v.addEventListener('loadedmetadata', () => { s.textContent = s0 + ' · ' + v.videoWidth + '×' + v.videoHeight + ' · ' + dur(v.duration); }); }
    const c = B.querySelector('.bz>.cap');
    if (!c || c.dataset.x || !/^Tidak ada pratinjau/.test(c.textContent)) return;
    c.dataset.x = 1; const box = c.parentNode; c.textContent = 'Membaca isi…';
    try {
      const bl = await (await fetch($q('#bvD').href.replace(/&dl=1$/, ''))).blob(), r = [].concat(await ingest(new File([bl], $q('#bvT').textContent)));
      box.innerHTML = '';
      for (const x of r) {
        if (x.k === 'img') { const im = document.createElement('img'); im.src = x.u; im.style.maxWidth = '100%'; box.appendChild(im); }
        else { const pre = document.createElement('pre'); pre.style.cssText = 'white-space:pre-wrap;word-break:break-word;padding:14px;margin:0;font:13px/1.5 ui-monospace,Menlo,monospace;overflow:auto;max-height:100%'; pre.textContent = x.k === 'txt' ? cap(x.b, 100000) : '[audio]'; box.appendChild(pre); }
      }
    } catch (x) { c.textContent = 'Tidak ada pratinjau untuk jenis ini. Unduh untuk membukanya.'; }
  }).observe(B, { childList: true, subtree: true });
}
if (typeof window !== 'undefined') window.HKAM = { ingest, pvBuild };
})();
