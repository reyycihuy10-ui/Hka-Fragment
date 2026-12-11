/* HKA lang: Diagnostics, IntelliSense, Hover, Quick Fix, Format, Bracket Matching, Semantic Highlighting.
   Mesin: TypeScript LanguageService + ESLint + Prettier di Web Worker (CDN, dimuat saat perlu),
   Python lewat server (/api/lsp/py: Pyright, Jedi, Black). Memakai global hka-app.js: ta, pre, ed, keys, cur, S, F, LR, lang, E, KW, WN, paint, sync, st, lint, toast. */
(()=>{
'use strict';
const xt=p=>(p.split('.').pop()||'').toLowerCase();
const TSX=new Set(['js','mjs','cjs','jsx','ts','tsx','mts','cts']);
const PF={js:'babel',mjs:'babel',cjs:'babel',jsx:'babel',ts:'typescript',tsx:'typescript',mts:'typescript',cts:'typescript',json:'json',css:'css',scss:'scss',less:'less',html:'html',htm:'html',vue:'vue',md:'markdown',yml:'yaml',yaml:'yaml'};
const API=()=>{const a=(window.HKA_API||'').replace(/\/+$/,'');return a?(/\/api$/.test(a)?a:a.replace(/\/hka$/,'')+'/hka/api'):'/hka/api'};

/* ---------- worker: TypeScript LS, ESLint, Prettier ---------- */
function W(){
const CDN='https://cdn.jsdelivr.net/npm/',TSV='typescript@5.4.5',PV='prettier@3.3.3';
let ts,svc,doc={f:'',t:'',v:0},lin;const lib={};
const get=u=>{const x=new XMLHttpRequest();x.open('GET',u,false);x.send();return x.status===200?x.responseText:undefined};
function init(){if(svc)return;importScripts(CDN+TSV+'/lib/typescript.js');ts=self.ts;
const o={target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext,moduleResolution:ts.ModuleResolutionKind.Bundler,allowJs:true,checkJs:false,jsx:ts.JsxEmit.Preserve,noEmit:true,allowNonTsExtensions:true,lib:['lib.es2022.d.ts','lib.dom.d.ts','lib.dom.iterable.d.ts']};
const rd=n=>n===doc.f?doc.t:n.startsWith('/lib/')?(n in lib?lib[n]:(lib[n]=get(CDN+TSV+n))):undefined;
svc=ts.createLanguageService({getCompilationSettings:()=>o,getScriptFileNames:()=>[doc.f],getScriptVersion:n=>n===doc.f?String(doc.v):'1',
getScriptSnapshot:n=>{const t=rd(n);return t==null?undefined:ts.ScriptSnapshot.fromString(t)},getCurrentDirectory:()=>'/',
getDefaultLibFileName:x=>'/lib/'+ts.getDefaultLibFileName(x),fileExists:n=>rd(n)!=null,readFile:rd},ts.createDocumentRegistry())}
const set=(f,t)=>{init();if(doc.f!==f||doc.t!==t)doc={f,t,v:doc.v+1}};
const IGN=new Set([2307,2580,2591,2582,2792,7016,80001]);
const sv=c=>c===0?'wa':c===1?'er':c===2?'hi':'in';
const ECFG={parserOptions:{ecmaVersion:'latest',sourceType:'module',ecmaFeatures:{jsx:true}},env:{browser:true,node:true,es2022:true},
rules:{'no-undef':'warn','no-unreachable':'warn','no-dupe-keys':'error','no-const-assign':'error','no-redeclare':'error',eqeqeq:['warn','smart'],'no-debugger':'warn','no-empty':'warn','no-self-assign':'warn','use-isnan':'error','valid-typeof':'error','no-dupe-else-if':'warn','prefer-const':'warn','no-unsafe-finally':'warn','no-fallthrough':'warn'}};
function esl(t,x){if(/^[mc]?ts|tsx$/.test(x))return[];if(lin===undefined){try{importScripts(CDN+'eslint-linter-browserify@8.57.0/linter.min.js');lin=new self.eslint.Linter()}catch(e){lin=null}}if(!lin)return[];
const off=[0];for(let i=t.indexOf('\n');i>=0;i=t.indexOf('\n',i+1))off.push(i+1);const at=(l,c)=>(off[l-1]??t.length)+c-1;
return lin.verify(t,ECFG,{filename:'x.'+(x==='jsx'?'jsx':'js')}).filter(m=>!m.fatal).map(m=>{const s=at(m.line,m.column),e=m.endLine?at(m.endLine,m.endColumn):s+1;
return{s,e:Math.max(e,s+1),sev:m.severity===2?'er':'wa',msg:m.message,src:'eslint',code:m.ruleId,fix:m.fix?{d:'Perbaiki ('+m.ruleId+')',ch:[{s:m.fix.range[0],e:m.fix.range[1],n:m.fix.text}]}:null}})}
const K={
diag({f,t,x}){set(f,t);const d=[...svc.getSyntacticDiagnostics(f),...svc.getSemanticDiagnostics(f),...svc.getSuggestionDiagnostics(f)].filter(d=>d.start!=null&&!IGN.has(d.code))
.map(d=>({s:d.start,e:d.start+(d.length||1),sev:sv(d.category),msg:ts.flattenDiagnosticMessageText(d.messageText,'\n'),src:'ts',code:d.code}));return d.concat(esl(t,x))},
sem({f,t}){set(f,t);return svc.getEncodedSemanticClassifications(f,{start:0,length:t.length},'2020').spans},
comp({f,t,p}){set(f,t);const r=svc.getCompletionsAtPosition(f,p,{includeCompletionsWithInsertText:true});if(!r)return[];
return r.entries.slice(0,3000).map(e=>({l:e.name,k:e.kind,i:e.insertText||e.name,o:e.sortText,src:e.source,data:e.data}))},
det({f,t,p,l,src,data}){set(f,t);const d=svc.getCompletionEntryDetails(f,p,l,{},src,{},data);return d&&{sig:ts.displayPartsToString(d.displayParts),doc:ts.displayPartsToString(d.documentation)}},
hover({f,t,p}){set(f,t);const q=svc.getQuickInfoAtPosition(f,p);return q&&{sig:ts.displayPartsToString(q.displayParts),doc:ts.displayPartsToString(q.documentation)}},
sig({f,t,p}){set(f,t);const h=svc.getSignatureHelpItems(f,p,{});if(!h)return null;const it=h.items[h.selectedItemIndex]||h.items[0],P=ts.displayPartsToString;
return{pre:P(it.prefixDisplayParts),ps:it.parameters.map(x=>P(x.displayParts)),sep:P(it.separatorDisplayParts),suf:P(it.suffixDisplayParts),act:h.argumentIndex,doc:P(it.documentation)}},
fix({f,t,s,e,codes,tab}){set(f,t);const fo={indentSize:tab,tabSize:tab,convertTabsToSpaces:true};let o=[];
for(const c of codes){try{o=o.concat(svc.getCodeFixesAtPosition(f,s,e,[c],fo,{}))}catch(_){}}
return o.map(x=>({d:x.description,ch:x.changes.filter(c=>c.fileName===f).flatMap(c=>c.textChanges.map(y=>({s:y.span.start,e:y.span.start+y.span.length,n:y.newText})))})).filter(x=>x.ch.length)},
async fmt({t,x,tab}){if(!self.prettier)importScripts(...['standalone','plugins/babel','plugins/estree','plugins/typescript','plugins/postcss','plugins/html','plugins/markdown','plugins/yaml'].map(n=>CDN+PV+'/'+n+'.js'));
return self.prettier.format(t,{parser:{js:'babel',mjs:'babel',cjs:'babel',jsx:'babel',ts:'typescript',tsx:'typescript',mts:'typescript',cts:'typescript',json:'json',css:'css',scss:'scss',less:'less',html:'html',htm:'html',vue:'vue',md:'markdown',yml:'yaml',yaml:'yaml'}[x],plugins:Object.values(self.prettierPlugins),tabWidth:tab})}};
onmessage=async e=>{const{id,op}=e.data;try{postMessage({id,r:await K[op](e.data)})}catch(x){postMessage({id,err:String(x&&x.message||x)})}};
}
let wk,seq=0;const PQ={};
function call(op,a){if(!wk){wk=new Worker(URL.createObjectURL(new Blob(['('+W+')()'],{type:'text/javascript'})));
wk.onmessage=e=>{const q=PQ[e.data.id];if(!q)return;delete PQ[e.data.id];e.data.err!=null?q[1](Error(e.data.err)):q[0](e.data.r)}}
return new Promise((y,n)=>{const id=++seq;PQ[id]=[y,n];wk.postMessage({id,op,...a})})}
async function py(op,b){const r=await fetch(API()+'/lsp/py',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op,...b})});
const j=await r.json().catch(()=>null);if(!r.ok)throw Error(j&&j.error||'HTTP '+r.status);return j}
const starts=t=>{const a=[0];for(let i=t.indexOf('\n');i>=0;i=t.indexOf('\n',i+1))a.push(i+1);return a};
const lc=(t,p)=>{const b=t.lastIndexOf('\n',p-1)+1;return{line:t.slice(0,b).split('\n').length-1,col:p-b}};

