/* hka-tier.js: halaman paket di /tier/ (Pro dan Free).
   Dimuat setelah hka-app.js. proOpen() di hka-app.js menyerahkan tampilan ke window.hkTier;
   data dan aksi bayar diambil dari window.hkTierCtx() yang dibuat di hka-app.js.
   Semua kelas berawalan kt- dan gaya aplikasi direset di dalam #hkTier supaya CSS lain tidak bocor. */
(() => {
'use strict';
const D = document;
const RM = !!(window.matchMedia && matchMedia('(prefers-reduced-motion:reduce)').matches);
const DEF = {price: 25000, days: 30, free: {ai: 200, quota: 100034150, exp: 3}, pro: {ai: 1000, quota: 1073741824}};
let seg = 'me', root = null, shown = false, pushed = false, st = {}, first = true, pl = null, plT = 0, lastFocus = null;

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
  spark: 'M10 1.5l2 6.5 6.5 2-6.5 2-2 6.5-2-6.5-6.5-2 6.5-2z',
  clock: 'M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM10 6.5V10l2.5 1.5',
  bank: 'M2 8l8-5 8 5M4 8v7M8 8v7M12 8v7M16 8v7M2 17h16'
};
/* ikon dari Free Icon Pack (varian White) dipakai lewat CSS mask supaya warnanya ikut tema; yang tidak ada padanannya tetap vector. */
const PK = {
  chat: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAACqklEQVR42u2bwZHaMBSGPzK5sx1AB+sO1nuPZugA5xidiBqI04CHXHxd04F33ADbAVSwSwfQQQ55O3EIyBYGFtt6R6Rf0vssS+89D4Mv377TZ/tEz80D6DuAz8caijQZAzEQAqOW+rcBlkCstHmrvQOKNImAV2DaYueRtU+BV/GpGkCRJhPgqYO7/Ul8q9wB8w6/8nMrACE06jCAUZEmoW0HBD04+EN/DXoAHoAH4AF4AB6AB+AB2NLhGrYGVsCdRJCjE/RvpQjUVb+R+QHGwP21AKyBmdJmuZdHhEBWwxGbfl7DkQ0QNdA3egWelTbB/uQA8lsgDtqcDy36sIb+6PxKmwB4vhSAHRDZOihttsDEop9Inyr97kgXq14ssugbAchqTI6UnhYHmvJjZakD+vxA06Kmfiuv4tkB5A59lw31ec0xG6/1UtfgoSe1ddBva4551TjgzqFvcOC3sYN+XHPMxmt1ATBp2Dd00IcXmL8xgGmRJpVPQe7jhwb6gD+l7H172K/nOerPcgZk8sHENrntAFraIEib7bDLK/RjlxvglEjwHlgVaTKTa21bmjgCZsDQoh8KhDkwL+nvROuiz96vRdFPJBIcujg0KH8eL9IkBn44xuNwein9I/Q/lTbxOZKhJgu/Fb1Phz0AD8AD8AA8AA/gr6164PPKBmCJQzmphbbbzzX+ASCxedxhAPF+We+/M0BpM+dwTa/tthDfqg9BpU0EPAIvHXD8BXgUn+zZ4EdbqR4wPNVZpU3Y2mtQabOi4ttD5+MApU0OfO11IKS0ya4F4WYjwWtBuOlQ+BoQbj4XEAi/ep0MKW1mlwrOWpMNSiCz6C2AS0FoXT3g3BBaWRARCOveAhALzwGhtQAkr28ModU1wRKE97Q9cx1j4P873HPzAPoO4DfYUu3XheHgbQAAAABJRU5ErkJggg==',
  sliders: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAElklEQVR42uVbzXXTQBD+oscdUQGiAkwF2Hf0sCuwc0SX2GogpAE5vuhqUUHMUwFRKkBUgEpwCRz4DJtlHWt3R8IR814uirza+XZ+vpndvfjwaYX/WV709aEyz8YAxi1fL+IkbQYFAIBrCwBeA7jsY1JBT6sfWSgPANMyz8LBAADgyvL9EMB0SAAsHH4zHwQAZZ4tuKK2MqbrPHsLmPfoOtZy0RUP4MrPLYOfSSoAN3GSVv8UgDLPtjTlrwCqY3mail8DkDbfJ4Ggu0wJ+iZO0kIMACq11R7XBGMXJ2ndoeImIDZxku7KPBtR4anhu+/iJK29AeBHvj1DlrsH8CZO0r1zECQZuX+mNL/V3E9lgTvHFHYuMmLssgegzLO1QAQ/B1kwPrUHgD9YDqjq3TKWnQaAL64HWPrfmwqs4Aj7CgcIgLHAMgGwYgoZmjQmcvQXAMybmw5z8w7ADYCJ8jfjs12HAFxaEaEyz34Isrrf7K0F6zyYqiSrrOIknZj+8VRLbEUe4Lvil20U1yywAFCUebYkEGEXq3+SCpd5du/BBWoAE52KMsuMqdR7Pn4A0JiKLL6/BTBynMdtnKRHlTzVFP3iCEARJ+mlpsjBrE2KjJX3HlV9LLQmpLUuIHzxocKR48qvVJ+mJd21VGDMnL0+5G1a0cQxO418AHjv4POzg9krlaSLFS1V8sIxZw7jvPUBwHbiNwcf5sS3npF8pAZiukVhOcbYtRiyVb6Jk/RW5d8egeuRAmWefVZB7ssFbCe/0cCbCpKYK8UVGlsreGoxA0H/V3O9dE8/xOO9ha9SbnCsHI4sLaDR8veiAyo7V2KBLWWeH9tqM5XDS0Zum+BVe8QOV1+uLX4bAfhBLmIGoMyziPl67UA9v3tyBxdf3ju40V2ZZ1vVGgKlA+SaryXIU5+yAPDtAGZAk98KNkGeQy8hIslaSO0NvnT0TeumhvR4AWt1yQDVFQB6pvF21zhJq6DN9lFLtqZy9i5AqLQSWWS8QB/cQ6YmVigoG2GiVasAPAgTlULYCnaapUrQ7AdpCxhreVrqlNdeHYtZK5K2AKnVWitWUAuAsIfSVmOcuZYMqIFw4BpxT1F1hZkjN2iovDovqc3aylQLVEJWsFQ3I1m4vLMsYW+hHXDgLq9UnfHdBMADQZBgclv66gGEhk3SN2xo6N/Z89kKwKs4SVdqN5nKL4TiSaUutrEtTl8bMdhEAD46dnd2+LUv4AQqy/I7x29X+NNub46dLWp7RiiEe1t6zxx+2xYIfm8J943av9ryx8TmlFjEijH0ML8duzm1YQMkoo9/9MzzNQwbMt4AKPX4OZ8Z2jN4ti6arKpB+tE537CY2d4zsC6H2fouzlD5lctpUtd+wKqD2tyL1mp7Et0CwAATnpnvozcAKCEGIAGGIWGvAPR1n8emCOvbAkYDsZzBuEDvADSOabDG4+Nx+p9r76BydUuvKzOWlyRacXR2fO9bBrYKntdpRO4McdPx6omGhVWB0uJkmLfiogBoxZJ+RdapJ3CkBC/w68BlLTXnTm6NKUA0bevyEyDUUM4fScrF/359/idk0PTONQ+PbgAAAABJRU5ErkJggg==',
  perm: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAC9klEQVR42uWbUY7aMBCG/0Q9AEeAG8AJuvveSNxg6WPzwpILABcw2xe/wp5gkXyAJSeouYH3Bt4TtA+dVmkawHGcZGOPhISiBM18Hv+eGE/05dsKfZngbA5AJmmm+vIhRr+2A7Du04G4x9HfABgDWAjO7oICIDiblkZ+LzgbBQGAAn0pXR5XXPMPAAX/SgGX7U5wtvcWQCH46ZXbFl1DiMtzsw1BEpyNDYL/B0IbmiA4ezTJgFfB2caVA7TW/zAM/i8E8mPqKvsEZy9VS25ULoQEZz/pqwKwTdLs0GDUdwDmDf3fAnhK0kxbTrtHAEsAIwCnJM3ui/d8qnhO0miNaXlaA3gGcDCp2GjEHxwE/sfWAJaCsyOA70maScNl9oEyqZjJ//lfBUBXLFFrAGvBmSJA54rnPgNoq6AZUTALwZkmH/ILPkxLQRftzQRAfiWQMX3m6M9G5J8NbGkighr+mjIBIH2Nvko/QgKgjCpBm+XGKwBkJw8B5HUA+JgFug6As4cAZB0AMnQN8G4KXCrj4ws3+yaCJ5sNEZ+yQNsA8EkHzqEDUDYA3kMH4I0QXhP1EETwahxxnVdHnypAkwzwRQhVEwA+TIO3JgByn6vAUDJAB60Bt8TcdwDq1g3xDXo6aAAeVIS5CwBDzgLtAsCQ9welCwAydA0Y7BQw+Ts/NviRoYqgkd+mh6SGmAXaJYAh6sA5dADKJYD30AEMTghNxdtXETT2NzakOTQNkE4BkG0HNPrPzgEkabYBMPvgenAAMKlzujWy6RkSnC3w+xjs6AMp/lebqtXquDwRnhDxvtN9m6TZxLZkj5p2jdHx+h3qnQZ3YUcAq6YdZ5Grtjlqglp2MC0UBX508WPOOkYKInlsMfgtgJmr4J1mQMW02KO6N8j21XbVRj3SSs8QCdLMQe2gSd3v2yrGorZbZ6lzZI/6x9sPNOqtluFRV73DNWoHSYF3UnB11jZXqB2ebqzpsy634aI+uscragcna/pgAJSmhepz4/UXSnQb/lvzki4AAAAASUVORK5CYII=',
  queue: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAEG0lEQVR42t1bwXGjQBBsEwEhcBEcF4HRX9TJERg9xccnEpCcgCx/9EWOQHIpAOEIxEVgMjgugr0HQ92WCyRAMwv2VLnKdgk00zvTM9sLN+PZHCbtsFnZACYAHAC39O83ABmAxA+jzKQ/N6YAOGxWDoAFgODCRxMAcz+MUhN+WYaCDwCcGgQPAB6A02GzWn6JDDhsVnHDwKtsS9mQf8oMuDJ40LVH4o3PBQBD8KW5kiBYAw9eB+HpUwBAhBcI+BpIEKPFHLzYSpEtDpuVN+QMiAHYkLUdJx9YjKu/pFqVNpszyyym4B0ADwYn2ICrFLgyYGEg9au+s38AaPUDmDePIwusoaxER3voFQBta9uXTSgDe8uASQ+1z5oF1wJwj/5t0gsAlHreAABwaAI1ngETDMfu+wDgdkAAdF6M1ooQ9d4Yhag5JMtQqEd7EQCo5cUDS/0q2wOYNpXRrIbBuwDeGYPPUai/WwBr+j1nLIf3psR4MQNI4IiZnEsAPNelKZXXAyPQUz+Mtp0BYAw+p/rctuCZHdOQdRaEWgCYgx/pBx2HzWpCXcTVCOxNd5TmjCMT2daCUAkA1c+JKQ1Hfhgl2n13Z4LKyFn980emTPhRddpk1bD9kSn4dUUw51bUQSGBBwBADj8y+VIprVd1AS5dLy+d10Btet+4ZHE/jNaUGdeaXVXSVgX5cDHwXuvFTx1AXXzo7VzbZ+9cBnC1O6A48r5mVJ1oKfvK6FdcCQDVHed4m2m137WkyjJImHePQVUGSElbfQsmZ8vL0mpfanOTDxAAp+QCS1DZsbVW1hWEVFsgEQ3BEhQ3fl7J4onWRVwB/4qYlVKukrE/Sil7PJtDKeXQ323MG8/moOvfhXx0LcjpejaAX1QGGYA2yos+DgeC/ORZwiy90Ca6LYDRhakuB3BXblxoQyR53G7fKKWWkD3dqdoNBsQRtvaZV3161MZnV9C3RxMA6CvbaKBpsGtkBeDarW/eooz2pAglNYE7aPYwZZfvrtwilywbt2DOk1LqSSkVKKWcDtcrYvWdUmpJP7sOTH9SStnUYQLy6dTi+ng8m/8XROgJj58fai4l0vpNel5ap7bS9aZOird+GE1r/LApBg/AdyqjjzG9+mG0vKgJtjUDZwYZOmj/54z1ISmq7RfBlX/hDJ4dgHKEFe4mGDQAlAVSO8D94AEgexa451riZQoRAIhhOUshBZ86bCQDAOAOxbkfB6eMpN4ZMPHCRIDuYuvaDyNRB028MnNN3f6Vds7IO0NDant9AJD2dO0wACDy6lIGOfN5QK8l0GU83ptwzBQAW0OgDRMAmuDazASJifQ33QUeG3JBDmBqyiljABAZ3l1obTlNfdmXA4BASFFI4+mZ4FOTPhkfhDQQpsT0exSHJt9MBw8A/wAC3GoUi11oAgAAAABJRU5ErkJggg==',
  hist: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAFEklEQVR42u1by1HjQBB9qAjAG8GKDEwEtu+rwo7A9nF1wVYClBIQ5qKrRQSYUgAWEeCNAGWw2gjYAw07JXo8PSP5s4W7ysUFaabfdL/+TOvsx885vrKc72uhPE36AHz6AUCv9i9P9LcEUAZhVOxjX2e7soA8TboAxgD6ALqOr9kAKADcB2G0OXoA8jTxAUxIcb/lvZYA7gFkQRiVRwUAKX5Dyu9DMgBxG0A0AiBPkw6AGSl/CIkBLIIwqlxf4DUktecDKg9a+5n2sj8A8jS5BbDegZ+7iA9gTXvarQuQyT8Qsx+jFABGNi4hBoCUXzcIaR8xXon5denVcgXX0DmQgiACoKHyBYWvQsraFFX6Sh6xMxCMADgqX1GoumsaqgiMawqxnbZBkKTCD5bKtxajAYDeM8/T5M4y1+jS3gfOFkDMOrM49dGuc3gKeQ8W1rAIwmhuDQAttG6DfcmNhgCu6GR8Ms9C+Z9XIsgNgEcAK8P7bKLRQHcwLAC0wLOQjbMgjKYOKTIHgJU75WmyFLpECeCSA1SXCM2aKJ+nSYfc56VhfTAB8JKnyS0dSp0fpgSSJFmaiTJB5dSMZq9RvkvWM2vR9WeU8nY1IEh454Z0M1rAjZTwGOUnO0yR31NezqJGtCdJ7aAHQKnnTfKJ8GhjS8tYra4rkQ6AZR0E2stI4lL1tTzG5yR+XzBmb1uMXBNXdByeva27A+0pE/KKFoCxwPRjTUiyPfkhgN/0G1o+2wHwwBBjLHCFMQsAIeoLTr9k/OoQZfEnsqa9mazAV63Hszh9ALhjfNeV7StKU78JTZeNDgx/3AmeG3MAmLKqleb0XSULwqgIwqjSJVIWXaG6FZjCYp8DwFTwPDK+3yTJ+dOSK0wYLrgXFEr/ABD21AqGxI5Fhoa96mqdDwswkVjJmP/VEQFwxbiBqRz3rQDYZkYN2mOmNaTSFe5ZC4BJnnQvcJRpEEZ15r+kUtg1JEr2rO0I9RwW1XVabg3WETPKIwijKk+TEVWQ29pcbd3l9aQtMV2rqtCQy4CyO1XmQRgtJO2vPE1WWwh21Oa9oI0LNPJ1ifKK/DIkT61Kq/MBml6Cn6fJTPHvjaFTuy26LPM0mbdpBecKYfQtlX21qd7UjFJXulKO3jXE+2GeJpz7nFnq/mTjAj2HMKNVgrvHI+XXrm4m3LPWAkQxk2Fk11A4y9NkqKSs3xum1RuHMF2qFmAEgKm6HlsqZ9sYrHhkuEgOgPAyo84RqyNKhVeGvWrDuGcwI20nhZg8OwLlMyaqjKUu41lUUH3GDeIjACBmzL8vdRnPooYG3m5p61XX4oDKL5ic4NrGZTxFmY2ADCcaKygPoHypOX0ToZbqzKFn2Unp4HMLqoL8YqLuhxf0s60CK/CXsTcwd6fvt9UCElKb1DtIhKhtlTYPwui90TJ1eHbDdHgk4TTTAiBsKwNMT55K3KlLwWIxBltxvQTlbkISMUpTNShhdnZB2thgR5xQ4u1KnTsg6cVMbCyHCSEJCH26n+dO87Ll6LDA2/3+hqkhlsJCjp0z8LYsWAr5gAOhorGUi4bJUgbgIgijOVdCWw5IsAdyGpE5DUmZ5wTXls2SDC2OyTHdJpvKsQjCaCDpB2yTEewGJSfU9Mhw+EFJ49DEaVT2NCx9Gpefu/ilTXTYZ2lsrYzTxQgttKuU1zVFdroyc74Zonh/eeCuUEwpsnPucfps7vTh5OnT2f18Pf7lPp7+X+QvOpSacLHEoAkAAAAASUVORK5CYII=',
  disk: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAB6ElEQVR42u2bz22DMBTGv1QZoBuUEdgg5F7PEHKsLy1eALIAuXFtukEqBigjMAIj0AnooVSKkHGclCiAvyflYhvD+9nvnyGL55cILssDHBcCIAACIACnZdE0jQfAsxhbCamqKSiVZ6m1TksAIYDYYvAOQDKRhbXWiT7AdQDLK+xrD8AfqT6lkCq6KYBW+YAmQAAEQAAEQAAEQAAEQAAE4FYxBKAcsT7lzQFcWm3NaQes8ixNJqLX6hYAgjmVwXSCBHB9FBhK6hOv7QN4dAnAAUAkpKr/GvIsfcfvcfbsTaAQUm1PlW/D6xbA0QUAuyv75gFASFUY+srZA8iz1Df0eS6YwKuhzwknGOZZGmpWP4TdC83Bw2AFoNCkvTZStb8+6YvvmzYUnsreIl/QiQe7V+HQ6FkthVSH7sPkWdpYTvghpEoMNv3VA7PuKWV1Y0sh1dpwj8R25+jmGSQRarev14n1heGSz562wHCPbjFWtYs3ikxwo3l4E4BjT9v+TDUad+b/N4B7ZYK1Znue8yezqQWC9huD70770wXObPLF0BvPAwjAjQORaICDjnqyAO5R3Y0FQJxnaUwfQAAEQACuOMEhwt1dwuMgAKYQ7i4FsLa8vhqBDoczpbdRFvzjJKMAARAAARCAu/IDTj58E5PYeJUAAAAASUVORK5CYII=',
  help: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAC/klEQVR42u2azZGbQBCFnyjdrRAIAUdgdDe1cgQrHc3FLAkgEkDrC1dwBCsVAUiOwLMRmBAIwQe1yy4VKvHT0zOstk+cmOlv3nRP98zs89cn3LPNJQap8mwBwAPgA/hA39esAfAKQAFQQRjXOuc206WAKs9cACsAjzccvmU1gD2AH0EYK+sBVHnmk9NrDVxrAGkQxqV1AEjmO02OX5oCsOFQhMPk/ArAbyHnQVvqV5VnW+MAaBIvABYGgnhS5VlhDAANnhjOZOsxEJwRzkeCku8CYSsGgCL9zrIzTVLlmSelgAJ22k47gCrP1gBcSwH4pE6tCkhgtz1qA0D53rUcgFYFPEygwHPpVKoFgI9pWOds0Lcc5pK/orLXONh5j/3PMcmSqrm6pZCKTATYueBYm2tlbBDGDYBtlWfiWcYRGqfsWMOfOAYLwvikQwEKQIp/LS23R0xIBbOM0rIF/sq0JTZ4VAr71+B06evRfyIGAAfRGPBfV+bU4lQnlZDzRwbnGwDP1gRBWvm6Q23BVVx9J6VamQXanC8Yewqq7+obA0B5/4XxANRQmm2sB0DOHzHuruDSvgztEDtvwPlNn7xvWgEFo/MNrfyow5MjuPoRzldlHFYDWI51XgwAnQe4zvh7AB+57gmltkACnouTpyCMnzknNhdY/QWD9Osxkd60AvyRq69ovzc6JicRAzxbnRc/BwxMc43OQWwGUOp+HmM7gIPEIDYDEDGJLDD0tFZLAJjd+zvBu98C7wDeg6Cw0RWbD+DTRcB7BbCXyP1GgiB1fxPcbpPvcb4/VG8CAFWDxYCKkL30NRUDjgPL4d3YR5DGAVR5thtZDa7pWc70AFAbLGL4VdHnyYtNCvjG9J8F+JqpogA8xn893DuASW6BBSZgOgE09w5ATQGmTgA/Lf2XGICScfXLyQGgqo7jLJ9O+V4gHRkLSt0FkVYAtHJLDGuMlkEYbyZfDQZh3ARhvCQ1dJFyjfONkHbnRfoBLb2BFc7dILclbR44Hj1YC8BG+wN9zQPjAGpurAAAAABJRU5ErkJggg==',
  close: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAACUElEQVR42uXbvXnCQAyAYaEJMgor0IcdcBm6MIhLt7CDB2AFRmGEFLHBxPcj6SQHn65Mgfnex0/s0yWbz69v8LxQ64P6rt32XXuw/sJ91x76rt2+FcDwha4AcLZEGD77DABXLQRUjP8YfmSCMImH4VoqCKgcDxYIf+JBEwEN4lURIvFqCGgUr4KQiVdBQMP4IgRifDECGseLEJjxRQi4QDwLQRgvRsCF4kkIhfEiBFwwPomgFM9GwIXjgwjK8SyETWwzZBg/Xc0IYniNOwDs9sfTjXwHLBQ/hp+Nr5G8E/Af45dcUQR0EJ9EQCfxUQR0FB9EGO+ArZP4KcITYH88XSaPJA+rGZqfvwMcITziZ08BBwgv8cH3gIoRZvHRN8EKEYLxyc1QRQjR+OxusAKEZDxpHrBihGw8CWClCKR4MsDKEMjxLICVILDi2QBvjsCOFwHUtiQnQwewH2NJlugECiuJFyNgRfEiBKwsno2AFcazELDSeDICVhxPQsDK47MI6CA+iYBO4qMI6Cg+iIDO4mcI4x1wg99zdC/rPjQ/ToZuALBzgnCHyR9MTE+GPCC8xM+eApUjzOKD7wGVIgTjo2+CCyI0YD9ei8Yn9wILIDT74+liPGNMxmd3g4YILwNMI4RsPGkeYIAQnN4qI5DiSQDKCMnRtRICOZ4MoIRAmtsXIrDiWQCFCKxDCyECO54NIEQQndgwEUTxIgAmgiieiSCOFwMQEYriiQhF8UUAGQSV+AxCcXwxQARBNT6CoBKvAvAHwSQ+gKASD5D4jxEv6wfa08gj9zu8/AAAAABJRU5ErkJggg==',
  spark: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAADHklEQVR42u2by5GbQBCGf1EKAEewOAJPCNLd1K4ywEdzskhAqwTQ6sJVZGC2CEByBMYRSIrAZIAPbqqmMI8ZZoAymq7isJKY7v7o6cdIu/j8dYtHFgsPLgaAAWAAGAAGgAFgABgABsAUkkahnUah/ZAAyPEzgPOUEKyJnWd0TQZhqgg4kOOlMHpt/gDSKDwB8Gre8ui9+QJIo9BrcJ6H4M0SQBqFDIDIEz7RZ+cDgEt6ojJaUhwrAr4DkHHIpnsGl0VRFGcAKwAxgL3rBzfNT/8VwK7n7XvXD1412+OQPR6AiwUgKxMQgGsahQfN+36nsMROZz4g365cIs4WRVE49CIvGYC16we5osIyulTk4vrBWmPjxctHi0I+rrzBKBqYglJPg/MAsFIpjeTDtcb52PWDW5kEtwDymkR0VoCw07h1dwrOn2sScE4+/60CFOrHhmx8ki1JaRS+AHA0AnBoTdmwPzVUn2O5vfky+FYTBeV2kG1RnweoWLJrnmrCvnz6b//0AUQkbljsRfIJOAMAcCQjsMnemE/u1Ubo2DbBSWyFIVpZJhH6baX82NgJUkVIWp6AaBRcBgAgumZb/kmqjV5dK/yuIRvvG/JJX8lpTdWK8S4yCyQd2bgzFF0/yACsuS5TRcqmLBMIf9aRK5JOAJQg2pQJNTeaIAg7L2BbVtfZWi2Km+RJ1HpSuFEAsJFsx586YAqPw3ddGZ6STp+kmPSYTNtsu095HvCjxz2/5nQg8mmke0YBwEa6ZzWGHqsHfZtOVWTG4j6tsS0zBpNNtmxEWT1JHgSNsqH2hYdM+33oEx2L6u8ESeFvAYUxgG1TmeKOwVXnggzAl6ZegIMsEi0fqvYuFfaRR6c1CbWYOYWgTaOrBz3CAPxMozDm9OScHpmzB1YtyUvFUdYB8I2uocXTANURyQEO5itCAB5KDAADwACQGoX/d8lEAOQzBtB9IOL6wWWu3tf5tmz47K2hH7jRxf99r6E81DZiNQPPU8VWp8V2iALYcIoy1W+JNYpUdNKcwNq29sL805QpgwaAAWAAGAAGgAFgABgAjyl/AOGQFA4V9vqxAAAAAElFTkSuQmCC'
};
PK.clock = PK.hist;
const ic = (k, x) => PK[k] ? '<span class="kt-pk' + (x ? ' ' + x : '') + '" style="--m:url(' + PK[k] + ')" aria-hidden="true"></span>' : '<svg class="kt-svg' + (x ? ' ' + x : '') + '" viewBox="0 0 20 20" aria-hidden="true"><path d="' + IP[k] + '"/></svg>';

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
    else if (k === 'seg') {
      seg = b.dataset.v;
      const g = root.querySelector('.kt-seg');
      if (g) { g.dataset.v = seg; g.querySelectorAll('.kt-sb').forEach(x => x.classList.toggle('kt-a', x === b)); }
      setTimeout(() => { first = false; render(true); }, 170);
    }
  });
}