/* ---------- state ---------- */
const dx=document.createElement('pre');dx.id='dx';dx.className='code';dx.setAttribute('aria-hidden','true');pre.after(dx);
const mk=(id,c)=>{const d=document.createElement('div');d.id=id;d.className='lsp '+(c||'');d.hidden=true;document.body.appendChild(d);return d};
const pc=mk('lsc'),ph=mk('lsh'),pg=mk('lsg'),pm=mk('lsm');
const lb=document.createElement('button');lb.id='lsb';lb.type='button';lb.hidden=true;lb.setAttribute('aria-label','Perbaikan cepat');
lb.innerHTML='<svg viewBox="0 0 16 16" fill="currentColor"><path d="M8 1a4.5 4.5 0 0 0-2.6 8.2c.4.3.6.7.6 1.1V11h4v-.7c0-.4.2-.8.6-1.1A4.5 4.5 0 0 0 8 1zM6 12h4v1H6zm1 2h2v1H7z"/></svg>';ed.appendChild(lb);
let DG={t:'',d:[]},BM=[],last={f:null,t:null},tA,warned=0;
const on=()=>cur&&!ed.hidden&&pre.dataset.a==null&&ta.value.length<=WN;
window.lsOwn=p=>TSX.has(xt(p))||lang(p)==='py';

/* geser rentang lama saat teks berubah, supaya garis tidak loncat sebelum analisis baru selesai */
function shift(o,n){if(o===n)return null;let p=0;const m=Math.min(o.length,n.length);while(p<m&&o.charCodeAt(p)===n.charCodeAt(p))p++;return{p,d:n.length-o.length}}
document.addEventListener('input',e=>{if(e.target!==ta)return;const t=ta.value;
const a=shift(DG.t,t);if(a){DG.d=DG.d.map(x=>({...x,s:x.s>=a.p?x.s+a.d:x.s,e:x.e>a.p?Math.max(a.p,x.e+a.d):x.e})).filter(x=>x.e>x.s&&x.s>=0);DG.t=t}
if(SEM&&SEM.t!==t){const b=shift(SEM.t,t);if(b){const m=new Map();for(const[k,v]of SEM.m)if(k+v[0]<=b.p)m.set(k,v);else if(k>=b.p&&k+b.d>=0)m.set(k+b.d,v);SEM={t,m}}}},true);

/* ---------- overlay: squiggles, bracket match, caret anchor ---------- */
const OPN='([{',CLS=')]}';
function match(t,p){const strip=t.replace(/\/\*[\s\S]*?\*\/|\/\/[^\n]*|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`/g,m=>' '.repeat(m.length));
for(const q of[p,p-1]){const c=strip[q],i=OPN.indexOf(c),j=CLS.indexOf(c);if(q<0||(i<0&&j<0))continue;
const o=i>=0?c:OPN[j],cl=i>=0?CLS[i]:c,dir=i>=0?1:-1;let d=0;for(let k=q;k>=0&&k<strip.length;k+=dir){if(strip[k]===o)d+=dir;else if(strip[k]===cl)d-=dir;if(d===0)return[q,k]}return[q]}return[]}
function draw(){if(!on()){dx.textContent='';lb.hidden=true;return}const t=ta.value,c=ta.selectionStart;
BM=t.length<2e5?match(t,c):[];const ev=[];let pe=0;
for(const d of[...DG.d].sort((a,b)=>a.s-b.s)){let s=Math.max(d.s,pe),e=Math.min(d.e,t.length);if(e<=s){if(s<t.length||!t.length)continue;s=t.length-1;e=t.length}
if(t.slice(s,e)==='\n'&&s>0){s--;e--}if(e<=s)continue;ev.push([s,1,`<span class="sq ${d.sev}">`],[e,0,'</span>']);pe=e}
for(const b of BM)ev.push([b,2,'<span class="bm">'],[b+1,-1,'</span>']);ev.push([c,3,'<span id="dxc"></span>']);ev.sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
let o='',i=0;for(const[p,,h]of ev){o+=E(t.slice(i,p))+h;i=p}dx.innerHTML=o+E(t.slice(i))+'\n ';dx.style.tabSize=pre.style.tabSize;dx.style.transform=pre.style.transform;bulb()}
function caretRect(){const m=dx.querySelector('#dxc');return m?m.getBoundingClientRect():ta.getBoundingClientRect()}
function bulb(){const t=ta.value,c=ta.selectionStart,b=t.lastIndexOf('\n',c-1)+1,e=(t.indexOf('\n',c)+1||t.length+1)-1;
const has=document.activeElement===ta&&DG.t===t&&DG.d.some(d=>d.sev!=='hi'&&d.s<=e&&d.e>=b);lb.hidden=!has;if(!has)return;
const r=caretRect(),er=ed.getBoundingClientRect();lb.style.top=(r.top-er.top+(r.height-20)/2)+'px';lb.style.left='2px'}
let rq;const later=()=>{cancelAnimationFrame(rq);rq=requestAnimationFrame(draw)};
ta.addEventListener('scroll',()=>{dx.style.transform=pre.style.transform;later();hide(ph)});
document.addEventListener('selectionchange',()=>{if(document.activeElement===ta){later();if(!pg.hidden)sigSoon()}});
new MutationObserver(()=>{later();if(cur!==last.f||ta.value!==last.t)schedule()}).observe(pre,{childList:true});

/* ---------- diagnostics + semantic ---------- */
const ST=['ty','ty','ty','ty','ty','ty','pa','va','cn','pr','fn','fn'];
function setDiag(d,t){DG={t,d};const L=starts(t),ln=p=>{let a=0,b=L.length-1;while(a<b){const m=(a+b+1)>>1;if(L[m]<=p)a=m;else b=m-1}return a+1};
const R=d.filter(x=>x.sev!=='hi').map(x=>({sev:x.sev==='er'?'er':'wa',line:ln(x.s),msg:(x.src?x.src+': ':'')+x.msg})).sort((a,b)=>(a.sev===b.sev?0:a.sev==='er'?-1:1)||a.line-b.line);
if(lsOwn(cur)){LR={p:cur,t:F[cur],R,ok:[],er:R.filter(x=>x.sev==='er').length,wa:R.filter(x=>x.sev==='wa').length};st()}draw()}
function schedule(){clearTimeout(tA);if(!on())return;const py_=lang(cur)==='py';tA=setTimeout(analyze,py_?1200:350)}
async function analyze(){if(!on())return;const f=cur,t=ta.value,x=xt(f),l=lang(f);last={f,t};
try{if(TSX.has(x)){const[d,s]=await Promise.all([call('diag',{f,t,x}),call('sem',{f,t})]);if(f!==cur)return;
const m=new Map();for(let i=0;i<s.length;i+=3){const ty=(s[i+2]>>8)-1,md=s[i+2]&255;let k=ST[ty];if(!k)continue;if(ty===7&&md&8)k='cn';m.set(s[i],[s[i+1],k])}
SEM={t,m};setDiag(d,t);if(ta.value===t){paint();sync()}}
else if(l==='py'){const r=await py('diag',{text:t});if(f!==cur)return;const L=starts(t),at=(a,b)=>Math.min((L[a]??t.length)+b,t.length);
setDiag(r.d.map(q=>({s:at(q.l,q.c),e:Math.max(at(q.el,q.ec),at(q.l,q.c)+1),sev:q.sev,msg:q.msg,src:q.src,code:q.code})),t)}
else if(['html','css','json'].includes(l)){const L=starts(t),r=lint(t,l);
setDiag(r.R.map(q=>{const b=L[q.line-1]??0,e=(t.indexOf('\n',b)+1||t.length+1)-1,ws=t.slice(b,e).match(/^\s*/)[0].length;return{s:Math.min(b+ws,Math.max(b,e-1)),e:Math.max(e,b+1),sev:q.sev,msg:q.msg}}),t)}
else{DG={t,d:[]};draw()}}catch(e){if(!warned++)toast('Layanan bahasa tidak tersedia: '+e.message)}}

/* ---------- popups ---------- */
function hide(...a){for(const p of a)p.hidden=true}
function place(p,r,above){p.hidden=false;const h=p.offsetHeight,w=p.offsetWidth,vw=innerWidth,vh=innerHeight;
let y=above?r.top-h-4:r.bottom+2;if(!above&&y+h>vh&&r.top-h-4>0)y=r.top-h-4;if(above&&y<0)y=r.bottom+2;
p.style.left=Math.max(4,Math.min(r.left,vw-w-4))+'px';p.style.top=Math.max(4,y)+'px'}

/* ---------- IntelliSense ---------- */
const KI={function:'fn',method:'fn','local function':'fn',constructor:'fn',def:'fn',var:'va',let:'va',const:'va','local var':'va',parameter:'va',param:'va',instance:'va',statement:'va',
property:'pr',getter:'pr',setter:'pr',class:'ty',interface:'ty',type:'ty',enum:'ty',alias:'ty',module:'ty','enum member':'va',keyword:'kw'};
const KL={fn:'ƒ',va:'x',pr:'p',ty:'C',kw:'k'};
const C={open:0,items:[],i:0,a:0,f:null,dt:0};
const word=(t,p)=>{let a=p;while(a>0&&/[\w$]/.test(t[a-1]))a--;return a};
function rank(items,w){const lw=w.toLowerCase();return items.filter(x=>x.l!==w&&(!lw||x.l.toLowerCase().includes(lw)))
.sort((a,b)=>(a.l.toLowerCase().startsWith(lw)?0:1)-(b.l.toLowerCase().startsWith(lw)?0:1)||String(a.o||'').localeCompare(String(b.o||''))||a.l.localeCompare(b.l)).slice(0,80)}
async function complete(force){if(!on())return;const f=cur,t=ta.value,p=ta.selectionStart,a=word(t,p),w=t.slice(a,p),x=xt(f),l=lang(f);
if(!force&&!w&&t[p-1]!=='.')return closeC();let it=[];
try{if(TSX.has(x))it=await call('comp',{f,t,p});else if(l==='py')it=(await py('comp',{text:t,...lc(t,p)})).items;}catch(e){it=[]}
if(!it.length||l!=='js'&&l!=='py'){const seen=new Set(it.map(i=>i.l));for(const m of t.matchAll(/[A-Za-z_$][\w$]{2,}/g))if(!seen.has(m[0])){seen.add(m[0]);it.push({l:m[0],k:'text'})}
for(const k of(KW[l]||'').split(' '))if(k&&!seen.has(k)){seen.add(k);it.push({l:k,k:'keyword'})}}
if(ta.value!==t||ta.selectionStart!==p)return;it=rank(it,w);if(!it.length)return closeC();Object.assign(C,{open:1,items:it,i:0,a,f});drawC()}
function drawC(){pc.innerHTML='<div class="ls" role="listbox">'+C.items.map((x,i)=>{const k=KI[x.k]||'x';return`<div class="o${i===C.i?' on':''}" role="option" data-i="${i}"><b class="ki ${k}">${KL[k]||'·'}</b><span>${E(x.l)}</span><small>${E(x.k||'')}</small></div>`}).join('')+'</div><div class="dt" hidden></div>';
place(pc,caretRect());pc.querySelector('.on')?.scrollIntoView({block:'nearest'});detail()}
function detail(){clearTimeout(C.dt);const x=C.items[C.i],box=pc.querySelector('.dt');if(!x||!box||!TSX.has(xt(C.f)))return;
C.dt=setTimeout(async()=>{try{const t=ta.value,d=await call('det',{f:C.f,t,p:ta.selectionStart,l:x.l,src:x.src,data:x.data});
if(!d||C.items[C.i]!==x)return;box.textContent=d.sig+(d.doc?'\n\n'+d.doc:'');box.hidden=false}catch(e){}},120)}
function closeC(){C.open=0;hide(pc)}
function accept(){const x=C.items[C.i];if(!x)return closeC();const p=ta.selectionStart;closeC();ta.setSelectionRange(C.a,p);document.execCommand('insertText',false,x.i||x.l)}
pc.addEventListener('mousedown',e=>{e.preventDefault();const o=e.target.closest('.o');if(o){C.i=+o.dataset.i;accept()}});

/* signature help */
let sgT;const sigSoon=()=>{clearTimeout(sgT);sgT=setTimeout(signature,60)};
async function signature(){if(!on())return hide(pg);const f=cur,t=ta.value,p=ta.selectionStart;let h=null;
try{if(TSX.has(xt(f)))h=await call('sig',{f,t,p});else if(lang(f)==='py')h=await py('sig',{text:t,...lc(t,p)})}catch(e){}
if(!h||ta.value!==t)return hide(pg);const sep=h.sep||', ';
pg.innerHTML=E(h.pre)+h.ps.map((x,i)=>i===h.act?`<span class="ap">${E(x)}</span>`:E(x)).join(E(sep))+E(h.suf)+(h.doc?'\n'+E(h.doc):'');place(pg,caretRect(),1)}

/* ---------- Hover ---------- */
function posAt(x,y){ta.style.pointerEvents='none';dx.style.pointerEvents='auto';let n,o;
try{if(document.caretPositionFromPoint){const c=document.caretPositionFromPoint(x,y);if(c){n=c.offsetNode;o=c.offset}}else{const c=document.caretRangeFromPoint(x,y);if(c){n=c.startContainer;o=c.startOffset}}}
finally{ta.style.pointerEvents='';dx.style.pointerEvents=''}if(!n||!dx.contains(n)||n.nodeType!==3)return-1;
const rg=document.createRange(),k=Math.min(o,n.length-1);if(k<0)return-1;rg.setStart(n,k);rg.setEnd(n,k+1);const r=rg.getBoundingClientRect();if(x<r.left-1||x>r.right+1||y<r.top-1||y>r.bottom+1)return-1;
let p=0;const w=document.createTreeWalker(dx,NodeFilter.SHOW_TEXT);for(let t;(t=w.nextNode());){if(t===n)return p+k;p+=t.length}return-1}
let hvT,hvP=-1;
ta.addEventListener('mousemove',e=>{if(e.buttons)return;clearTimeout(hvT);const x=e.clientX,y=e.clientY;hvT=setTimeout(()=>hover(posAt(x,y),{left:x,top:y,bottom:y+8}),450)});
ta.addEventListener('mouseleave',()=>{clearTimeout(hvT);setTimeout(()=>{if(!ph.matches(':hover'))hide(ph)},200)});
ph.addEventListener('mouseleave',()=>hide(ph));
async function hover(p,r){if(!on()||p<0)return hide(ph);const f=cur,t=ta.value;if(!/[\w$]/.test(t[p]||'')&&!DG.d.some(d=>d.s<=p&&p<d.e))return hide(ph);hvP=p;
const dm=DG.t===t?DG.d.filter(d=>d.s<=p&&p<d.e):[];let q=null;
try{if(TSX.has(xt(f)))q=await call('hover',{f,t,p});else if(lang(f)==='py')q=await py('hover',{text:t,...lc(t,p)})}catch(e){}
if(hvP!==p||ta.value!==t)return;if(!dm.length&&!(q&&q.sig))return hide(ph);
ph.innerHTML=(dm.length?'<div class="dm">'+dm.map(d=>`<div><b class="${d.sev}">●</b> ${E(d.msg)}${d.src?` <small>${E(d.src)}${d.code?'('+E(String(d.code))+')':''}</small>`:''}</div>`).join('')+'</div>':'')
+(q&&q.sig?`<div class="sg">${E(q.sig)}</div>`+(q.doc?`<div>${E(q.doc)}</div>`:''):'');place(ph,r)}

/* ---------- Quick Fix ---------- */
function edits(ch){ta.focus();for(const c of[...ch].sort((a,b)=>b.s-a.s)){ta.setSelectionRange(c.s,c.e);document.execCommand('insertText',false,c.n)}}
async function quickFix(){if(!on())return;const f=cur,t=ta.value,c=ta.selectionStart,b=t.lastIndexOf('\n',c-1)+1,e=(t.indexOf('\n',c)+1||t.length+1)-1,ind=t.slice(b).match(/^[ \t]*/)[0];
const ds=DG.t===t?DG.d.filter(d=>d.s<=e&&d.e>=b&&d.sev!=='hi'):[];const A=[];
for(const d of ds){if(d.fix)A.push(d.fix);
if(d.src==='eslint'&&d.code)A.push({d:`Nonaktifkan ${d.code} untuk baris ini`,ch:[{s:b,e:b,n:`${ind}// eslint-disable-next-line ${d.code}\n`}]});
if(d.src==='pyright'||d.src==='python')A.push({d:'Abaikan baris ini (# type: ignore)',ch:[{s:e,e,n:'  # type: ignore'}]})}
const tc=ds.filter(d=>d.src==='ts');if(tc.length){try{A.push(...await call('fix',{f,t,s:Math.min(...tc.map(d=>d.s)),e:Math.max(...tc.map(d=>d.e)),codes:[...new Set(tc.map(d=>d.code))],tab:S.tab}))}catch(_){}}
if(ta.value!==t)return;const seen=new Set(),U=A.filter(a=>!seen.has(a.d)&&seen.add(a.d));if(!U.length)return toast('Tidak ada perbaikan cepat');
pm.innerHTML='<div class="ls" role="menu">'+U.map((a,i)=>`<div class="o${i?'':' on'}" role="menuitem" data-i="${i}"><b class="ki ty">•</b><span>${E(a.d)}</span></div>`).join('')+'</div>';pm._a=U;pm._i=0;place(pm,caretRect())}
function pickFix(i){const a=pm._a&&pm._a[i];hide(pm);if(a)edits(a.ch)}
pm.addEventListener('mousedown',e=>{e.preventDefault();const o=e.target.closest('.o');if(o)pickFix(+o.dataset.i)});
lb.addEventListener('mousedown',e=>e.preventDefault());lb.addEventListener('click',quickFix);