const row = (i, k, t) =>
  '<div class="kt-row" style="--i:' + i + '"><span class="kt-ic">' + ic(k) + '</span><span class="kt-rt">' + t + '</span></div>';

function render(fade) {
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
    row(n++, 'chat', num(p.pro.ai) + ' pesan AI per minggu (Free: ' + num(p.free.ai) + ')'),
    row(n++, 'models', 'HKA Code (Kilo), GitHub Copilot, Kilo Code, dan AI kustom'),
    row(n++, 'agent', 'Mode Agent: bekerja langsung di berkas proyek'),
    row(n++, 'queue', 'Priority Queue: antrean AI didahulukan'),
    row(n++, 'sliders', 'Pengaturan AI lanjutan: temperature, effort, maks token'),
    row(n++, 'perm', 'Izin agent: Bebas, Tanya, Blokir'),
    row(n++, 'banner', 'Banner akun: gambar, GIF, atau video'),
    row(n++, 'folders', 'Banyak proyek'),
    row(n++, 'exp', 'Export proyek tanpa batas (Free: ' + p.free.exp + ' kali per bulan)'),
    row(n++, 'disk', 'Penyimpanan ' + fb(p.pro.quota) + ' (Free: ' + fb(p.free.quota) + ')'),
    row(n++, 'hist', 'Backup dan riwayat versi'),
    row(n++, 'code', 'Code review, debugging, refactoring, dan analisis keamanan AI'),
    row(n++, 'help', 'Bantuan prioritas: laporan ditangani lebih dulu')
  ].join('');
  let m = 0;
  const fr = [
    row(m++, 'chat', num(p.free.ai) + ' pesan AI per minggu'),
    row(m++, 'models', 'OpenAI, Claude, Gemini, DeepSeek, Qwen'),
    row(m++, 'agent', 'Mode asisten (chat)'),
    row(m++, 'disk', 'Penyimpanan ' + fb(p.free.quota)),
    row(m++, 'exp', 'Export proyek ' + p.free.exp + ' kali per bulan'),
    row(m++, 'help', 'Bantuan dengan antrean biasa')
  ].join('');

  const proCard =
    '<div class="kt-card kt-pro" style="--c:0">'
    +   '<div class="kt-name"><span class="kt-nm">Pro</span>'
    +     '<span class="kt-badge">' + ic('clock', 'kt-sm') + (pro ? 'Aktif' : ended ? 'Habis' : p.days + ' hari') + '</span></div>'
    +   '<div class="kt-sub">Semua AI dan alat developer</div>'
    +   '<div class="kt-desc">' + (pro ? 'Aktif sampai ' + (T.until ? c.tDate(T.until) : 'selamanya') + '. ' : ended ? 'Habis pada ' + c.tDate(T.until) + '. ' : '') + 'Semua model, Mode Agent, banner, banyak proyek, dan penyimpanan ' + fb(p.pro.quota) + '.</div>'
    +   '<button class="kt-btn kt-main" id="hkPay" data-t="' + (user ? 'pay' : 'login') + '">' + ic('spark', 'kt-fill kt-sm') + '<span>' + cta + '</span></button>'
    +   '<div class="kt-err" id="hkErr" role="alert" hidden></div>'
    +   (st.opt && st.opt.no ? '<button class="kt-link" data-t="no">' + esc(st.opt.no) + '</button>' : '')
    +   '<div class="kt-price"><span class="kt-rp">Rp</span><span class="kt-big" id="hkTierP">' + num(p.price) + '</span><span class="kt-per">/ ' + p.days + ' hari</span></div>'
    +   (pro ? meter : '')
    +   '<div class="kt-list">' + pr + '</div>'
    +   '<div class="kt-soon">Segera: sesi terminal tambahan, background tasks, sinkronisasi tambahan.</div>'
    +   '<div class="kt-pay"><span class="kt-pl">Metode pembayaran</span><span class="kt-chips">' + chip('qris', 'QRIS') + chip('gopay', 'GoPay') + chip('dana', 'DANA') + bank + '</span></div>'
    +   '<div class="kt-fine"><u>Dibayar lewat Midtrans.</u> Perpanjang kapan saja, sisa masa aktif ditambah ' + p.days + ' hari. Tanpa langganan otomatis.</div>'
    + '</div>';
  const freeCard =
    '<div class="kt-card kt-free" style="--c:1">'
    +   '<div class="kt-name"><span class="kt-nm">Free</span></div>'
    +   '<div class="kt-sub">Coba HKA</div>'
    +   '<div class="kt-desc">Aktif otomatis untuk semua akun. Saat Pro habis, akun kembali ke paket ini.</div>'
    +   '<button class="kt-btn kt-ghost" disabled>' + (pro ? 'Aktif lagi saat Pro habis' : 'Paket Anda saat ini') + '</button>'
    +   '<div class="kt-price"><span class="kt-rp">Rp</span><span class="kt-big">0</span><span class="kt-per">/ bulan</span></div>'
    +   (!pro ? meter : '')
    +   '<div class="kt-list">' + fr + '</div>'
    +   '<div class="kt-fine">Batas pesan AI mingguan berlaku untuk mencegah penyalahgunaan.</div>'
    + '</div>';
  const timCard =
    '<div class="kt-card kt-tim" style="--c:0">'
    +   '<div class="kt-name"><span class="kt-nm">Tim</span><span class="kt-badge">' + ic('clock', 'kt-sm') + 'Segera</span></div>'
    +   '<div class="kt-sub">Untuk banyak akun dalam satu tim</div>'
    +   '<div class="kt-desc">Paket tim belum tersedia. Untuk sekarang, pakai Pro pribadi.</div>'
    +   '<button class="kt-btn kt-ghost" disabled>Segera hadir</button>'
    + '</div>';

  const sc0 = root.querySelector('.kt-scroll'), y0 = sc0 ? sc0.scrollTop : 0;
  root.classList.toggle('kt-anim', first);
  root.innerHTML =
    '<div class="kt-dots"></div>'
    + '<div class="kt-scroll">'
    + '<div class="kt-top"><div class="kt-topin"><div class="kt-h1" role="heading" aria-level="1">Pilih paket HKA</div>'
    +   '<button class="kt-x" data-t="back" aria-label="Tutup">' + ic('close') + '</button></div></div>'
    + '<div class="kt-wrap">'
    + (st.why ? '<div class="kt-note" role="status">' + esc(st.why) + '</div>' : '')
    + '<div class="kt-seg" data-v="' + seg + '" role="tablist"><span class="kt-pill"></span>'
    +   '<button class="kt-sb' + (seg === 'me' ? ' kt-a' : '') + '" data-t="seg" data-v="me" role="tab">Pribadi</button>'
    +   '<button class="kt-sb' + (seg === 'tim' ? ' kt-a' : '') + '" data-t="seg" data-v="tim" role="tab">Tim</button></div>'
    + '<div class="kt-cards' + (fade === true ? ' kt-fade' : '') + '">' + (seg === 'tim' ? timCard : proCard + freeCard) + '</div>'
    + '</div></div>';
  const sc1 = root.querySelector('.kt-scroll');
  if (sc1 && y0) sc1.scrollTop = y0;

  if (first && shown) countUp(p.price);
}