/* ---------- Formatter ---------- */
async function format(){if(!cur)return;const f=cur,t=ta.value,x=xt(f),l=lang(f);let o;
try{if(PF[x])o=await call('fmt',{t,x,tab:S.tab});else if(l==='py')o=(await py('fmt',{text:t})).text;
else o=t.split('\n').map(s=>s.replace(/[ \t]+$/,'')).join('\n').replace(/\n*$/,'\n')}catch(e){return toast('Gagal merapikan: '+String(e.message).split('\n')[0])}
if(f!==cur||ta.value!==t)return;if(o===t)return toast('Sudah rapi');const p=ta.selectionStart;ta.focus();ta.select();document.execCommand('insertText',false,o);ta.setSelectionRange(Math.min(p,o.length),Math.min(p,o.length))}

/* ---------- keyboard ---------- */
let chord=0;
document.addEventListener('keydown',e=>{if(e.target!==ta)return;const mod=e.ctrlKey||e.metaKey,stop=()=>{e.preventDefault();e.stopImmediatePropagation()};
for(const[P,O]of[[pc,C],[pm,null]])if(!P.hidden){const n=O?O.items.length:pm._a.length;let i=O?O.i:pm._i;
if(e.key==='ArrowDown'||e.key==='ArrowUp'){stop();i=(i+(e.key==='ArrowDown'?1:-1)+n)%n;if(O){C.i=i;drawC()}else{pm._i=i;pm.querySelectorAll('.o').forEach((o,j)=>o.classList.toggle('on',j===i))}return}
if(e.key==='Enter'||e.key==='Tab'){stop();O?accept():pickFix(i);return}if(e.key==='Escape'){stop();hide(P);if(O)closeC();return}}
const kk=e.key.toLowerCase();if(chord&&mod&&kk==='i'){stop();chord=0;return hover(ta.selectionStart,caretRect())}if(mod&&kk==='k'){stop();chord=1;return}chord=0;
if(mod&&e.key===' '){stop();return complete(1)}if(mod&&e.key==='.'){stop();return quickFix()}
if(e.shiftKey&&e.altKey&&e.code==='KeyF'){stop();return format()}if(e.key==='Escape')hide(pg,ph)},true);
ta.addEventListener('input',e=>{const t=ta.value,p=ta.selectionStart,ch=e.data||'';hide(ph);
if(ch==='('||ch===','||!pg.hidden)sigSoon();if(ch===')')hide(pg);
if(/^[\w$.]$/.test(ch)){clearTimeout(C.t);C.t=setTimeout(()=>complete(0),lang(cur)==='py'?150:60)}else if(C.open&&!/[\w$]/.test(t[p-1]||''))closeC();else if(C.open)complete(0)});
ta.addEventListener('blur',()=>setTimeout(()=>{if(document.activeElement!==ta){closeC();hide(pg,pm);lb.hidden=true}},150));
ta.addEventListener('mousedown',()=>{closeC();hide(pg,pm)});

/* ---------- tombol di bar bawah (ponsel) ---------- */
const kb=(h,lbl,fn)=>{const b=document.createElement('button');b.type='button';b.innerHTML=h;b.setAttribute('aria-label',lbl);b.title=lbl;
b.addEventListener('mousedown',e=>e.preventDefault());b.addEventListener('click',e=>{e.stopPropagation();ta.focus();fn()});return b};
keys.prepend(kb('Saran','Saran kode (Ctrl+Space)',()=>complete(1)),kb('Fix','Perbaikan cepat (Ctrl+.)',quickFix),kb('Rapikan','Rapikan kode (Shift+Alt+F)',format));
schedule();
})();