function countUp(to) {
  first = false;
  const el = D.getElementById('hkTierP');
  if (!el || RM) return;
  const t0 = performance.now(), dur = 650;
  (function f(t) {
    const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
    el.textContent = num(Math.round(to * e));
    if (k < 1) requestAnimationFrame(f); else el.textContent = num(to);
  })(t0);
}

function open(o, quiet) {
  st = o || {};
  build();
  lastFocus = D.activeElement;
  first = true;
  seg = 'me';
  shown = true;
  render();
  if (!quiet && !isT()) { try { history.pushState({hkTier: 1}, '', '/tier/'); pushed = true; } catch (e) { pushed = false; } } else if (!quiet) pushed = false;
  D.documentElement.style.overflow = 'hidden';
  { const sc = root.querySelector('.kt-scroll'); if (sc) sc.scrollTop = 0; }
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
#hkTier{--sf:var(--tray);--glass:var(--card);--pro-bg:var(--card);--bar:var(--bg);
--ln:var(--hl);--tx:var(--t1);--mu:var(--t2);--ac:var(--ink);--on:var(--onink);--wk:var(--hs);--dot:var(--hl);
--raise:none;--raise-s:0 1px 2px var(--sh);--inset:none;--shd:0 18px 40px -28px var(--sh);
position:fixed;inset:0;z-index:9999;overflow:hidden;background:var(--bg);color:var(--tx);
font-family:var(--ui,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif);font-size:15px;line-height:1.4;text-align:left;
visibility:hidden;opacity:0;transform:translateY(18px);transition:transform .34s cubic-bezier(.2,.8,.2,1),opacity .24s ease,visibility 0s .34s}
#hkTier:focus{outline:none}
#hkTier.kt-on{visibility:visible;opacity:1;transform:none;transition-delay:0s}
/* reset: buang gaya aplikasi yang bocor ke elemen di dalam halaman ini */
#hkTier div,#hkTier span,#hkTier button,#hkTier img{all:revert;box-sizing:border-box}
/* dot grid, memudar ke bawah */
#hkTier .kt-dots{position:absolute;inset:0;pointer-events:none;background-image:radial-gradient(var(--dot) 1px,transparent 1.3px);background-size:22px 22px;background-position:11px 11px;
-webkit-mask-image:linear-gradient(#000 0,rgba(0,0,0,.55) 38%,transparent 82%);mask-image:linear-gradient(#000 0,rgba(0,0,0,.55) 38%,transparent 82%)}
#hkTier .kt-scroll{position:absolute;inset:0;overflow-y:auto;overscroll-behavior:contain;scroll-behavior:smooth;-webkit-overflow-scrolling:touch;scrollbar-width:thin;scrollbar-color:var(--wk) transparent}
/* bar atas kaca, menempel saat scroll */
#hkTier .kt-top{position:sticky;top:0;z-index:3;padding:calc(4px + env(safe-area-inset-top)) 16px 4px;background:var(--bar);border-bottom:1px solid var(--ln);
-webkit-backdrop-filter:blur(6px);backdrop-filter:blur(6px)}
#hkTier .kt-topin{display:flex;align-items:center;justify-content:space-between;gap:12px;max-width:880px;margin:0 auto;min-height:40px}
#hkTier .kt-h1{display:block;font-size:20px;line-height:1.2;font-weight:700;letter-spacing:-.015em}
#hkTier .kt-x{display:grid;place-items:center;flex:none;width:36px;height:36px;padding:0;border:1px solid var(--ln);border-radius:12px;background:var(--sf);color:var(--tx);box-shadow:none;cursor:pointer;font:inherit;transition:box-shadow .15s,transform .12s}
#hkTier .kt-x:active{box-shadow:var(--inset);transform:scale(.97)}
#hkTier .kt-svg{display:block;width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:2.1;stroke-linecap:butt;stroke-linejoin:miter}
#hkTier .kt-svg.kt-sm{width:15px;height:15px}
#hkTier button:focus-visible{outline:2px solid var(--ac);outline-offset:2px}
#hkTier .kt-wrap{display:block;max-width:480px;margin:0 auto;padding:26px 16px calc(52px + env(safe-area-inset-bottom))}
#hkTier .kt-note{display:block;margin:0 0 20px;padding:10px 13px;border:1px solid var(--ln);border-radius:14px;background:var(--glass);font-size:13.5px;line-height:1.45;
-webkit-backdrop-filter:blur(6px);backdrop-filter:blur(6px)}
#hkTier .kt-cards{display:grid;gap:22px}
/* kartu kaca */
#hkTier .kt-card{display:block;padding:28px 24px 30px;border-radius:18px;border:1px solid var(--ln);background:var(--glass);box-shadow:var(--shd);
-webkit-backdrop-filter:blur(6px);backdrop-filter:blur(6px)}
#hkTier .kt-pro{background:var(--pro-bg);border-color:var(--ac);box-shadow:0 0 0 1px var(--ac),var(--shd)}
#hkTier.kt-on.kt-anim .kt-card{animation:ktUp .5s cubic-bezier(.2,.8,.2,1) backwards;animation-delay:calc(var(--c) * 90ms + 40ms)}
@keyframes ktUp{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
#hkTier .kt-name{display:flex;align-items:baseline;justify-content:space-between;gap:10px}
#hkTier .kt-nm{display:block;font-size:19px;font-weight:700;letter-spacing:-.02em}
#hkTier .kt-st{display:block;font-size:12.5px;color:var(--mu);text-align:right}
#hkTier .kt-st.kt-off{color:var(--er)}
#hkTier .kt-sub{display:block;margin-top:26px;font-size:17px;line-height:1.3;font-weight:700;letter-spacing:-.01em}
#hkTier .kt-desc{display:block;margin-top:10px;font-size:14.5px;line-height:1.7;color:var(--mu)}
#hkTier .kt-btn{display:block;width:100%;min-height:54px;margin-top:26px;padding:13px 16px;border:0;border-radius:14px;font:inherit;font-size:16px;font-weight:700;text-align:center;cursor:pointer;transition:transform .12s ease,box-shadow .2s,opacity .15s}
#hkTier .kt-btn:active:not(:disabled){transform:scale(.985)}
#hkTier .kt-main{display:flex;align-items:center;justify-content:center;gap:8px;background:var(--ac);color:var(--on);box-shadow:none}
#hkTier .kt-main:hover:not(:disabled){background:var(--inkh,var(--ac));opacity:.92}
#hkTier .kt-main:disabled{opacity:.6;cursor:wait}
#hkTier .kt-ghost{background:var(--sf);color:var(--mu);box-shadow:none;border:1px solid var(--ln);cursor:default;font-weight:600}
#hkTier .kt-btn.ld::after{content:"";display:inline-block;width:13px;height:13px;margin-left:8px;border:2px solid var(--wk);border-top-color:currentColor;border-radius:50%;vertical-align:-2px;animation:ktSpin .8s linear infinite}
@keyframes ktSpin{to{transform:rotate(360deg)}}
#hkTier .kt-err{display:block;margin-top:10px;padding:9px 12px;border:1px solid var(--er);border-radius:12px;font-size:13px;line-height:1.4;color:var(--er)}
#hkTier .kt-err[hidden]{display:none}
#hkTier .kt-link{display:block;margin:10px auto 0;padding:6px 10px;border:0;background:none;color:var(--mu);font:inherit;font-size:13px;text-decoration:underline;cursor:pointer}
#hkTier .kt-price{display:flex;align-items:baseline;gap:6px;margin-top:30px}
#hkTier .kt-rp{display:block;font-size:15px;font-weight:600;color:var(--mu);margin-right:-2px}
#hkTier .kt-big{display:block;font-size:34px;line-height:1;font-weight:700;letter-spacing:-.03em;font-variant-numeric:tabular-nums;color:var(--tx)}
#hkTier .kt-per{display:block;font-size:13.5px;color:var(--mu)}
#hkTier .kt-meter{display:block;height:8px;margin-top:16px;border-radius:4px;background:var(--sf);border:1px solid var(--ln);overflow:hidden}
#hkTier .kt-meter span{display:block;height:100%;border-radius:4px;background:var(--ac);transform-origin:left;animation:ktGrow .7s .3s cubic-bezier(.2,.8,.2,1) backwards}
@keyframes ktGrow{from{transform:scaleX(0)}}
#hkTier .kt-use{display:block;margin-top:7px;font-size:12.5px;color:var(--mu)}
#hkTier .kt-list{display:grid;gap:22px;margin-top:30px}
#hkTier .kt-row{display:grid;grid-template-columns:26px 1fr;gap:18px;align-items:start}
#hkTier.kt-on.kt-anim .kt-row{animation:ktUp .42s cubic-bezier(.2,.8,.2,1) backwards;animation-delay:calc(var(--i) * 28ms + 200ms)}
#hkTier .kt-ic{display:grid;place-items:center;width:26px;height:24px;color:var(--mu)}
#hkTier .kt-ic .kt-svg{width:22px;height:22px}
#hkTier .kt-pro .kt-ic{color:var(--ac)}
#hkTier .kt-rt{display:block;font-size:15.5px;line-height:1.5;font-weight:500}
#hkTier .kt-soon{display:block;margin-top:26px;font-size:12.5px;line-height:1.45;color:var(--mu)}
#hkTier .kt-pay{display:block;margin-top:24px;padding-top:24px;border-top:1px solid var(--ln)}
#hkTier .kt-pl{display:block;margin-bottom:9px;font-size:12.5px;font-weight:700;color:var(--mu)}
#hkTier .kt-chips{display:flex;flex-wrap:wrap;gap:8px}
#hkTier .kt-chip{display:inline-flex;align-items:center;gap:6px;height:32px;padding:0 11px;border-radius:10px;background:#fff;color:#1b1b22;font-size:12.5px;font-weight:700;border:1px solid var(--ln);box-shadow:none}
#hkTier .kt-pi{display:block;width:auto;height:15px;max-width:34px;object-fit:contain}
#hkTier .kt-fine{display:block;margin-top:20px;font-size:13px;line-height:1.65;color:var(--mu)}
#hkTier .kt-svg.kt-fill{fill:currentColor;stroke:none}
#hkTier .kt-h1,#hkTier .kt-nm,#hkTier .kt-sub,#hkTier .kt-big{font-family:var(--fig,var(--ui,system-ui,sans-serif))}
#hkTier .kt-pk{display:block;width:20px;height:20px;background:currentColor;-webkit-mask:var(--m) center/contain no-repeat;mask:var(--m) center/contain no-repeat}
#hkTier .kt-pk.kt-sm{width:15px;height:15px}
#hkTier .kt-ic .kt-pk{width:24px;height:24px}
#hkTier .kt-x .kt-pk{width:16px;height:16px}
#hkTier .kt-main .kt-pk{width:20px;height:20px}
#hkTier .kt-main .kt-svg{width:22px;height:22px}
#hkTier .kt-badge{display:inline-flex;align-items:center;gap:6px;padding:9px 14px;border-radius:999px;background:var(--sf);color:var(--tx);border:1px solid var(--ln);font-size:12px;font-weight:700;letter-spacing:.04em;text-transform:uppercase}
/* toggle Pribadi / Tim: lintasan cekung, penanda timbul yang bergeser */
#hkTier .kt-seg{position:relative;display:flex;width:max-content;margin:6px auto 30px;padding:5px;border-radius:14px;background:var(--sf);border:1px solid var(--ln)}
#hkTier .kt-pill{position:absolute;top:5px;left:5px;width:calc(50% - 5px);height:40px;border-radius:10px;background:var(--card);border:1px solid var(--ln);box-shadow:var(--raise-s);transition:transform .32s cubic-bezier(.2,.8,.2,1)}
#hkTier .kt-seg[data-v=tim] .kt-pill{transform:translateX(100%)}
#hkTier .kt-sb{position:relative;z-index:1;min-width:112px;height:40px;padding:0 14px;border:0;border-radius:10px;background:none;color:var(--mu);font:inherit;font-size:14.5px;font-weight:600;cursor:pointer;transition:color .2s}
#hkTier .kt-sb.kt-a{color:var(--tx)}
#hkTier .kt-cards.kt-fade{animation:ktFade .28s ease both}
@keyframes ktFade{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
/* tablet */
@media(min-width:620px){#hkTier .kt-wrap{max-width:520px;padding-top:22px}}
/* desktop: dua kolom, kartu Free menempel saat scroll */
@media(min-width:900px){
#hkTier .kt-top{padding-left:24px;padding-right:24px}
#hkTier .kt-topin{max-width:832px}
#hkTier .kt-wrap{max-width:880px;padding:32px 24px 64px}
#hkTier .kt-cards{grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);gap:22px;align-items:start}
#hkTier .kt-card{padding:32px 28px 34px}
#hkTier .kt-free{position:sticky;top:84px}
#hkTier .kt-nm{font-size:22px}
}
@supports not ((backdrop-filter:blur(1px)) or (-webkit-backdrop-filter:blur(1px))){
#hkTier .kt-card,#hkTier .kt-note{background:var(--sf)}#hkTier .kt-top{background:var(--bg)}}
@media(prefers-reduced-motion:reduce){#hkTier,#hkTier *{animation:none!important;transition:none!important;scroll-behavior:auto!important}}

/* kartu Tier di Pengaturan: rata, pakai token HKA */
.hkpc{background:var(--card)!important;border:1px solid var(--hl)!important;box-shadow:none!important}
.hkpc .t{font-weight:700}
.hkbar i{background:var(--ink)!important}
.hkpc button.up{background:var(--ink)!important;color:var(--onink)!important;box-shadow:none!important}
.hkpb,#acc.hkpro::after{background:var(--ink)!important;color:var(--onink)!important;box-shadow:none!important}
`;
})();
