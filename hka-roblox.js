/* hka-roblox.js: Luau + API Roblox + UI. Dibuat untuk Hka Fragment. */
/* HkaLuau: interpreter Luau kecil (subset praktis) untuk simulator Roblox di HKA.
   Bukan Roblox asli: tidak ada VM Luau, tidak ada fisika. Satu thread JS, coroutine lewat generator. */
(function(root){'use strict';
class LuaError extends Error{constructor(v){super(typeof v==='string'?v:'error');this.value=v}}
class Multi{constructor(v){this.v=v}}
const NONE=new Multi([]),M=(...v)=>new Multi(v),NILV={};
let uid=0x1000;const ids=new WeakMap(),addr=o=>{let a=ids.get(o);if(!a){a='0x'+((uid+=0x28)+0x5a000000).toString(16).padStart(8,'0');ids.set(o,a)}return a};
class LuaUD{index(k){return undefined}setindex(k,v){throw rt('cannot write to '+this.typeof()+' member '+tostr(k))}tostring(){return 'userdata: '+addr(this)}typeof(){return 'userdata'}eq(o){return this===o}arith(op,o,rev){return undefined}len(){throw rt('attempt to get length of '+this.typeof())}}
class LuaTable{
 constructor(){this.arr=[];this.hash=new Map();this.meta=undefined;this.frozen=false}
 get(k){if(typeof k==='number'){const i=k-1;if(i>=0&&i<this.arr.length&&(i|0)===i)return this.arr[i]}return this.hash.get(k)}
 set(k,v){
  if(typeof k==='number'){
   if(k!==k)throw rt('table index is NaN');
   if(Number.isInteger(k)&&k>=1){const n=this.arr.length;
    if(k<=n){this.arr[k-1]=v;if(v===undefined&&k===n){this.arr.pop();while(this.arr.length&&this.arr[this.arr.length-1]===undefined)this.arr.pop()}return}
    if(k===n+1){if(v===undefined){this.hash.delete(k);return}this.arr.push(v);if(this.hash.size){this.hash.delete(k);let j=k+1,x;while((x=this.hash.get(j))!==undefined){this.arr.push(x);this.hash.delete(j);j++}}return}}}
  if(v===undefined)this.hash.delete(k);else this.hash.set(k,v)}
 length(){return this.arr.length}
 keys(){const ks=[];for(let i=0;i<this.arr.length;i++)if(this.arr[i]!==undefined)ks.push(i+1);for(const k of this.hash.keys())ks.push(k);return ks}
 static from(a){const t=new LuaTable();for(let i=0;i<a.length;i++)t.set(i+1,a[i]);return t}
 static obj(o){const t=new LuaTable();for(const k in o)t.set(k,o[k]);return t}
}
class Native{constructor(name,fn,gen){this.name=name;this.fn=fn;this.gen=!!gen}}
class LuaFunction{constructor(n,env){this.n=n;this.env=env}}
class Scope{constructor(p){this.v=new Map();this.p=p;this.va=null}}
class Coroutine extends LuaUD{constructor(fn){super();this.fn=fn;this.status='suspended';this.started=false;this.gen=null}typeof(){return 'thread'}tostring(){return 'thread: '+addr(this)}}
const nat=(name,fn)=>new Native(name,fn,false),gnat=(name,fn)=>new Native(name,fn,true);

/* ---------- thread saat ini ---------- */
let cur={depth:0,chunk:'?',line:0,steps:0,ctx:'server'},curCo=null,G=null,HOST={};
const STEP_LIMIT=3e6,MAX_DEPTH=380;
const rt=m=>new LuaError(cur.chunk+':'+cur.line+': '+m);
const typeName=v=>v===undefined?'nil':typeof v==='boolean'?'boolean':typeof v==='number'?'number':typeof v==='string'?'string':v instanceof LuaTable?'table':(v instanceof LuaFunction||v instanceof Native)?'function':v instanceof Coroutine?'thread':'userdata';
const typeofName=v=>v instanceof LuaUD&&!(v instanceof Coroutine)?v.typeof():typeName(v);
const truthy=v=>v!==undefined&&v!==false;

/* ---------- angka & string ---------- */
function fmtG(n,P){P=P||14;if(n!==n)return 'nan';if(n===Infinity)return 'inf';if(n===-Infinity)return '-inf';if(n===0)return (1/n<0)?'-0':'0';
 const e=n.toExponential(P-1),x=parseInt(e.slice(e.indexOf('e')+1),10);
 if(x<-4||x>=P){let m=e.slice(0,e.indexOf('e'));if(m.indexOf('.')>=0)m=m.replace(/0+$/,'').replace(/\.$/,'');return m+'e'+(x<0?'-':'+')+String(Math.abs(x)).padStart(2,'0')}
 let s=n.toFixed(Math.max(0,P-1-x));if(s.indexOf('.')>=0)s=s.replace(/0+$/,'').replace(/\.$/,'');return s}
const numStr=n=>Number.isInteger(n)&&Math.abs(n)<1e15?(Object.is(n,-0)?'-0':String(n)):fmtG(n,14);
function tostr(v){
 if(v===undefined)return 'nil';if(v===true)return 'true';if(v===false)return 'false';
 if(typeof v==='number')return numStr(v);if(typeof v==='string')return v;
 if(v instanceof LuaTable){if(v.meta){const h=v.meta.get('__tostring');if(h!==undefined){const r=callSync(h,[v])[0];if(typeof r!=='string')throw rt("'__tostring' must return a string");return r}const nm=v.meta.get('__name');if(typeof nm==='string')return nm+': '+addr(v)}return 'table: '+addr(v)}
 if(v instanceof LuaFunction)return 'function: '+addr(v);if(v instanceof Native)return 'function: builtin: '+addr(v);
 if(v instanceof LuaUD)return v.tostring();return String(v)}
function tonum(v){if(typeof v==='number')return v;if(typeof v==='string'){const s=v.trim();if(/^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/.test(s))return parseFloat(s);if(/^[+-]?0[xX][0-9a-fA-F]+$/.test(s))return s[0]==='-'?-parseInt(s.slice(1),16):parseInt(s,16)}return undefined}

/* ---------- metatable & operator ---------- */
let strlib=null;
const getmt=v=>v instanceof LuaTable?v.meta:typeof v==='string'?strMeta:undefined;
let strMeta=null;
function callSync(f,args){const g=call(f,args);const r=g.next();if(!r.done){try{g.return()}catch(e){}throw rt('attempt to yield across a metamethod/C-call boundary')}return r.value}
function index(o,k){
 if(o instanceof LuaTable){const v=o.get(k);if(v!==undefined||!o.meta)return v;const h=o.meta.get('__index');if(h===undefined)return undefined;if(h instanceof LuaTable)return index(h,k);return callSync(h,[o,k])[0]}
 if(typeof o==='string')return strlib.get(k);
 if(o instanceof LuaUD)return o.index(k);
 throw rt('attempt to index '+typeName(o)+' with '+(typeof k==='string'?"'"+k+"'":typeName(k)))}
function setindex(o,k,v){
 if(o instanceof LuaTable){
  if(o.frozen)throw rt('Attempt to modify a readonly table');
  if(o.meta){const h=o.meta.get('__newindex');if(h!==undefined&&o.get(k)===undefined){if(h instanceof LuaTable)return setindex(h,k,v);callSync(h,[o,k,v]);return}}
  if(k===undefined)throw rt('table index is nil');o.set(k,v);return}
 if(o instanceof LuaUD)return o.setindex(k,v);
 throw rt('attempt to index '+typeName(o)+' with '+(typeof k==='string'?"'"+k+"'":typeName(k)))}
const ARN={'+':['add','__add'],'-':['sub','__sub'],'*':['mul','__mul'],'/':['div','__div'],'%':['mod','__mod'],'^':['pow','__pow'],'//':['idiv','__idiv']};
function arithNum(op,a,b){switch(op){case '+':return a+b;case '-':return a-b;case '*':return a*b;case '/':return a/b;case '%':return b===0?NaN:a-Math.floor(a/b)*b;case '^':return Math.pow(a,b);case '//':return Math.floor(a/b)}}
function arith(op,a,b){
 if(typeof a==='number'&&typeof b==='number')return arithNum(op,a,b);
 const x=typeof a==='string'?tonum(a):a,y=typeof b==='string'?tonum(b):b;
 if(typeof x==='number'&&typeof y==='number')return arithNum(op,x,y);
 const ev=ARN[op][1];let h;
 if(a instanceof LuaUD){const r=a.arith(op,b,false);if(r!==undefined)return r}
 if(b instanceof LuaUD){const r=b.arith(op,a,true);if(r!==undefined)return r}
 const ma=getmt(a),mb=getmt(b);h=ma&&ma.get(ev);if(h===undefined)h=mb&&mb.get(ev);
 if(h!==undefined)return callSync(h,[a,b])[0];
 throw rt('attempt to perform arithmetic ('+ARN[op][0]+') on '+typeName(a)+' and '+typeName(b))}
function eq(a,b){if(a===b)return true;if(typeof a!=='object'||typeof b!=='object'||a===null||b===null){return false}
 if(a instanceof LuaTable&&b instanceof LuaTable){let h=a.meta&&a.meta.get('__eq');if(h===undefined)h=b.meta&&b.meta.get('__eq');if(h!==undefined)return truthy(callSync(h,[a,b])[0]);return false}
 if(a instanceof LuaUD&&b instanceof LuaUD)return a.eq(b);return false}
function lt(a,b,le){
 if(typeof a==='number'&&typeof b==='number')return le?a<=b:a<b;
 if(typeof a==='string'&&typeof b==='string')return le?a<=b:a<b;
 const ev=le?'__le':'__lt',ma=getmt(a),mb=getmt(b);let h=ma&&ma.get(ev);if(h===undefined)h=mb&&mb.get(ev);
 if(h!==undefined)return truthy(callSync(h,[a,b])[0]);
 throw rt('attempt to compare '+typeName(a)+(le?' <= ':' < ')+typeName(b))}
function concat(a,b){
 const ta=typeof a,tb=typeof b;
 if((ta==='string'||ta==='number')&&(tb==='string'||tb==='number'))return (ta==='number'?numStr(a):a)+(tb==='number'?numStr(b):b);
 const ma=getmt(a),mb=getmt(b);let h=ma&&ma.get('__concat');if(h===undefined)h=mb&&mb.get('__concat');
 if(h!==undefined)return callSync(h,[a,b])[0];
 throw rt('attempt to concatenate '+typeName(a)+' with '+typeName(b))}
function len(v){if(typeof v==='string')return v.length;if(v instanceof LuaTable){if(v.meta){const h=v.meta.get('__len');if(h!==undefined)return callSync(h,[v])[0]}return v.length()}if(v instanceof LuaUD)return v.len();throw rt('attempt to get length of '+typeName(v))}
function bin(op,a,b){
 switch(op){
  case '+':case '-':case '*':case '/':case '%':case '^':case '//':return arith(op,a,b);
  case '==':return eq(a,b);case '~=':return !eq(a,b);
  case '<':return lt(a,b,false);case '<=':return lt(a,b,true);case '>':return lt(b,a,false);case '>=':return lt(b,a,true);
  case '..':return concat(a,b)}}
function unm(a){if(typeof a==='number')return -a;const x=typeof a==='string'?tonum(a):undefined;if(x!==undefined)return -x;
 if(a instanceof LuaUD){const r=a.arith('unm',a,false);if(r!==undefined)return r}
 const m=getmt(a),h=m&&m.get('__unm');if(h!==undefined)return callSync(h,[a])[0];throw rt('attempt to perform arithmetic (unm) on '+typeName(a))}

/* ---------- lexer ---------- */
const KW=new Set(['and','break','do','else','elseif','end','false','for','function','if','in','local','nil','not','or','repeat','return','then','true','until','while']);
function lex(src,chunk){
 const T=[];let i=0,line=1;const n=src.length;
 const err=(m)=>new LuaError(chunk+':'+line+': '+m);
 const longBracket=(j)=>{if(src[j]!=='[')return -1;let k=j+1,l=0;while(src[k]==='='){l++;k++}return src[k]==='['?l:-1};
 const readLong=(j,l)=>{const close=']'+'='.repeat(l)+']';const st=j+l+2;const e=src.indexOf(close,st);if(e<0)throw err('unfinished long string');const s=src.slice(st,e);for(const c of s)if(c==='\n')line++;return [s.replace(/^\r?\n/,''),e+close.length]};
 const esc=(q)=>{let out='';
  while(i<n&&src[i]!==q){let c=src[i];
   if(c==='\n'&&q!=='`')throw err('unfinished string');
   if(c==='\\'){i++;c=src[i];
    switch(c){case 'n':out+='\n';i++;break;case 't':out+='\t';i++;break;case 'r':out+='\r';i++;break;case 'a':out+='\x07';i++;break;case 'b':out+='\b';i++;break;case 'f':out+='\f';i++;break;case 'v':out+='\v';i++;break;
     case '\n':out+='\n';line++;i++;break;case 'z':i++;while(i<n&&/\s/.test(src[i])){if(src[i]==='\n')line++;i++}break;
     case 'x':out+=String.fromCharCode(parseInt(src.substr(i+1,2),16));i+=3;break;
     case 'u':{const e=src.indexOf('}',i);out+=String.fromCodePoint(parseInt(src.slice(i+2,e),16));i=e+1;break}
     default:if(c>='0'&&c<='9'){let d=c;i++;while(d.length<3&&src[i]>='0'&&src[i]<='9')d+=src[i++];out+=String.fromCharCode(parseInt(d,10))}else{out+=c;i++}}
   }else{if(c==='\n')line++;out+=c;i++}}
  if(i>=n)throw err('unfinished string');i++;return out};
 while(i<n){
  const c=src[i];
  if(c==='\n'){line++;i++;continue}
  if(c===' '||c==='\t'||c==='\r'){i++;continue}
  if(c==='-'&&src[i+1]==='-'){i+=2;const l=longBracket(i);if(l>=0){const r=readLong(i,l);i=r[1]}else{while(i<n&&src[i]!=='\n')i++}continue}
  if(/[A-Za-z_]/.test(c)){let j=i+1;while(j<n&&/[A-Za-z0-9_]/.test(src[j]))j++;const w=src.slice(i,j);T.push({t:KW.has(w)?'kw':'name',v:w,line});i=j;continue}
  if(/[0-9]/.test(c)||(c==='.'&&/[0-9]/.test(src[i+1]||''))){
   let j=i,v;
   if(c==='0'&&/[xX]/.test(src[i+1])){j+=2;while(/[0-9a-fA-F_]/.test(src[j]||''))j++;v=parseInt(src.slice(i+2,j).replace(/_/g,''),16)}
   else if(c==='0'&&/[bB]/.test(src[i+1])){j+=2;while(/[01_]/.test(src[j]||''))j++;v=parseInt(src.slice(i+2,j).replace(/_/g,''),2)}
   else{while(/[0-9_]/.test(src[j]||''))j++;if(src[j]==='.'&&src[j+1]!=='.'){j++;while(/[0-9_]/.test(src[j]||''))j++}
    if(/[eE]/.test(src[j]||'')){let k=j+1;if(/[+-]/.test(src[k]||''))k++;if(/[0-9]/.test(src[k]||'')){j=k;while(/[0-9]/.test(src[j]||''))j++}}
    v=parseFloat(src.slice(i,j).replace(/_/g,''))}
   if(/[A-Za-z_]/.test(src[j]||''))throw err('Malformed number');
   T.push({t:'num',v,line});i=j;continue}
  if(c==='"'||c==="'"){const ln=line;i++;const s=esc(c);T.push({t:'str',v:s,line:ln});continue}
  if(c==='`'){const ln=line;i++;const parts=[];let cur_='';
   while(i<n&&src[i]!=='`'){
    if(src[i]==='{'){if(cur_){parts.push(cur_);cur_=''}i++;let d=1,st=i;while(i<n&&d>0){const ch=src[i];if(ch==='{')d++;else if(ch==='}'){d--;if(!d)break}else if(ch==='"'||ch==="'"){const q=ch;i++;while(i<n&&src[i]!==q){if(src[i]==='\\')i++;i++}}else if(ch==='\n')line++;i++}
     parts.push({src:src.slice(st,i),line:ln});i++}
    else if(src[i]==='\\'){i++;const ch=src[i];cur_+=ch==='n'?'\n':ch==='t'?'\t':ch==='r'?'\r':ch;i++}
    else{if(src[i]==='\n')line++;cur_+=src[i++]}}
   if(i>=n)throw err('unfinished string');i++;if(cur_)parts.push(cur_);T.push({t:'istr',v:parts,line:ln});continue}
  if(c==='['){const l=longBracket(i);if(l>=0){const ln=line;const r=readLong(i,l);T.push({t:'str',v:r[0],line:ln});i=r[1];continue}}
  const three=src.substr(i,3),two=src.substr(i,2);
  if(three==='...'){T.push({t:'op',v:'...',line});i+=3;continue}
  if(three==='//='||three==='..='){T.push({t:'op',v:three,line});i+=3;continue}
  if(['==','~=','<=','>=','..','//','+=','-=','*=','/=','%=','^=','->','::'].includes(two)){T.push({t:'op',v:two,line});i+=2;continue}
  if('+-*/%^#<>=(){}[];:,.?|&~'.includes(c)){T.push({t:'op',v:c,line});i++;continue}
  throw err("Unexpected character '"+c+"'")}
 T.push({t:'eof',v:'<eof>',line});return T}

/* ---------- parser ---------- */
const BP={'or':[1,1],'and':[2,2],'<':[3,3],'>':[3,3],'<=':[3,3],'>=':[3,3],'~=':[3,3],'==':[3,3],'..':[9,8],'+':[10,10],'-':[10,10],'*':[11,11],'/':[11,11],'//':[11,11],'%':[11,11],'^':[14,13]};
const UNP=12;
function parse(src,chunk){
 const K=lex(src,chunk);let p=0;
 const tk=()=>K[p],nx=()=>K[p+1]||K[K.length-1];
 const err=(m,t)=>new LuaError(chunk+':'+((t||tk()).line)+': '+m);
 const show=t=>t.t==='eof'?'<eof>':t.t==='str'?'string':String(t.v);
 const isop=v=>tk().t==='op'&&tk().v===v,iskw=v=>tk().t==='kw'&&tk().v===v;
 const acceptOp=v=>{if(isop(v)){p++;return true}return false},acceptKw=v=>{if(iskw(v)){p++;return true}return false};
 const expectOp=v=>{if(!acceptOp(v))throw err("Expected '"+v+"', got '"+show(tk())+"'")};
 const expectKw=(v,open,ln)=>{if(!acceptKw(v))throw err("Expected '"+v+"'"+(open?" (to close '"+open+"' at line "+ln+")":'')+", got '"+show(tk())+"'")};
 const ident=()=>{const t=tk();if(t.t!=='name')throw err('Expected identifier, got '+(t.t==='eof'?'<eof>':"'"+show(t)+"'"));p++;return t.v};
 let hasLocalStack=[false];
 /* tipe: dilewati */
 function skipTypeAtom(){
  if(isop('(')){skipBal('(',')');if(acceptOp('->'))skipType();return}
  if(isop('{')){skipBal('{','}');return}
  const t=tk();
  if(t.t==='name'||t.t==='kw'&&(t.v==='nil'||t.v==='true'||t.v==='false')||t.t==='str'||t.t==='num'){p++;
   if(t.v==='typeof'&&isop('(')){skipBal('(',')');return}
   while(isop('.')&&nx().t==='name'){p+=2}
   if(isop('<'))skipAngle();return}
  if(isop('...')){p++;skipType();return}
  throw err("Expected type, got '"+show(t)+"'")}
 function skipType(){acceptOp('|')||acceptOp('&');skipTypeAtom();for(;;){if(acceptOp('?'))continue;if(isop('|')||isop('&')){p++;skipTypeAtom();continue}break}}
 function skipBal(o,c){let d=0;do{if(tk().t==='eof')throw err("Expected '"+c+"'");if(isop(o))d++;else if(isop(c))d--;p++}while(d>0)}
 function skipAngle(){let d=0;do{if(tk().t==='eof')throw err("Expected '>'");if(isop('<'))d++;else if(isop('>'))d--;p++}while(d>0)}
 const pureOf=(...c)=>c.every(x=>x.pure);
 function primary(){
  const t=tk();
  if(t.t==='name'){p++;return {t:'name',v:t.v,line:t.line,pure:true}}
  if(acceptOp('(')){const e=expr(0);expectOp(')');return {t:'paren',e,line:t.line,pure:e.pure}}
  throw err("Unexpected '"+show(t)+"'"+(t.t==='eof'?'':' when parsing expression'))}
 function suffixed(){
  let e=primary();
  for(;;){const t=tk();
   if(isop('.')){p++;const nm=tk();if(nm.t!=='name'&&nm.t!=='kw')throw err('Expected identifier after .');p++;e={t:'idx',o:e,k:{t:'str',v:nm.v,pure:true},line:t.line,pure:e.pure}}
   else if(isop('[')){p++;const k=expr(0);expectOp(']');e={t:'idx',o:e,k,line:t.line,pure:e.pure&&k.pure}}
   else if(isop(':')){p++;const nm=ident();const args=callArgs();e={t:'mcall',o:e,name:nm,args,line:t.line,pure:false}}
   else if(isop('(')||t.t==='str'||isop('{')||t.t==='istr'){if(isop('(')&&t.line>K[p-1].line&&false)throw err('ambiguous syntax');const args=callArgs();e={t:'call',f:e,args,line:t.line,pure:false}}
   else break}
  return e}
 function callArgs(){
  const t=tk();
  if(t.t==='str'){p++;return [{t:'str',v:t.v,pure:true}]}
  if(t.t==='istr'){return [simple()]}
  if(isop('{'))return [tableCons()];
  expectOp('(');const a=[];if(!isop(')')){do{a.push(expr(0))}while(acceptOp(','))}expectOp(')');return a}
 function tableCons(){
  const ln=tk().line;expectOp('{');const items=[];
  while(!isop('}')){
   if(isop('[')){p++;const k=expr(0);expectOp(']');expectOp('=');items.push({k,v:expr(0)})}
   else if(tk().t==='name'&&nx().t==='op'&&nx().v==='='){const k={t:'str',v:tk().v,pure:true};p+=2;items.push({k,v:expr(0)})}
   else items.push({k:null,v:expr(0)});
   if(!acceptOp(',')&&!acceptOp(';'))break}
  expectOp('}');
  return {t:'tbl',items,line:ln,pure:items.every(i=>i.v.pure&&(!i.k||i.k.pure))}}
 function funcBody(name,ln,isMethod){
  if(isop('<'))skipAngle();expectOp('(');const params=isMethod?['self']:[];let vararg=false;
  if(!isop(')')){do{if(acceptOp('...')){vararg=true;if(acceptOp(':'))skipType();break}params.push(ident());if(acceptOp(':'))skipType()}while(acceptOp(','))}
  expectOp(')');if(acceptOp(':'))skipType();
  const body=block();expectKw('end','function',ln);
  return {t:'fn',params,vararg,body,name,chunk,line:ln,pure:true}}
 function ifExpr(){
  const ln=tk().line;p++;const c=expr(0);expectKw('then');const a=expr(0);
  let b;if(iskw('elseif')){b=ifExpr2()}else{expectKw('else');b=expr(0)}
  return {t:'if',c,a,b,line:ln,pure:pureOf(c,a,b)}}
 function ifExpr2(){const ln=tk().line;p++;const c=expr(0);expectKw('then');const a=expr(0);let b;if(iskw('elseif'))b=ifExpr2();else{expectKw('else');b=expr(0)}return {t:'if',c,a,b,line:ln,pure:pureOf(c,a,b)}}
 function simple(){
  const t=tk();
  switch(t.t){
   case 'num':p++;return {t:'num',v:t.v,pure:true};
   case 'str':p++;return {t:'str',v:t.v,pure:true};
   case 'istr':{p++;const parts=t.v.map(x=>typeof x==='string'?x:subParse(x.src,x.line));return {t:'istr',parts,line:t.line,pure:parts.every(x=>typeof x==='string'||x.pure)}}
   case 'kw':
    if(t.v==='nil'){p++;return {t:'nil',pure:true}}
    if(t.v==='true'){p++;return {t:'true',pure:true}}
    if(t.v==='false'){p++;return {t:'false',pure:true}}
    if(t.v==='function'){p++;return funcBody('anonymous',t.line,false)}
    if(t.v==='if')return ifExpr();
    break;
   case 'op':
    if(t.v==='...'){p++;return {t:'va',pure:true}}
    if(t.v==='{')return tableCons();
    break}
  return suffixed()}
 function subParse(s,ln){const sub=lex(s,chunk);sub.forEach(x=>x.line=ln);const sv=[K.slice(),p];K.length=0;K.push(...sub);p=0;const e=expr(0);if(tk().t!=='eof')throw err('Malformed interpolated string');K.length=0;K.push(...sv[0]);p=sv[1];return e}
 function expr(limit){
  let l;const t=tk();
  if(iskw('not')||isop('-')||isop('#')){p++;const e=expr(UNP);l={t:iskw&&t.v==='not'?'not':t.v==='-'?'neg':'len',e,line:t.line,pure:e.pure}}
  else l=simple();
  for(;;){
   const o=tk();
   if(o.t==='op'&&o.v==='::'){p++;skipType();continue}
   const op=(o.t==='op'||o.t==='kw')?o.v:null;const b=op&&BP[op];
   if(!b||b[0]<=limit)break;
   p++;const r=expr(b[1]);
   if(op==='and'||op==='or')l={t:op,a:l,b:r,line:o.line,pure:l.pure&&r.pure};
   else l={t:'bin',op,a:l,b:r,line:o.line,pure:l.pure&&r.pure}}
  return l}
 function exprList(){const a=[expr(0)];while(acceptOp(','))a.push(expr(0));return a}
 function block(){
  const body=[];let hasLocal=false;
  for(;;){
   const t=tk();
   if(t.t==='eof'||(t.t==='kw'&&(t.v==='end'||t.v==='else'||t.v==='elseif'||t.v==='until')))break;
   if(acceptOp(';'))continue;
   const s=statement();if(s){if(s.t==='local'||s.t==='lfn'||s.t==='gfor'&&false)hasLocal=true;body.push(s)}
   if(s&&(s.t==='return'))break}
  return {body,hasLocal}}
 function target(e){if(e.t==='name'||e.t==='idx')return e;throw err('Assignment to non-assignable expression')}
 const CA={'+=':'+','-=':'-','*=':'*','/=':'/','%=':'%','^=':'^','//=':'//','..=':'..'};
 function statement(){
  const t=tk(),ln=t.line;
  if(t.t==='kw'){
   switch(t.v){
    case 'if':{p++;const conds=[];let c=expr(0);expectKw('then');let b=block();conds.push({c,b});let els=null;
     for(;;){if(acceptKw('elseif')){c=expr(0);expectKw('then');b=block();conds.push({c,b})}else if(acceptKw('else')){els=block();expectKw('end','if',ln);break}else{expectKw('end','if',ln);break}}
     return {t:'if',conds,els,line:ln}}
    case 'while':{p++;const c=expr(0);expectKw('do');const b=block();expectKw('end','while',ln);return {t:'while',c,b,line:ln}}
    case 'do':{p++;const b=block();expectKw('end','do',ln);return {t:'do',b,line:ln}}
    case 'for':{p++;const n1=ident();
     if(isop('=')){p++;if(false);const a=expr(0);expectOp(',');const b=expr(0);let c=null;if(acceptOp(','))c=expr(0);expectKw('do');const body=block();expectKw('end','for',ln);return {t:'nfor',v:n1,a,b,c,body,line:ln}}
     const names=[n1];if(isop(':')){p++;skipType()}
     while(acceptOp(',')){names.push(ident());if(isop(':')){p++;skipType()}}
     expectKw('in');const es=exprList();expectKw('do');const body=block();expectKw('end','for',ln);return {t:'gfor',names,es,body,line:ln}}
    case 'repeat':{p++;const b=block();expectKw('until','repeat',ln);const c=expr(0);return {t:'repeat',b,c,line:ln}}
    case 'function':{p++;let nm=ident();let e={t:'name',v:nm,line:ln,pure:true};let full=nm,meth=false;
     while(isop('.')||isop(':')){const col=isop(':');p++;const k=ident();full+=(col?':':'.')+k;e={t:'idx',o:e,k:{t:'str',v:k,pure:true},line:ln,pure:true};if(col){meth=true;break}}
     const f=funcBody(full,ln,meth);return {t:'assign',targets:[e],es:[f],line:ln}}
    case 'local':{p++;
     if(acceptKw('function')){const nm=ident();const f=funcBody(nm,ln,false);return {t:'lfn',name:nm,f,line:ln}}
     const names=[];do{names.push(ident());if(isop('<')&&nx().t==='name'){p++;p++;expectOp('>')}if(acceptOp(':'))skipType()}while(acceptOp(','));
     let es=[];if(acceptOp('='))es=exprList();return {t:'local',names,es,line:ln}}
    case 'return':{p++;let es=[];const e=tk();if(!(e.t==='eof'||(e.t==='kw'&&['end','else','elseif','until'].includes(e.v))||isop(';')))es=exprList();acceptOp(';');return {t:'return',es,line:ln}}
    case 'break':p++;return {t:'break',line:ln}}
  }
  if(t.t==='name'){
   if(t.v==='continue'&&!(nx().t==='op'&&['=','.',':','(','[',',','+=','-=','*=','/=','%=','^=','..=','//=','{'].includes(nx().v))&&nx().t!=='str'){p++;return {t:'continue',line:ln}}
   if(t.v==='type'&&nx().t==='name'&&K[p+2]&&(K[p+2].v==='='||K[p+2].v==='<')){p++;ident();if(isop('<'))skipAngle();expectOp('=');skipType();return null}
   if(t.v==='export'&&nx().v==='type'){p+=2;ident();if(isop('<'))skipAngle();expectOp('=');skipType();return null}}
  const e=suffixed();
  if(isop('=')||isop(',')){const ts=[target(e)];while(acceptOp(','))ts.push(target(suffixed()));expectOp('=');return {t:'assign',targets:ts,es:exprList(),line:ln}}
  if(tk().t==='op'&&CA[tk().v]){const op=CA[tk().v];p++;return {t:'cassign',target:target(e),op,e:expr(0),line:ln}}
  if(e.t!=='call'&&e.t!=='mcall')throw err('Expected identifier when parsing expression, got '+(tk().t==='eof'?'<eof>':"'"+show(tk())+"'"),t);
  return {t:'callst',e,line:ln}}
 const b=block();
 if(tk().t!=='eof')throw err("Expected '<eof>', got '"+show(tk())+"'");
 return {t:'fn',params:[],vararg:true,body:b,name:'main',chunk,line:1,pure:true}}

/* ---------- evaluator ---------- */
const BRK={b:1},CNT={c:1};
function lookup(env,name){for(let s=env;s;s=s.p){const x=s.v.get(name);if(x!==undefined)return x===NILV?undefined:x}return index(G,name)}
function assignVar(env,name,v){for(let s=env;s;s=s.p){if(s.v.has(name)){s.v.set(name,v===undefined?NILV:v);return}}G.set(name,v)}
function declare(env,name,v){env.v.set(name,v===undefined?NILV:v)}
function varargs(env){for(let s=env;s;s=s.p)if(s.va)return s.va;return []}
function evs(n,env){
 switch(n.t){
  case 'nil':return undefined;case 'true':return true;case 'false':return false;
  case 'num':case 'str':return n.v;
  case 'name':return lookup(env,n.v);
  case 'va':return varargs(env)[0];
  case 'paren':return evs(n.e,env);
  case 'idx':return index(evs(n.o,env),evs(n.k,env));
  case 'bin':{const a=evs(n.a,env),b=evs(n.b,env);
   if(typeof a==='number'&&typeof b==='number'){switch(n.op){case '+':return a+b;case '-':return a-b;case '*':return a*b;case '/':return a/b;case '<':return a<b;case '>':return a>b;case '<=':return a<=b;case '>=':return a>=b;case '==':return a===b;case '~=':return a!==b}}
   return bin(n.op,a,b)}
  case 'and':{const a=evs(n.a,env);return a===undefined||a===false?a:evs(n.b,env)}
  case 'or':{const a=evs(n.a,env);return a===undefined||a===false?evs(n.b,env):a}
  case 'not':return !truthy(evs(n.e,env));
  case 'neg':return unm(evs(n.e,env));
  case 'len':return len(evs(n.e,env));
  case 'if':return truthy(evs(n.c,env))?evs(n.a,env):evs(n.b,env);
  case 'fn':return new LuaFunction(n,env);
  case 'istr':{let s='';for(const x of n.parts)s+=typeof x==='string'?x:tostr(evs(x,env));return s}
  case 'tbl':{const t=new LuaTable();let pos=1;const last=n.items.length-1;
   n.items.forEach((it,i)=>{if(it.k){const k=evs(it.k,env);if(k===undefined)throw rt('table index is nil');t.set(k,evs(it.v,env))}else if(i===last&&it.v.t==='va'){for(const x of varargs(env))t.set(pos++,x)}else t.set(pos++,evs(it.v,env))});return t}}
 throw rt('internal: nodo '+n.t)}
function* evList(es,env){
 const out=[],n=es.length;
 for(let i=0;i<n;i++){const e=es[i];
  if(i===n-1&&(e.t==='call'||e.t==='mcall')){const r=yield* evMulti(e,env);for(let j=0;j<r.length;j++)out.push(r[j])}
  else if(i===n-1&&e.t==='va'){const r=varargs(env);for(let j=0;j<r.length;j++)out.push(r[j])}
  else out.push(yield* ev(e,env))}
 return out}
function* evMulti(e,env){
 if(e.t==='call'){cur.line=e.line;const f=yield* ev(e.f,env);const a=yield* evList(e.args,env);cur.line=e.line;
  if(!(f instanceof LuaFunction||f instanceof Native)&&!(getmt(f)&&getmt(f).get('__call'))){throw rt('attempt to call a '+typeName(f)+' value'+(e.f.t==='name'?" (global '"+e.f.v+"')":e.f.t==='idx'&&e.f.k.t==='str'?" (field '"+e.f.k.v+"')":''))}
  return yield* call(f,a)}
 if(e.t==='mcall'){cur.line=e.line;const o=yield* ev(e.o,env);const f=index(o,e.name);const a=yield* evList(e.args,env);cur.line=e.line;
  if(!(f instanceof LuaFunction||f instanceof Native)&&!(getmt(f)&&getmt(f).get('__call')))throw rt("attempt to call missing method '"+e.name+"' of "+typeName(o));
  a.unshift(o);return yield* call(f,a)}
 if(e.t==='va')return varargs(env);
 return [yield* ev(e,env)]}
function* ev(n,env){
 if(n.pure)return evs(n,env);
 switch(n.t){
  case 'call':case 'mcall':{const r=yield* evMulti(n,env);return r[0]}
  case 'paren':return yield* ev(n.e,env);
  case 'idx':{const o=yield* ev(n.o,env);const k=yield* ev(n.k,env);cur.line=n.line;return index(o,k)}
  case 'bin':{const a=yield* ev(n.a,env);const b=yield* ev(n.b,env);cur.line=n.line;return bin(n.op,a,b)}
  case 'and':{const a=yield* ev(n.a,env);return a===undefined||a===false?a:yield* ev(n.b,env)}
  case 'or':{const a=yield* ev(n.a,env);return a===undefined||a===false?yield* ev(n.b,env):a}
  case 'not':return !truthy(yield* ev(n.e,env));
  case 'neg':{const v=yield* ev(n.e,env);cur.line=n.line;return unm(v)}
  case 'len':{const v=yield* ev(n.e,env);cur.line=n.line;return len(v)}
  case 'if':return truthy(yield* ev(n.c,env))?yield* ev(n.a,env):yield* ev(n.b,env);
  case 'istr':{let s='';for(const x of n.parts)s+=typeof x==='string'?x:tostr(yield* ev(x,env));return s}
  case 'tbl':{const t=new LuaTable();let pos=1;const last=n.items.length-1;
   for(let i=0;i<=last;i++){const it=n.items[i];
    if(it.k){const k=yield* ev(it.k,env);if(k===undefined)throw rt('table index is nil');t.set(k,yield* ev(it.v,env))}
    else if(i===last&&(it.v.t==='call'||it.v.t==='mcall')){const r=yield* evMulti(it.v,env);for(const x of r)t.set(pos++,x)}
    else if(i===last&&it.v.t==='va'){for(const x of varargs(env))t.set(pos++,x)}
    else t.set(pos++,yield* ev(it.v,env))}
   return t}}
 throw rt('internal: nodo '+n.t)}
function* call(f,args){
 if(f instanceof LuaFunction)return yield* callLua(f,args);
 if(f instanceof Native){const r=f.gen?yield* f.fn(...args):f.fn(...args);return r instanceof Multi?r.v:[r]}
 const m=getmt(f),h=m&&m.get('__call');if(h!==undefined)return yield* call(h,[f,...args]);
 throw rt('attempt to call a '+typeName(f)+' value')}
function* callLua(f,args){
 const T=cur;if(++T.depth>MAX_DEPTH){T.depth--;throw rt('stack overflow')}
 const n=f.n,sc=new Scope(f.env),ps=n.params;
 for(let i=0;i<ps.length;i++)sc.v.set(ps[i],args[i]===undefined?NILV:args[i]);
 if(n.vararg)sc.va=args.slice(ps.length);
 const c0=T.chunk,l0=T.line;T.chunk=n.chunk;
 try{const r=yield* execBlock(n.body,sc);return r&&r.ret?r.ret:[]}
 finally{T.depth--;T.chunk=c0;T.line=l0}}
function* execBlock(b,env){
 const sc=b.hasLocal?new Scope(env):env,body=b.body;
 for(let i=0;i<body.length;i++){const r=yield* exec(body[i],sc);if(r!==undefined)return r}}
function* exec(s,env){
 const T=cur;T.line=s.line;if(++T.steps>STEP_LIMIT)throw rt('Script timeout: exhausted allowed execution time');
 switch(s.t){
  case 'callst':yield* evMulti(s.e,env);return;
  case 'local':{const vs=s.es.length===0?[]:s.es.length===1&&s.es[0].pure&&s.es[0].t!=='va'?[evs(s.es[0],env)]:yield* evList(s.es,env);
   for(let i=0;i<s.names.length;i++)declare(env,s.names[i],vs[i]);return}
  case 'assign':{
   const ts=s.targets;
   if(ts.length===1){const t=ts[0];
    if(t.t==='name'){const v=s.es.length===1?yield* ev(s.es[0],env):(yield* evList(s.es,env))[0];T.line=s.line;assignVar(env,t.v,v);return}
    const o=yield* ev(t.o,env),k=yield* ev(t.k,env);const v=s.es.length===1?yield* ev(s.es[0],env):(yield* evList(s.es,env))[0];T.line=s.line;setindex(o,k,v);return}
   const refs=[];for(const t of ts){if(t.t==='name')refs.push(null);else refs.push([yield* ev(t.o,env),yield* ev(t.k,env)])}
   const vs=yield* evList(s.es,env);T.line=s.line;
   for(let i=0;i<ts.length;i++){if(ts[i].t==='name')assignVar(env,ts[i].v,vs[i]);else setindex(refs[i][0],refs[i][1],vs[i])}return}
  case 'cassign':{const t=s.target;
   if(t.t==='name'){const a=lookup(env,t.v),b=yield* ev(s.e,env);T.line=s.line;assignVar(env,t.v,bin(s.op,a,b));return}
   const o=yield* ev(t.o,env),k=yield* ev(t.k,env);const a=index(o,k),b=yield* ev(s.e,env);T.line=s.line;setindex(o,k,bin(s.op,a,b));return}
  case 'lfn':{declare(env,s.name,undefined);const f=new LuaFunction(s.f,env);env.v.set(s.name,f);return}
  case 'return':{
   if(s.es.length===1&&(s.es[0].t==='call'||s.es[0].t==='mcall'))return {ret:yield* evMulti(s.es[0],env)};
   return {ret:yield* evList(s.es,env)}}
  case 'break':return BRK;case 'continue':return CNT;
  case 'do':return yield* execBlock(s.b,env);
  case 'if':{for(const c of s.conds){if(truthy(yield* ev(c.c,env)))return yield* execBlock(c.b,env)}if(s.els)return yield* execBlock(s.els,env);return}
  case 'while':{while(truthy(yield* ev(s.c,env))){if(++T.steps>STEP_LIMIT)throw rt('Script timeout: exhausted allowed execution time');const r=yield* execBlock(s.b,env);if(r===BRK)break;if(r!==undefined&&r!==CNT)return r}return}
  case 'repeat':{for(;;){if(++T.steps>STEP_LIMIT)throw rt('Script timeout: exhausted allowed execution time');const sc=new Scope(env);const r=yield* execBlock({body:s.b.body,hasLocal:false},sc);if(r===BRK)break;if(r!==undefined&&r!==CNT)return r;if(truthy(yield* ev(s.c,sc)))break}return}
  case 'nfor':{
   const a=tonum(yield* ev(s.a,env)),b=tonum(yield* ev(s.b,env)),st=s.c?tonum(yield* ev(s.c,env)):1;
   if(a===undefined)throw rt("'for' initial value must be a number");if(b===undefined)throw rt("'for' limit must be a number");if(st===undefined)throw rt("'for' step must be a number");
   if(st===0)throw rt("'for' step is zero");
   for(let i=a;st>0?i<=b:i>=b;i+=st){if(++T.steps>STEP_LIMIT)throw rt('Script timeout: exhausted allowed execution time');
    const sc=new Scope(env);sc.v.set(s.v,i);const r=yield* execBlock(s.body,sc);if(r===BRK)break;if(r!==undefined&&r!==CNT)return r}
   return}
  case 'gfor':{
   const vs=yield* evList(s.es,env);let f=vs[0],st=vs[1],c=vs[2];const names=s.names;
   if(f instanceof LuaTable&&!(f.meta&&f.meta.get('__call'))){st=f;f=NEXT;c=undefined}
   const body=(k,v,rest)=>{const sc=new Scope(env);sc.v.set(names[0],k);if(names.length>1)sc.v.set(names[1],v===undefined?NILV:v);for(let i=2;i<names.length;i++)sc.v.set(names[i],rest[i-2]===undefined?NILV:rest[i-2]);return sc};
   if(f===NEXT&&st instanceof LuaTable){
    const ks=st.keys();
    for(let i=0;i<ks.length;i++){const k=ks[i],v=st.get(k);if(v===undefined)continue;
     if(++T.steps>STEP_LIMIT)throw rt('Script timeout: exhausted allowed execution time');
     const r=yield* execBlock(s.body,body(k,v,[]));if(r===BRK)break;if(r!==undefined&&r!==CNT)return r}
    return}
   if(f===IPAIRS_ITER&&st instanceof LuaTable){
    for(let i=1;;i++){const v=index(st,i);if(v===undefined)break;
     if(++T.steps>STEP_LIMIT)throw rt('Script timeout: exhausted allowed execution time');
     const r=yield* execBlock(s.body,body(i,v,[]));if(r===BRK)break;if(r!==undefined&&r!==CNT)return r}
    return}
   if(!(f instanceof LuaFunction||f instanceof Native)&&!(getmt(f)&&getmt(f).get('__call')))throw rt('attempt to iterate over a '+typeName(f)+' value');
   for(;;){const rs=yield* call(f,[st,c]);const k=rs[0];if(k===undefined)break;c=k;
    if(++T.steps>STEP_LIMIT)throw rt('Script timeout: exhausted allowed execution time');
    const r=yield* execBlock(s.body,body(k,rs[1],rs.slice(2)));if(r===BRK)break;if(r!==undefined&&r!==CNT)return r}
   return}}
 throw rt('internal: stmt '+s.t)}

/* ---------- pustaka dasar ---------- */
let NEXT,IPAIRS_ITER;
const argErr=(i,fn,m)=>rt('invalid argument #'+i+" to '"+fn+"' ("+m+')');
const chkNum=(v,i,fn)=>{if(typeof v==='number')return v;const x=typeof v==='string'?tonum(v):undefined;if(x===undefined)throw argErr(i,fn,'number expected, got '+(v===undefined?'no value':typeName(v)));return x};
const chkInt=(v,i,fn)=>Math.trunc(chkNum(v,i,fn));
const chkStr=(v,i,fn)=>{if(typeof v==='string')return v;if(typeof v==='number')return numStr(v);throw argErr(i,fn,'string expected, got '+(v===undefined?'no value':typeName(v)))};
const chkTbl=(v,i,fn)=>{if(v instanceof LuaTable)return v;throw argErr(i,fn,'table expected, got '+(v===undefined?'no value':typeName(v)))};
function makeRng(seed){let a=(seed>>>0)||0x9e3779b9;return ()=>{a|=0;a=a+0x6D2B79F5|0;let t=Math.imul(a^a>>>15,1|a);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296}}

/* pola Lua */
const CAP_UNF=-1,CAP_POS=-2;
const isAl=c=>(c>=65&&c<=90)||(c>=97&&c<=122),isDg=c=>c>=48&&c<=57,isSp=c=>c===32||(c>=9&&c<=13),isPu=c=>(c>=33&&c<=47)||(c>=58&&c<=64)||(c>=91&&c<=96)||(c>=123&&c<=126);
function clsMatch(c,cl){let r;switch(cl|32){case 97:r=isAl(c);break;case 99:r=c<32||c===127;break;case 100:r=isDg(c);break;case 103:r=c>32&&c<127;break;case 108:r=c>=97&&c<=122;break;case 112:r=isPu(c);break;case 115:r=isSp(c);break;case 117:r=c>=65&&c<=90;break;case 119:r=isAl(c)||isDg(c);break;case 120:r=isDg(c)||(c>=65&&c<=70)||(c>=97&&c<=102);break;default:return cl===c}
 return (cl>=65&&cl<=90)?!r:r}
function pm(src,pat){return {src,pat,level:0,cap:[],depth:0}}
function clsEnd(ms,p){const pat=ms.pat;if(p>=pat.length)throw rt('malformed pattern');const c=pat.charCodeAt(p++);
 if(c===37){if(p>=pat.length)throw rt("malformed pattern (ends with '%')");return p+1}
 if(c===91){if(pat.charCodeAt(p)===94)p++;do{if(p>=pat.length)throw rt("malformed pattern (missing ']')");if(pat.charCodeAt(p++)===37&&p<pat.length)p++}while(pat.charCodeAt(p)!==93);return p+1}
 return p}
function brClass(ms,c,p,ec){const pat=ms.pat;let sig=true;if(pat.charCodeAt(p+1)===94){sig=false;p++}
 while(++p<ec){const pc=pat.charCodeAt(p);if(pc===37){p++;if(clsMatch(c,pat.charCodeAt(p)))return sig}else if(pat.charCodeAt(p+1)===45&&p+2<ec){p+=2;if(pc<=c&&c<=pat.charCodeAt(p))return sig}else if(pc===c)return sig}
 return !sig}
function one(ms,s,p,ep){if(s>=ms.src.length)return false;const c=ms.src.charCodeAt(s),pc=ms.pat.charCodeAt(p);
 switch(pc){case 46:return true;case 37:return clsMatch(c,ms.pat.charCodeAt(p+1));case 91:return brClass(ms,c,p,ep-1);default:return pc===c}}
function doMatch(ms,s,p){
 if(++ms.depth>200)throw rt('pattern too complex');
 try{const pat=ms.pat,src=ms.src;
 for(;;){
  if(p>=pat.length)return s;
  const pc=pat.charCodeAt(p);
  if(pc===40){if(pat.charCodeAt(p+1)===41)return startCap(ms,s,p+2,CAP_POS);return startCap(ms,s,p+1,CAP_UNF)}
  if(pc===41)return endCap(ms,s,p+1);
  if(pc===36&&p+1===pat.length)return s===src.length?s:-1;
  if(pc===37){const nc=pat.charCodeAt(p+1);
   if(nc===98){if(p+3>=pat.length)throw rt('missing arguments to %b');if(s>=src.length||src.charCodeAt(s)!==pat.charCodeAt(p+2))return -1;const b=pat.charCodeAt(p+2),e=pat.charCodeAt(p+3);let cont=1,i=s;while(++i<src.length){const ch=src.charCodeAt(i);if(ch===e){if(--cont===0){s=i+1;break}}else if(ch===b)cont++;if(i+1>=src.length)return -1}if(cont!==0&&s!==i+1)return -1;p+=4;continue}
   if(nc===102){p+=2;if(pat.charCodeAt(p)!==91)throw rt("missing '[' after '%f' in pattern");const ep=clsEnd(ms,p);const prev=s===0?0:src.charCodeAt(s-1),cu=s<src.length?src.charCodeAt(s):0;if(!brClass(ms,prev,p,ep-1)&&brClass(ms,cu,p,ep-1)){p=ep;continue}return -1}
   if(nc>=48&&nc<=57){const l=nc-49;if(l<0||l>=ms.level||ms.cap[l].len===CAP_UNF)throw rt('invalid capture index %'+(l+1));const cp=ms.cap[l];const sub=src.substr(cp.init,cp.len);if(src.substr(s,sub.length)===sub){s+=sub.length;p+=2;continue}return -1}}
  const ep=clsEnd(ms,p),epc=pat.charCodeAt(ep);
  if(!one(ms,s,p,ep)){if(epc===42||epc===63||epc===45){p=ep+1;continue}return -1}
  switch(epc){
   case 63:{const r=doMatch(ms,s+1,ep+1);if(r!==-1)return r;p=ep+1;continue}
   case 43:return maxExp(ms,s+1,p,ep);
   case 42:return maxExp(ms,s,p,ep);
   case 45:for(;;){const r=doMatch(ms,s,ep+1);if(r!==-1)return r;if(one(ms,s,p,ep))s++;else return -1}
   default:s++;p=ep;continue}
 }}finally{ms.depth--}}
function maxExp(ms,s,p,ep){let i=0;while(one(ms,s+i,p,ep))i++;while(i>=0){const r=doMatch(ms,s+i,ep+1);if(r!==-1)return r;i--}return -1}
function startCap(ms,s,p,what){ms.cap[ms.level]={init:s,len:what};ms.level++;const r=doMatch(ms,s,p);if(r===-1)ms.level--;return r}
function endCap(ms,s,p){let l=-1;for(let i=ms.level-1;i>=0;i--)if(ms.cap[i].len===CAP_UNF){l=i;break}if(l<0)throw rt('invalid pattern capture');ms.cap[l].len=s-ms.cap[l].init;const r=doMatch(ms,s,p);if(r===-1)ms.cap[l].len=CAP_UNF;return r}
function getCap(ms,i,s,e){if(i>=ms.level){if(i===0)return ms.src.slice(s,e);throw rt('invalid capture index %'+(i+1))}const c=ms.cap[i];if(c.len===CAP_UNF)throw rt('unfinished capture');if(c.len===CAP_POS)return c.init+1;return ms.src.substr(c.init,c.len)}
function caps(ms,s,e,whole){const n=(ms.level===0&&whole)?1:ms.level,o=[];for(let i=0;i<n;i++)o.push(getCap(ms,i,s,e));return o}
const SPECIALS=/[\^$*+?.()[\]%-]/;
function strFind(s,pat,init,plain,isFind){
 s=chkStr(s,1,isFind?'find':'match');pat=chkStr(pat,2,isFind?'find':'match');
 let i=init===undefined?1:chkInt(init,3,'find');if(i<0){i=s.length+i+1;if(i<1)i=1}else if(i===0)i=1;
 if(i>s.length+1)return undefined;
 if(isFind&&(truthy(plain)||!SPECIALS.test(pat))){const k=s.indexOf(pat,i-1);return k<0?undefined:M(k+1,k+pat.length)}
 const anchor=pat[0]==='^';let p0=anchor?1:0,si=i-1;
 do{const ms=pm(s,pat);const e=doMatch(ms,si,p0);if(e!==-1){return isFind?M(si+1,e,...caps(ms,si,e,false)):M(...caps(ms,si,e,true))}si++}while(si<=s.length&&!anchor);
 return undefined}
function gsub(s,pat,repl,maxn){
 s=chkStr(s,1,'gsub');pat=chkStr(pat,2,'gsub');const anchor=pat[0]==='^',p0=anchor?1:0;const max=maxn===undefined?Infinity:chkInt(maxn,4,'gsub');
 const tr=typeName(repl);if(!(tr==='string'||tr==='number'||tr==='table'||tr==='function'))throw argErr(3,'gsub','string/function/table expected, got '+typeName(repl));
 let out='',si=0,n=0;
 while(n<max){const ms=pm(s,pat);const e=doMatch(ms,si,p0);
  if(e!==-1){n++;const whole=s.slice(si,e);let v;
   if(tr==='string'||tr==='number'){const r=chkStr(repl,3,'gsub');v='';for(let k=0;k<r.length;k++){const c=r[k];if(c==='%'){k++;const d=r[k];if(d==='%')v+='%';else if(d>='0'&&d<='9'){v+=d==='0'?whole:tostr(getCap(ms,d.charCodeAt(0)-49,si,e))}else throw rt("invalid use of '%' in replacement string")}else v+=c}}
   else{const cp=caps(ms,si,e,true);let r;if(tr==='table')r=index(repl,cp[0]);else r=callSync(repl,cp)[0];
    if(r===undefined||r===false)v=whole;else if(typeof r==='string'||typeof r==='number')v=tostr(r);else throw rt('invalid replacement value (a '+typeName(r)+')')}
   out+=v}
  if(e!==-1&&e>si)si=e;else{if(si<s.length)out+=s[si];si++}
  if(si>s.length||anchor)break}
 if(si<s.length)out+=s.slice(si);
 return M(out,n)}
function fmt(f,args){
 f=chkStr(f,1,'format');let ai=0;
 return f.replace(/%([-+ #0]*)(\d+)?(?:\.(\d+))?([a-zA-Z%])/g,(m,fl,w,pr,cv)=>{
  if(cv==='%')return '%';
  const arg=args[ai++];let s;const prec=pr===undefined?undefined:parseInt(pr,10);
  switch(cv){
   case 'd':case 'i':case 'u':{const n=chkNum(arg,ai+1,'format');s=String(Math.trunc(n));if(fl.includes('+')&&n>=0)s='+'+s;else if(fl.includes(' ')&&n>=0)s=' '+s;break}
   case 'c':s=String.fromCharCode(chkInt(arg,ai+1,'format'));break;
   case 'x':s=Math.trunc(chkNum(arg,ai+1,'format')>>>0).toString(16);if(fl.includes('#'))s='0x'+s;break;
   case 'X':s=Math.trunc(chkNum(arg,ai+1,'format')>>>0).toString(16).toUpperCase();break;
   case 'o':s=Math.trunc(chkNum(arg,ai+1,'format')>>>0).toString(8);break;
   case 'e':case 'E':{const n=chkNum(arg,ai+1,'format');s=n.toExponential(prec===undefined?6:prec).replace(/e([+-])(\d)$/,'e$10$2');if(cv==='E')s=s.toUpperCase();break}
   case 'f':case 'F':{const n=chkNum(arg,ai+1,'format');s=n===Infinity?'inf':n===-Infinity?'-inf':n!==n?'nan':n.toFixed(prec===undefined?6:prec);if(fl.includes('+')&&n>=0)s='+'+s;else if(fl.includes(' ')&&n>=0)s=' '+s;break}
   case 'g':case 'G':{const n=chkNum(arg,ai+1,'format');s=fmtG(n,prec===undefined?6:(prec||1));if(cv==='G')s=s.toUpperCase();break}
   case 's':{s=tostr(arg);if(prec!==undefined)s=s.slice(0,prec);break}
   case 'q':{s='"'+tostr(arg).replace(/[\\"]/g,'\\$&').replace(/\n/g,'\\n').replace(/\r/g,'\\r').replace(/\0/g,'\\0')+'"';break}
   default:throw rt("invalid option '%"+cv+"' to 'format'")}
  if(w){const W=parseInt(w,10);if(s.length<W){if(fl.includes('-'))s=s.padEnd(W);else if(fl.includes('0')&&/[dfiuxXeEgG]/.test(cv)){const sg=/^[+-]/.test(s)?s[0]:'';s=sg+s.slice(sg.length).padStart(W-sg.length,'0')}else s=s.padStart(W)}}
  return s})}
function sortTable(t,cmp){
 const a=t.arr.slice();let err=null;
 const c=cmp===undefined?(x,y)=>lt(x,y,false)?-1:lt(y,x,false)?1:0:(x,y)=>{const r=callSync(cmp,[x,y])[0];if(truthy(r))return -1;return truthy(callSync(cmp,[y,x])[0])?1:0};
 a.sort(c);t.arr=a}

function makeLib(host){
 const S=new LuaTable();G=new LuaTable();
 const def=(t,name,fn)=>t.set(name,nat(name,fn)),gdef=(t,name,fn)=>t.set(name,gnat(name,fn));
 const lib=(name,o)=>{const t=new LuaTable();for(const k in o){t.set(k,o[k] instanceof Native?o[k]:typeof o[k]==='function'?nat(k,o[k]):o[k])}G.set(name,t);return t};
 G.set('_G',G);G.set('_VERSION','Luau');
 def(G,'print',(...a)=>{host.print(a.map(tostr).join('\t'),'info',cur);return NONE});
 def(G,'warn',(...a)=>{host.print(a.map(tostr).join(' '),'warn',cur);return NONE});
 def(G,'type',(...a)=>{if(!a.length)throw argErr(1,'type','value expected');return typeName(a[0])});
 def(G,'typeof',(...a)=>typeofName(a[0]));
 def(G,'tostring',v=>tostr(v));
 def(G,'tonumber',(v,b)=>{if(b!==undefined){const base=chkInt(b,2,'tonumber');const s=String(v).trim().toLowerCase();const d='0123456789abcdefghijklmnopqrstuvwxyz'.slice(0,base);const neg=s[0]==='-';const t=neg?s.slice(1):s;if(!t||[...t].some(c=>!d.includes(c)))return undefined;return (neg?-1:1)*parseInt(t,base)}if(typeof v==='number')return v;if(typeof v==='string')return tonum(v);return undefined});
 def(G,'rawget',(t,k)=>chkTbl(t,1,'rawget').get(k));
 def(G,'rawset',(t,k,v)=>{chkTbl(t,1,'rawset').set(k,v);return t});
 def(G,'rawequal',(a,b)=>a===b);
 def(G,'rawlen',t=>t instanceof LuaTable?t.length():String(t).length);
 def(G,'setmetatable',(t,m)=>{chkTbl(t,1,'setmetatable');if(t.meta&&t.meta.get('__metatable')!==undefined)throw rt('cannot change a protected metatable');if(m!==undefined&&!(m instanceof LuaTable))throw argErr(2,'setmetatable','nil or table expected');t.meta=m;return t});
 def(G,'getmetatable',v=>{const m=getmt(v);if(m===undefined)return undefined;const p=m.get('__metatable');return p!==undefined?p:m});
 NEXT=nat('next',(t,k)=>{chkTbl(t,1,'next');const ks=t.keys();let i=0;if(k!==undefined){i=ks.indexOf(k);if(i<0)throw rt('invalid key to \'next\'');i++}
  for(;i<ks.length;i++){const v=t.get(ks[i]);if(v!==undefined)return M(ks[i],v)}return undefined});
 G.set('next',NEXT);
 IPAIRS_ITER=nat('ipairs_iter',(t,i)=>{i++;const v=index(t,i);return v===undefined?undefined:M(i,v)});
 def(G,'pairs',t=>{if(!(t instanceof LuaTable))throw argErr(1,'pairs','table expected, got '+(t===undefined?'no value':typeName(t)));return M(NEXT,t,undefined)});
 def(G,'ipairs',t=>{if(!(t instanceof LuaTable))throw argErr(1,'ipairs','table expected, got '+(t===undefined?'no value':typeName(t)));return M(IPAIRS_ITER,t,0)});
 def(G,'select',(n,...a)=>{if(n==='#')return a.length;let i=chkInt(n,1,'select');if(i<0)i=a.length+i;else i--;if(i<0)throw argErr(1,'select','index out of range');return new Multi(a.slice(i))});
 const unpack=(t,i,j)=>{chkTbl(t,1,'unpack');i=i===undefined?1:i;j=j===undefined?t.length():j;const o=[];for(let k=i;k<=j;k++)o.push(index(t,k));return new Multi(o)};
 def(G,'unpack',unpack);
 def(G,'error',(m,l)=>{if(typeof m==='string'&&l!==0)m=cur.chunk+':'+cur.line+': '+m;throw new LuaError(m)});
 def(G,'assert',(v,m,...r)=>{if(!truthy(v))throw new LuaError(m===undefined?'assertion failed!':m);return new Multi([v,m,...r].filter((x,i)=>i===0||x!==undefined||i<1))});
 gdef(G,'pcall',function*(f,...a){const T=cur,d=T.depth,ch=T.chunk,ln=T.line;try{const r=yield* call(f,a);return new Multi([true,...r])}catch(e){T.depth=d;T.chunk=ch;T.line=ln;if(e instanceof LuaError)return M(false,e.value);if(e instanceof RangeError)return M(false,'stack overflow');throw e}});
 gdef(G,'xpcall',function*(f,h,...a){const T=cur,d=T.depth,ch=T.chunk,ln=T.line;try{const r=yield* call(f,a);return new Multi([true,...r])}catch(e){T.depth=d;T.chunk=ch;T.line=ln;let v;if(e instanceof LuaError)v=e.value;else if(e instanceof RangeError)v='stack overflow';else throw e;const r=yield* call(h,[v]);return new Multi([false,...r])}});
 def(G,'collectgarbage',(o)=>o==='count'?256:0);
 /* string */
 const sb=(n,f)=>def(S,n,f);
 sb('len',s=>chkStr(s,1,'len').length);
 sb('sub',(s,i,j)=>{s=chkStr(s,1,'sub');const n=s.length;i=i===undefined?1:chkInt(i,2,'sub');j=j===undefined?-1:chkInt(j,3,'sub');if(i<0)i=Math.max(n+i+1,1);else if(i===0)i=1;if(j<0)j=n+j+1;else if(j>n)j=n;return i>j?'':s.slice(i-1,j)});
 sb('upper',s=>chkStr(s,1,'upper').toUpperCase());sb('lower',s=>chkStr(s,1,'lower').toLowerCase());
 sb('rep',(s,n,sep)=>{s=chkStr(s,1,'rep');n=chkInt(n,2,'rep');if(n<=0)return '';if(s.length*n>1e7)throw rt('resulting string too large');return sep===undefined?s.repeat(n):Array(n).fill(s).join(sep)});
 sb('reverse',s=>[...chkStr(s,1,'reverse')].reverse().join(''));
 sb('byte',(s,i,j)=>{s=chkStr(s,1,'byte');i=i===undefined?1:chkInt(i,2,'byte');j=j===undefined?i:chkInt(j,3,'byte');if(i<0)i=s.length+i+1;if(j<0)j=s.length+j+1;const o=[];for(let k=Math.max(i,1);k<=Math.min(j,s.length);k++)o.push(s.charCodeAt(k-1));return new Multi(o)});
 sb('char',(...a)=>a.map((c,i)=>String.fromCharCode(chkInt(c,i+1,'char'))).join(''));
 sb('format',(f,...a)=>fmt(f,a));
 sb('find',(s,p,i,pl)=>strFind(s,p,i,pl,true));sb('match',(s,p,i)=>strFind(s,p,i,false,false));
 sb('gsub',gsub);
 sb('gmatch',(s,pat)=>{s=chkStr(s,1,'gmatch');pat=chkStr(pat,2,'gmatch');let si=0,last=-1;return nat('gmatch_iter',()=>{for(;si<=s.length;si++){const ms=pm(s,pat);const e=doMatch(ms,si,0);if(e!==-1&&e!==last){const c=caps(ms,si,e,true);si=last=e;if(e===si&&false)si++;return new Multi(c)}}return undefined})});
 sb('split',(s,sep)=>{s=chkStr(s,1,'split');sep=sep===undefined?',':chkStr(sep,2,'split');return LuaTable.from(sep===''?[...s]:s.split(sep))});
 G.set('string',S);strlib=S;strMeta=new LuaTable();strMeta.set('__index',S);
 /* table */
 const T_=lib('table',{});
 T_.set('insert',nat('insert',function(t,a,b){chkTbl(t,1,'insert');if(t.frozen)throw rt('Attempt to modify a readonly table');const n=t.length();if(arguments.length<=2){t.set(n+1,a);return NONE}const pos=chkInt(a,2,'insert');if(pos<1||pos>n+1)throw argErr(2,'insert','position out of bounds');for(let i=n;i>=pos;i--)t.set(i+1,t.get(i));t.set(pos,b);return NONE}));
 def(T_,'remove',(t,pos)=>{chkTbl(t,1,'remove');if(t.frozen)throw rt('Attempt to modify a readonly table');const n=t.length();if(pos===undefined){if(n===0)return undefined;const v=t.get(n);t.set(n,undefined);return v}pos=chkInt(pos,2,'remove');if(n===0&&(pos===0||pos===n))return t.get(pos);if(n+1===pos){const v=t.get(pos);t.set(pos,undefined);return v}if(pos<1||pos>n)throw argErr(2,'remove','position out of bounds');const v=t.get(pos);for(let i=pos;i<n;i++)t.set(i,t.get(i+1));t.set(n,undefined);return v});
 def(T_,'concat',(t,sep,i,j)=>{chkTbl(t,1,'concat');sep=sep===undefined?'':chkStr(sep,2,'concat');i=i===undefined?1:i;j=j===undefined?t.length():j;const o=[];for(let k=i;k<=j;k++){const v=t.get(k);if(typeof v!=='string'&&typeof v!=='number')throw rt("invalid value (at index "+k+") in table for 'concat'");o.push(tostr(v))}return o.join(sep)});
 def(T_,'unpack',unpack);
 def(T_,'pack',(...a)=>{const t=LuaTable.from(a);t.set('n',a.length);return t});
 def(T_,'sort',(t,c)=>{chkTbl(t,1,'sort');if(t.frozen)throw rt('Attempt to modify a readonly table');sortTable(t,c);return NONE});
 def(T_,'find',(t,v,init)=>{chkTbl(t,1,'find');for(let i=init===undefined?1:init;i<=t.length();i++)if(eq(t.get(i),v))return i;return undefined});
 def(T_,'clear',t=>{chkTbl(t,1,'clear');t.arr=[];t.hash.clear();return NONE});
 def(T_,'clone',t=>{chkTbl(t,1,'clone');const c=new LuaTable();c.arr=t.arr.slice();t.hash.forEach((v,k)=>c.hash.set(k,v));c.meta=t.meta;return c});
 def(T_,'create',(n,v)=>{const t=new LuaTable();for(let i=1;i<=chkInt(n,1,'create');i++)t.set(i,v);return t});
 def(T_,'freeze',t=>{chkTbl(t,1,'freeze').frozen=true;return t});def(T_,'isfrozen',t=>!!chkTbl(t,1,'isfrozen').frozen);
 def(T_,'move',(a,f,e,t,b)=>{b=b===undefined?a:b;if(e>=f){if(t>f||t>e||b!==a){for(let i=0;i<=e-f;i++)b.set(t+i,a.get(f+i))}else for(let i=e-f;i>=0;i--)b.set(t+i,a.get(f+i))}return b});
 /* math */
 const rnd=makeRng(Date.now());let rng=rnd;
 lib('math',{pi:Math.PI,huge:Infinity,floor:x=>Math.floor(chkNum(x,1,'floor')),ceil:x=>Math.ceil(chkNum(x,1,'ceil')),sqrt:x=>Math.sqrt(chkNum(x,1,'sqrt')),abs:x=>Math.abs(chkNum(x,1,'abs')),
  sin:x=>Math.sin(chkNum(x,1,'sin')),cos:x=>Math.cos(chkNum(x,1,'cos')),tan:x=>Math.tan(chkNum(x,1,'tan')),asin:x=>Math.asin(chkNum(x,1,'asin')),acos:x=>Math.acos(chkNum(x,1,'acos')),atan:x=>Math.atan(chkNum(x,1,'atan')),atan2:(y,x)=>Math.atan2(chkNum(y,1,'atan2'),chkNum(x,2,'atan2')),
  sinh:x=>Math.sinh(x),cosh:x=>Math.cosh(x),tanh:x=>Math.tanh(x),exp:x=>Math.exp(chkNum(x,1,'exp')),log:(x,b)=>b===undefined?Math.log(chkNum(x,1,'log')):b===10?Math.log10(x):Math.log(x)/Math.log(b),log10:x=>Math.log10(chkNum(x,1,'log10')),
  deg:x=>chkNum(x,1,'deg')*180/Math.PI,rad:x=>chkNum(x,1,'rad')*Math.PI/180,pow:(a,b)=>Math.pow(a,b),
  fmod:(a,b)=>chkNum(a,1,'fmod')%chkNum(b,2,'fmod'),modf:x=>{x=chkNum(x,1,'modf');const i=Math.trunc(x);return M(i,x-i)},
  max:(...a)=>{if(!a.length)throw argErr(1,'max','number expected, got no value');return Math.max(...a.map((v,i)=>chkNum(v,i+1,'max')))},min:(...a)=>{if(!a.length)throw argErr(1,'min','number expected, got no value');return Math.min(...a.map((v,i)=>chkNum(v,i+1,'min')))},
  sign:x=>Math.sign(chkNum(x,1,'sign')),round:x=>{x=chkNum(x,1,'round');return x<0?-Math.round(-x):Math.round(x)},clamp:(x,a,b)=>{x=chkNum(x,1,'clamp');a=chkNum(a,2,'clamp');b=chkNum(b,3,'clamp');if(a>b)throw rt('max must be greater than min');return Math.min(Math.max(x,a),b)},
  lerp:(a,b,t)=>a+(b-a)*t,noise:(x,y,z)=>Math.sin((x||0)*12.9898+(y||0)*78.233+(z||0)*37.719)*0.5,
  randomseed:s=>{rng=makeRng(chkNum(s,1,'randomseed'));return NONE},
  random:(a,b)=>{const r=rng();if(a===undefined)return r;if(b===undefined){b=a;a=1}a=Math.floor(chkNum(a,1,'random'));b=Math.floor(chkNum(b,2,'random'));if(a>b)throw argErr(2,'random','interval is empty');return a+Math.floor(r*(b-a+1))}});
 lib('bit32',{band:(...a)=>a.reduce((x,y)=>(x&y)>>>0,0xFFFFFFFF),bor:(...a)=>a.reduce((x,y)=>(x|y)>>>0,0),bxor:(...a)=>a.reduce((x,y)=>(x^y)>>>0,0),bnot:x=>(~x)>>>0,lshift:(x,n)=>n>=32?0:(x<<n)>>>0,rshift:(x,n)=>n>=32?0:x>>>n,arshift:(x,n)=>(x>>n)>>>0,btest:(...a)=>(a.reduce((x,y)=>x&y,0xFFFFFFFF)>>>0)!==0,extract:(n,f,w)=>(n>>>f)&((1<<(w||1))-1)});
 lib('utf8',{char:(...a)=>String.fromCodePoint(...a),len:s=>[...chkStr(s,1,'len')].length,codepoint:(s,i,j)=>{const a=[...s];i=i||1;j=j||i;const o=[];for(let k=i;k<=j;k++)o.push(a[k-1].codePointAt(0));return new Multi(o)},charpattern:'[\0-\x7F\xC2-\xFD][\x80-\xBF]*'});
 lib('os',{time:t=>{if(t instanceof LuaTable){return Math.floor(new Date(t.get('year'),(t.get('month')||1)-1,t.get('day')||1,t.get('hour')===undefined?12:t.get('hour'),t.get('min')||0,t.get('sec')||0).getTime()/1000)}return Math.floor(Date.now()/1000)},clock:()=>performance.now()/1000,
  date:(f,t)=>{const d=t===undefined?new Date():new Date(t*1000);f=f===undefined?'%c':f;const utc=f[0]==='!';if(utc)f=f.slice(1);const g=(a,b)=>utc?d['getUTC'+a]():d['get'+b||a]();
   const Y=utc?d.getUTCFullYear():d.getFullYear(),Mo=utc?d.getUTCMonth():d.getMonth(),D=utc?d.getUTCDate():d.getDate(),H=utc?d.getUTCHours():d.getHours(),Mi=utc?d.getUTCMinutes():d.getMinutes(),Se=utc?d.getUTCSeconds():d.getSeconds(),Wd=utc?d.getUTCDay():d.getDay();
   if(f.startsWith('*t')){return LuaTable.obj({year:Y,month:Mo+1,day:D,hour:H,min:Mi,sec:Se,wday:Wd+1,yday:1,isdst:false})}
   const p2=n=>String(n).padStart(2,'0'),DN=['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'],MN=['January','February','March','April','May','June','July','August','September','October','November','December'];
   return f.replace(/%(.)/g,(m,c)=>({Y:Y,y:p2(Y%100),m:p2(Mo+1),d:p2(D),H:p2(H),M:p2(Mi),S:p2(Se),p:H<12?'AM':'PM',I:p2(H%12||12),A:DN[Wd],a:DN[Wd].slice(0,3),B:MN[Mo],b:MN[Mo].slice(0,3),c:DN[Wd].slice(0,3)+' '+MN[Mo].slice(0,3)+' '+p2(D)+' '+p2(H)+':'+p2(Mi)+':'+p2(Se)+' '+Y,x:p2(Mo+1)+'/'+p2(D)+'/'+p2(Y%100),X:p2(H)+':'+p2(Mi)+':'+p2(Se),'%':'%'})[c]??m)},
  getenv:()=>undefined,difftime:(a,b)=>a-(b||0)});
 /* coroutine */
 const resume=function*(co,...args){
  if(!(co instanceof Coroutine))throw argErr(1,'resume','thread expected');
  if(co.status==='dead')return M(false,'cannot resume dead coroutine');
  if(co.status!=='suspended')return M(false,'cannot resume non-suspended coroutine');
  const outer=curCo;if(outer)outer.status='normal';co.status='running';curCo=co;const T=cur,d=T.depth;
  try{
   let step;if(!co.started){co.started=true;co.gen=call(co.fn,args);step=co.gen.next()}else step=co.gen.next(args);
   for(;;){
    if(step.done){co.status='dead';return new Multi([true,...step.value])}
    const y=step.value;
    if(y&&y.co){co.status='suspended';return new Multi([true,...y.vals])}
    const back=yield y;step=co.gen.next(back)}
  }catch(e){co.status='dead';T.depth=d;if(e instanceof LuaError)return M(false,e.value);if(e instanceof RangeError)return M(false,'stack overflow');throw e}
  finally{curCo=outer;if(outer)outer.status='running'}};
 lib('coroutine',{create:f=>{if(!(f instanceof LuaFunction||f instanceof Native))throw argErr(1,'create','function expected');return new Coroutine(f)},
  resume:gnat('resume',resume),
  yield:gnat('yield',function*(...vals){const r=yield {co:1,vals};return new Multi(r)}),
  status:co=>co.status,isyieldable:()=>!!curCo,running:()=>M(curCo||undefined,!curCo),
  close:co=>{if(co.status==='suspended'||co.status==='dead'){try{co.gen&&co.gen.return()}catch(e){}co.status='dead';return true}return M(false,'cannot close a '+co.status+' coroutine')},
  wrap:f=>{const co=new Coroutine(f);return gnat('wrap',function*(...a){const r=yield* resume(co,...a);if(r.v[0]===true)return new Multi(r.v.slice(1));const e=r.v[1];throw new LuaError(e)})}});
 /* task & scheduler */
 return {S};}

/* ---------- scheduler ---------- */
function create(host){
 host=Object.assign({print(){},error(){},now:()=>performance.now()/1000},host||{});
 const lib=makeLib(host);
 const threads=new Set(),timers=[];let t0=host.now();
 const now=()=>host.now()-t0;
 function newT(ctx,script,chunk){return {depth:0,chunk:chunk||'?',line:0,steps:0,ctx:ctx||'server',script}}
 function report(e,th){
  if(e instanceof LuaError)host.error(e.value,th);
  else if(e instanceof RangeError)host.error('stack overflow',th);
  else{host.error('Error interno: '+(e&&e.message||e),th);if(host.debug)console.error(e)}}
 function step(th,val){
  if(th.dead)return;const prev=cur,prevCo=curCo;cur=th.T;curCo=null;cur.steps=0;
  try{
   const r=th.gen.next(val);
   if(r.done){th.dead=true;threads.delete(th);th.onDone&&th.onDone(r.value);return}
   const y=r.value;
   if(y&&y.k==='wait'){th.wake=now()+Math.max(y.t||0,0);th.waitStart=now();timers.push(th)}
   else if(y&&y.k==='sig'){y.sig.waiters.push(th)}
   else if(y&&y.k==='defer'){th.wake=0;timers.push(th)}
   else if(y&&y.co){th.dead=true;threads.delete(th);host.error('attempt to yield from outside a coroutine',th)}
   else{th.dead=true;threads.delete(th)}
  }catch(e){th.dead=true;threads.delete(th);report(e,th)}
  finally{cur=prev;curCo=prevCo}}
 function spawn(fn,args,ctx,script,chunk,defer){
  const th={T:newT(ctx,script,chunk),dead:false,wake:0};th.gen=call(fn,args||[]);threads.add(th);
  if(defer){th.wake=0;timers.push(th)}else step(th);return th}
 function tick(){ // jalankan semua timer jatuh tempo
  const n=now();let guard=0;
  for(;;){
   const due=timers.filter(t=>!t.dead&&t.wake<=n);if(!due.length||++guard>50)break;
   due.sort((a,b)=>a.wake-b.wake);
   for(const t of due){const i=timers.indexOf(t);if(i>=0)timers.splice(i,1);step(t,t.waitStart!==undefined?[now()-t.waitStart]:undefined)}}
  for(let i=timers.length-1;i>=0;i--)if(timers[i].dead)timers.splice(i,1)}
 function wakeSig(sig,args){const w=sig.waiters.splice(0);for(const th of w)step(th,args)}
 function stop(){for(const t of threads){t.dead=true;try{t.gen.return()}catch(e){}}threads.clear();timers.length=0}
 const hasWork=()=>timers.length>0;
 const nextDelay=()=>timers.reduce((m,t)=>Math.min(m,t.wake),Infinity)-now();
 /* task.* */
 const G_=G;
 const waitN=gnat('wait',function*(t){const r=yield {k:'wait',t:t===undefined?0.03:chkNum(t,1,'wait')};return r[0]});
 const task=new LuaTable();
 task.set('wait',waitN);
 task.set('spawn',nat('spawn',(f,...a)=>{const T=cur;if(f instanceof Coroutine){const rs=G_.get('coroutine').get('resume');return new ThreadRef(spawn(gnat('co',function*(...x){yield* call(rs,[f,...x]);return NONE}),a,T.ctx,T.script,T.chunk))}return new ThreadRef(spawn(f,a,T.ctx,T.script,T.chunk))}));
 task.set('defer',nat('defer',(f,...a)=>{const T=cur;return new ThreadRef(spawn(f,a,T.ctx,T.script,T.chunk,true))}));
 task.set('delay',nat('delay',(t,f,...a)=>{const T=cur;const fn=gnat('delay_fn',function*(){yield {k:'wait',t:chkNum(t,1,'delay')};return new Multi(yield* call(f,a))});return new ThreadRef(spawn(fn,[],T.ctx,T.script,T.chunk))}));
 task.set('cancel',nat('cancel',r=>{if(r instanceof ThreadRef){r.th.dead=true;threads.delete(r.th)}return NONE}));
 task.set('synchronize',nat('synchronize',()=>NONE));task.set('desynchronize',nat('desynchronize',()=>NONE));
 G_.set('task',task);G_.set('wait',waitN);
 G_.set('spawn',nat('spawn',(f,...a)=>{const T=cur;return new ThreadRef(spawn(f,a,T.ctx,T.script,T.chunk,true))}));
 G_.set('delay',nat('delay',(t,f,...a)=>task.get('delay').fn(t,f,...a)));
 G_.set('tick',nat('tick',()=>Date.now()/1000));G_.set('time',nat('time',()=>now()));
 class ThreadRef extends LuaUD{constructor(th){super();this.th=th}typeof(){return 'thread'}tostring(){return 'thread: '+addr(this)}}
 G_.set('elapsedTime',nat('elapsedTime',()=>now()));
 function compile(src,chunk){const ast=parse(src,chunk);const sc=new Scope(null);return new LuaFunction(ast,sc)}
 return {G:G_,compile,spawn,tick,stop,hasWork,nextDelay,now,wakeSig,step,defNative:(t,n,f)=>t.set(n,nat(n,f)),host,get cur(){return cur},threads,
  call:(f,args)=>callSync(f,args)};
}

const API={create,parse,LuaError,LuaTable,LuaUD,Native,LuaFunction,Multi,NONE,M,nat,gnat,tostr,tonum,typeName,typeofName,truthy,index,setindex,eq,call,callSync,fmtG,numStr,makeRng,chkNum,chkInt,chkStr,chkTbl,argErr,rt,addr,
 getCur:()=>cur,setCur:c=>{cur=c},get G(){return G}};
if(typeof module!=='undefined'&&module.exports)module.exports=API;else root.HkaLuau=API;
})(typeof window!=='undefined'?window:globalThis);

/* HkaRbx: emulasi API Roblox di atas HkaLuau. Tanpa fisika, tanpa karakter. Hanya untuk menguji logika script. */
(function(root){'use strict';
const L=root.HkaLuau||require('./hka-luau.js');
const {LuaTable,LuaUD,Multi,NONE,M,nat,gnat,tostr,typeName,chkNum,chkStr,call,callSync,truthy}=L;
const rt_=L.rt,g6=n=>L.fmtG(n,6);
let E=null,RT=null; // interpreter & runtime aktif
const ctx=()=>L.getCur().ctx;
const NOP={};
const bad=(k,t)=>rt_(k+' is not a valid member of '+t);

/* ===== Signal ===== */
class Signal extends LuaUD{
 constructor(name,inst){super();this.name=name;this.conns=[];this.waiters=[];this.inst=inst}
 typeof(){return 'RBXScriptSignal'}
 tostring(){return 'Signal '+this.name}
 index(k){if(k==='Connect'||k==='ConnectParallel')return SM.Connect;if(k==='Once')return SM.Once;if(k==='Wait')return SM.Wait;throw bad(k,'RBXScriptSignal')}
 fire(...args){
  if(!this.conns.length&&!this.waiters.length)return;
  for(const c of this.conns.slice()){if(!c.on)continue;if(c.once)c.on=false;E.spawn(c.fn,args,c.ctx,c.script,c.chunk)}
  this.conns=this.conns.filter(c=>c.on);
  if(this.waiters.length)E.wakeSig(this,args)}}
class Conn extends LuaUD{
 constructor(sig,fn,once){super();const T=L.getCur();this.sig=sig;this.fn=fn;this.on=true;this.once=once;this.ctx=T.ctx;this.script=T.script;this.chunk=T.chunk}
 typeof(){return 'RBXScriptConnection'}
 index(k){if(k==='Connected')return this.on;if(k==='Disconnect'||k==='disconnect')return SM.Disconnect;throw bad(k,'RBXScriptConnection')}}
const SM={
 Connect:null,
 Once:nat('Once',(s,fn)=>{const c=new Conn(s,fn,true);s.conns.push(c);return c}),
 Wait:gnat('Wait',function*(s){const r=yield {k:'sig',sig:s};return new Multi(r)}),
 Disconnect:nat('Disconnect',c=>{c.on=false;return NONE})};
SM.Connect=nat('Connect',(s,fn)=>{if(!(fn instanceof L.LuaFunction||fn instanceof L.Native))throw rt_('Argument 1 missing or nil');const c=new Conn(s,fn,false);s.conns.push(c);return c});

/* ===== tipe data ===== */
class V3 extends LuaUD{
 constructor(x,y,z){super();this.x=x;this.y=y;this.z=z}
 typeof(){return 'Vector3'}tostring(){return g6(this.x)+', '+g6(this.y)+', '+g6(this.z)}
 eq(o){return o instanceof V3&&o.x===this.x&&o.y===this.y&&o.z===this.z}
 index(k){switch(k){case 'X':return this.x;case 'Y':return this.y;case 'Z':return this.z;
  case 'Magnitude':return Math.hypot(this.x,this.y,this.z);
  case 'Unit':{const m=Math.hypot(this.x,this.y,this.z);return new V3(this.x/m,this.y/m,this.z/m)}}
  const f=V3M[k];if(f)return f;throw bad(k,'Vector3')}
 setindex(k){throw rt_('Attempt to modify a readonly property')}
 arith(op,o,rev){
  if(op==='unm')return new V3(-this.x,-this.y,-this.z);
  const a=rev?o:this,b=rev?this:o;
  const ca=a instanceof V3,cb=b instanceof V3;
  const f=(x,y)=>op==='+'?x+y:op==='-'?x-y:op==='*'?x*y:op==='/'?x/y:op==='//'?Math.floor(x/y):NaN;
  if(!['+','-','*','/','//'].includes(op))return undefined;
  if(ca&&cb)return new V3(f(a.x,b.x),f(a.y,b.y),f(a.z,b.z));
  if(ca&&typeof b==='number'&&op!=='+'&&op!=='-')return new V3(f(a.x,b),f(a.y,b),f(a.z,b));
  if(cb&&typeof a==='number'&&op!=='+'&&op!=='-')return new V3(f(a,b.x),f(a,b.y),f(a,b.z));
  return undefined}}
const v3=(a)=>{if(!(a instanceof V3))throw rt_('invalid argument #1 (Vector3 expected, got '+typeName(a)+')');return a};
const V3M={
 Dot:nat('Dot',(a,b)=>a.x*b.x+a.y*b.y+a.z*b.z),
 Cross:nat('Cross',(a,b)=>new V3(a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x)),
 Lerp:nat('Lerp',(a,b,t)=>new V3(a.x+(b.x-a.x)*t,a.y+(b.y-a.y)*t,a.z+(b.z-a.z)*t)),
 Abs:nat('Abs',a=>new V3(Math.abs(a.x),Math.abs(a.y),Math.abs(a.z))),
 Floor:nat('Floor',a=>new V3(Math.floor(a.x),Math.floor(a.y),Math.floor(a.z))),
 Ceil:nat('Ceil',a=>new V3(Math.ceil(a.x),Math.ceil(a.y),Math.ceil(a.z))),
 Max:nat('Max',(a,b)=>new V3(Math.max(a.x,b.x),Math.max(a.y,b.y),Math.max(a.z,b.z))),
 Min:nat('Min',(a,b)=>new V3(Math.min(a.x,b.x),Math.min(a.y,b.y),Math.min(a.z,b.z))),
 Angle:nat('Angle',(a,b)=>Math.acos(Math.max(-1,Math.min(1,(a.x*b.x+a.y*b.y+a.z*b.z)/(Math.hypot(a.x,a.y,a.z)*Math.hypot(b.x,b.y,b.z)))))),
 FuzzyEq:nat('FuzzyEq',(a,b,e)=>Math.hypot(a.x-b.x,a.y-b.y,a.z-b.z)<=(e===undefined?1e-5:e))};
class V2 extends LuaUD{
 constructor(x,y){super();this.x=x;this.y=y}
 typeof(){return 'Vector2'}tostring(){return g6(this.x)+', '+g6(this.y)}
 eq(o){return o instanceof V2&&o.x===this.x&&o.y===this.y}
 index(k){switch(k){case 'X':return this.x;case 'Y':return this.y;case 'Magnitude':return Math.hypot(this.x,this.y);case 'Unit':{const m=Math.hypot(this.x,this.y);return new V2(this.x/m,this.y/m)}}
  if(k==='Dot')return nat('Dot',(a,b)=>a.x*b.x+a.y*b.y);if(k==='Lerp')return nat('Lerp',(a,b,t)=>new V2(a.x+(b.x-a.x)*t,a.y+(b.y-a.y)*t));throw bad(k,'Vector2')}
 arith(op,o,rev){if(op==='unm')return new V2(-this.x,-this.y);const a=rev?o:this,b=rev?this:o;const f=(x,y)=>op==='+'?x+y:op==='-'?x-y:op==='*'?x*y:op==='/'?x/y:NaN;if(!['+','-','*','/'].includes(op))return undefined;
  if(a instanceof V2&&b instanceof V2)return new V2(f(a.x,b.x),f(a.y,b.y));if(a instanceof V2&&typeof b==='number')return new V2(f(a.x,b),f(a.y,b));if(b instanceof V2&&typeof a==='number')return new V2(f(a,b.x),f(a,b.y));return undefined}}
class UDim extends LuaUD{constructor(s,o){super();this.s=s;this.o=o}typeof(){return 'UDim'}tostring(){return '{'+g6(this.s)+', '+g6(this.o)+'}'}index(k){if(k==='Scale')return this.s;if(k==='Offset')return this.o;throw bad(k,'UDim')}}
class UDim2 extends LuaUD{constructor(xs,xo,ys,yo){super();this.x=new UDim(xs,xo);this.y=new UDim(ys,yo)}typeof(){return 'UDim2'}tostring(){return this.x.tostring()+', '+this.y.tostring()}
 index(k){if(k==='X')return this.x;if(k==='Y')return this.y;if(k==='Width')return this.x;if(k==='Height')return this.y;throw bad(k,'UDim2')}
 eq(o){return o instanceof UDim2&&o.x.s===this.x.s&&o.x.o===this.x.o&&o.y.s===this.y.s&&o.y.o===this.y.o}}

/* CFrame: p=[x,y,z], r=[r00,r01,r02,r10,r11,r12,r20,r21,r22] (baris, vektor kolom) */
const ID3=[1,0,0,0,1,0,0,0,1];
const mmul=(a,b)=>{const o=new Array(9);for(let i=0;i<3;i++)for(let j=0;j<3;j++)o[i*3+j]=a[i*3]*b[j]+a[i*3+1]*b[3+j]+a[i*3+2]*b[6+j];return o};
const Rx=a=>{const c=Math.cos(a),s=Math.sin(a);return [1,0,0,0,c,-s,0,s,c]},Ry=a=>{const c=Math.cos(a),s=Math.sin(a);return [c,0,s,0,1,0,-s,0,c]},Rz=a=>{const c=Math.cos(a),s=Math.sin(a);return [c,-s,0,s,c,0,0,0,1]};
const rotv=(r,v)=>[r[0]*v[0]+r[1]*v[1]+r[2]*v[2],r[3]*v[0]+r[4]*v[1]+r[5]*v[2],r[6]*v[0]+r[7]*v[1]+r[8]*v[2]];
const rotT=(r,v)=>[r[0]*v[0]+r[3]*v[1]+r[6]*v[2],r[1]*v[0]+r[4]*v[1]+r[7]*v[2],r[2]*v[0]+r[5]*v[1]+r[8]*v[2]];
const toV=a=>new V3(a[0],a[1],a[2]);
function r2q(r){const t=r[0]+r[4]+r[8];let w,x,y,z;
 if(t>0){const s=Math.sqrt(t+1)*2;w=s/4;x=(r[7]-r[5])/s;y=(r[2]-r[6])/s;z=(r[3]-r[1])/s}
 else if(r[0]>r[4]&&r[0]>r[8]){const s=Math.sqrt(1+r[0]-r[4]-r[8])*2;w=(r[7]-r[5])/s;x=s/4;y=(r[1]+r[3])/s;z=(r[2]+r[6])/s}
 else if(r[4]>r[8]){const s=Math.sqrt(1+r[4]-r[0]-r[8])*2;w=(r[2]-r[6])/s;x=(r[1]+r[3])/s;y=s/4;z=(r[5]+r[7])/s}
 else{const s=Math.sqrt(1+r[8]-r[0]-r[4])*2;w=(r[3]-r[1])/s;x=(r[2]+r[6])/s;y=(r[5]+r[7])/s;z=s/4}
 return [w,x,y,z]}
function q2r(q){const [w,x,y,z]=q;return [1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w),2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w),2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]}
class CF extends LuaUD{
 constructor(p,r){super();this.p=p;this.r=r||ID3}
 typeof(){return 'CFrame'}
 tostring(){return this.p.concat(this.r).map(g6).join(', ')}
 eq(o){return o instanceof CF&&this.p.every((v,i)=>v===o.p[i])&&this.r.every((v,i)=>v===o.r[i])}
 index(k){switch(k){
  case 'Position':return toV(this.p);case 'X':return this.p[0];case 'Y':return this.p[1];case 'Z':return this.p[2];
  case 'LookVector':return new V3(-this.r[2],-this.r[5],-this.r[8]);case 'RightVector':return new V3(this.r[0],this.r[3],this.r[6]);case 'UpVector':return new V3(this.r[1],this.r[4],this.r[7]);
  case 'Rotation':return new CF([0,0,0],this.r)}
  const f=CFM[k];if(f)return f;throw bad(k,'CFrame')}
 arith(op,o,rev){
  if(op==='*'&&!rev){if(o instanceof CF)return new CF(add3(rotv(this.r,o.p),this.p),mmul(this.r,o.r));if(o instanceof V3)return toV(add3(rotv(this.r,[o.x,o.y,o.z]),this.p))}
  if(op==='+'&&!rev&&o instanceof V3)return new CF([this.p[0]+o.x,this.p[1]+o.y,this.p[2]+o.z],this.r);
  if(op==='-'&&!rev&&o instanceof V3)return new CF([this.p[0]-o.x,this.p[1]-o.y,this.p[2]-o.z],this.r);
  return undefined}}
const add3=(a,b)=>[a[0]+b[0],a[1]+b[1],a[2]+b[2]];
const cfInv=c=>{const rt=[c.r[0],c.r[3],c.r[6],c.r[1],c.r[4],c.r[7],c.r[2],c.r[5],c.r[8]];const p=rotv(rt,c.p);return new CF([-p[0],-p[1],-p[2]],rt)};
const cfMul=(a,b)=>new CF(add3(rotv(a.r,b.p),a.p),mmul(a.r,b.r));
const eXYZ=r=>{const sy=Math.max(-1,Math.min(1,r[2]));return [Math.atan2(-r[5],r[8]),Math.asin(sy),Math.atan2(-r[1],r[0])]};
const eYXZ=r=>{const sx=Math.max(-1,Math.min(1,-r[5]));return [Math.asin(sx),Math.atan2(r[2],r[8]),Math.atan2(r[3],r[4])]};
const cfFromOri=(x,y,z)=>mmul(mmul(Ry(y),Rx(x)),Rz(z));
const CFM={
 Inverse:nat('Inverse',c=>cfInv(c)),
 ToWorldSpace:nat('ToWorldSpace',(a,b)=>cfMul(a,b)),ToObjectSpace:nat('ToObjectSpace',(a,b)=>cfMul(cfInv(a),b)),
 PointToWorldSpace:nat('PointToWorldSpace',(a,v)=>toV(add3(rotv(a.r,[v.x,v.y,v.z]),a.p))),
 PointToObjectSpace:nat('PointToObjectSpace',(a,v)=>toV(rotT(a.r,[v.x-a.p[0],v.y-a.p[1],v.z-a.p[2]]))),
 VectorToWorldSpace:nat('VectorToWorldSpace',(a,v)=>toV(rotv(a.r,[v.x,v.y,v.z]))),VectorToObjectSpace:nat('VectorToObjectSpace',(a,v)=>toV(rotT(a.r,[v.x,v.y,v.z]))),
 GetComponents:nat('GetComponents',c=>new Multi(c.p.concat(c.r))),
 ToEulerAnglesXYZ:nat('ToEulerAnglesXYZ',c=>new Multi(eXYZ(c.r))),ToOrientation:nat('ToOrientation',c=>new Multi(eYXZ(c.r))),ToEulerAnglesYXZ:nat('ToEulerAnglesYXZ',c=>new Multi(eYXZ(c.r))),
 Lerp:nat('Lerp',(a,b,t)=>{const qa=r2q(a.r);let qb=r2q(b.r);let d=qa[0]*qb[0]+qa[1]*qb[1]+qa[2]*qb[2]+qa[3]*qb[3];if(d<0){qb=qb.map(x=>-x);d=-d}
  let q;if(d>0.9995)q=qa.map((x,i)=>x+(qb[i]-x)*t);else{const th=Math.acos(d),s=Math.sin(th),wa=Math.sin((1-t)*th)/s,wb=Math.sin(t*th)/s;q=qa.map((x,i)=>x*wa+qb[i]*wb)}
  const n=Math.hypot(...q);q=q.map(x=>x/n);return new CF(a.p.map((x,i)=>x+(b.p[i]-x)*t),q2r(q))}),
 FuzzyEq:nat('FuzzyEq',(a,b,e)=>{e=e===undefined?1e-5:e;return a.p.every((v,i)=>Math.abs(v-b.p[i])<=e)&&a.r.every((v,i)=>Math.abs(v-b.r[i])<=e)})};
function lookAt(pos,tgt,up){let z=[pos[0]-tgt[0],pos[1]-tgt[1],pos[2]-tgt[2]];const n=Math.hypot(...z);if(n===0)return new CF(pos,ID3);z=z.map(v=>v/n);
 let u=up||[0,1,0];let x=[u[1]*z[2]-u[2]*z[1],u[2]*z[0]-u[0]*z[2],u[0]*z[1]-u[1]*z[0]];let xn=Math.hypot(...x);
 if(xn<1e-6){x=[1,0,0];xn=1}x=x.map(v=>v/xn);const y=[z[1]*x[2]-z[2]*x[1],z[2]*x[0]-z[0]*x[2],z[0]*x[1]-z[1]*x[0]];
 return new CF(pos,[x[0],y[0],z[0],x[1],y[1],z[1],x[2],y[2],z[2]])}
const arr3=v=>[v.x,v.y,v.z];

class C3 extends LuaUD{
 constructor(r,g,b){super();this.r=r;this.g=g;this.b=b}
 typeof(){return 'Color3'}tostring(){return g6(this.r)+', '+g6(this.g)+', '+g6(this.b)}
 eq(o){return o instanceof C3&&o.r===this.r&&o.g===this.g&&o.b===this.b}
 index(k){switch(k){case 'R':return this.r;case 'G':return this.g;case 'B':return this.b;
  case 'Lerp':return nat('Lerp',(a,b,t)=>new C3(a.r+(b.r-a.r)*t,a.g+(b.g-a.g)*t,a.b+(b.b-a.b)*t));
  case 'ToHex':return nat('ToHex',c=>[c.r,c.g,c.b].map(v=>Math.round(v*255).toString(16).padStart(2,'0')).join(''));
  case 'ToHSV':return nat('ToHSV',c=>{const mx=Math.max(c.r,c.g,c.b),mn=Math.min(c.r,c.g,c.b),d=mx-mn;let h=0;if(d){h=mx===c.r?((c.g-c.b)/d)%6:mx===c.g?(c.b-c.r)/d+2:(c.r-c.g)/d+4;h/=6;if(h<0)h+=1}return new Multi([h,mx?d/mx:0,mx])})}
  throw bad(k,'Color3')}}
const hsv=(h,s,v)=>{h=((h%1)+1)%1*6;const i=Math.floor(h),f=h-i,p=v*(1-s),q=v*(1-f*s),t=v*(1-(1-f)*s);const [r,g,b]=[[v,t,p],[q,v,p],[p,v,t],[p,q,v],[t,p,v],[v,p,q]][i%6];return new C3(r,g,b)};
const BC={'White':[242,243,243],'Institutional white':[248,248,248],'Light stone grey':[229,228,223],'Medium stone grey':[163,162,165],'Dark stone grey':[99,95,98],'Black':[27,42,53],'Really black':[17,17,17],'Bright red':[196,40,28],'Really red':[255,0,0],'Bright blue':[13,105,172],'Really blue':[0,0,255],'Bright green':[75,151,75],'Lime green':[0,255,0],'Bright yellow':[245,205,48],'New Yeller':[255,255,0],'Bright orange':[218,133,65],'Neon orange':[255,89,89],'Bright violet':[107,50,124],'Hot pink':[255,102,204],'Pink':[255,152,220],'Cyan':[0,255,255],'Toothpaste':[0,255,255],'Brown':[124,92,70],'Reddish brown':[105,64,40],'Sand blue':[116,134,157],'Sand green':[120,144,130],'Dark green':[40,127,71],'Earth green':[39,70,45],'Deep orange':[255,128,0],'Magenta':[170,0,170],'Teal':[18,238,212],'Navy blue':[0,32,96],'Gold':[239,184,56],'Silver':[196,196,196],'Mid gray':[205,205,205],'Dark grey':[99,95,98],'Medium blue':[110,153,202],'Pastel blue':[128,187,219],'Olive':[193,190,66]};
class BCol extends LuaUD{constructor(n){super();this.n=n;const c=BC[n];this.c=new C3(c[0]/255,c[1]/255,c[2]/255)}typeof(){return 'BrickColor'}tostring(){return this.n}eq(o){return o instanceof BCol&&o.n===this.n}
 index(k){if(k==='Name')return this.n;if(k==='Color')return this.c;if(k==='r')return this.c.r;if(k==='g')return this.c.g;if(k==='b')return this.c.b;throw bad(k,'BrickColor')}}
const nearBC=c=>{let best='Medium stone grey',bd=1e9;for(const n in BC){const v=BC[n],d=(v[0]/255-c.r)**2+(v[1]/255-c.g)**2+(v[2]/255-c.b)**2;if(d<bd){bd=d;best=n}}return new BCol(best)};

/* ===== Enum ===== */
const KEYS=(()=>{const o={};for(let i=0;i<26;i++)o[String.fromCharCode(65+i)]=97+i;['Zero','One','Two','Three','Four','Five','Six','Seven','Eight','Nine'].forEach((n,i)=>o[n]=48+i);Object.assign(o,{Space:32,Return:13,Backspace:8,Tab:9,Escape:27,Left:276,Right:275,Up:273,Down:274,LeftShift:304,RightShift:303,LeftControl:306,RightControl:305,LeftAlt:308,RightAlt:307,Unknown:0});return o})();
const ENUMS={Material:['Plastic','Wood','Slate','Concrete','CorrodedMetal','DiamondPlate','Foil','Grass','Ice','Marble','Granite','Brick','Pebble','Sand','Fabric','SmoothPlastic','Metal','WoodPlanks','Cobblestone','Air','Water','Rock','Glacier','Snow','Sandstone','Mud','Basalt','Ground','CrackedLava','Asphalt','LeafyGrass','Salt','Limestone','Pavement','Neon','Glass','ForceField'],
 PartType:['Ball','Block','Cylinder','Wedge','CornerWedge'],EasingStyle:['Linear','Sine','Back','Quad','Quart','Quint','Bounce','Elastic','Exponential','Circular','Cubic'],EasingDirection:['In','Out','InOut'],
 UserInputType:['MouseButton1','MouseButton2','MouseButton3','MouseWheel','MouseMovement','Touch','Keyboard','Focus','Gamepad1'],CameraType:['Fixed','Watch','Attach','Track','Follow','Custom','Scriptable','Orbital'],
 RunContext:['Legacy','Server','Client'],NormalId:['Right','Top','Back','Left','Bottom','Front'],PlaybackState:['Begin','Delayed','Playing','Paused','Completed','Cancelled'],RaycastFilterType:['Exclude','Include'],SurfaceType:['Smooth','Glue','Weld','Studs','Inlet','Universal'],Axis:['X','Y','Z'],KeyCode:KEYS,
 HumanoidStateType:['Running','Jumping','Freefall'],MouseBehavior:['Default','LockCenter','LockCurrentPosition'],Font:['Legacy','Arial','SourceSans','SourceSansBold','Gotham','GothamBold']};
class EItem extends LuaUD{constructor(t,n,v){super();this.t=t;this.n=n;this.v=v}typeof(){return 'EnumItem'}tostring(){return 'Enum.'+this.t.name+'.'+this.n}
 index(k){if(k==='Name')return this.n;if(k==='Value')return this.v;if(k==='EnumType')return this.t;throw bad(k,'EnumItem')}}
class ETypeU extends LuaUD{constructor(name,def){super();this.name=name;this.items=new Map();(Array.isArray(def)?def.map((n,i)=>[n,i]):Object.entries(def)).forEach(([n,v])=>this.items.set(n,new EItem(this,n,v)))}
 typeof(){return 'Enum'}tostring(){return 'Enum.'+this.name}
 index(k){if(k==='GetEnumItems')return nat('GetEnumItems',t=>LuaTable.from([...t.items.values()]));const i=this.items.get(k);if(i)return i;throw bad(k,'Enum.'+this.name)}}
const ETYPES={};for(const k in ENUMS)ETYPES[k]=new ETypeU(k,ENUMS[k]);
class EnumRoot extends LuaUD{typeof(){return 'Enums'}tostring(){return 'Enum'}index(k){if(ETYPES[k])return ETYPES[k];throw bad(k,'Enums')}}
const en=(t,n)=>ETYPES[t].items.get(n);

/* ===== Instance ===== */
const BASEPARTS=new Set(['Part','SpawnLocation','WedgePart','CornerWedgePart']);
const CREATABLE=new Set(['Part','SpawnLocation','WedgePart','CornerWedgePart','Model','Folder','Script','LocalScript','ModuleScript','Camera','Configuration','StringValue','IntValue','NumberValue','BoolValue','ObjectValue','Color3Value','Vector3Value','CFrameValue','BindableEvent','BindableFunction','RemoteEvent','RemoteFunction','PointLight','SpotLight','SurfaceLight','Sound','Decal','Texture','Attachment','Highlight','BillboardGui','ScreenGui','SurfaceGui','Frame','TextLabel','TextButton','TextBox','ImageLabel','UIListLayout','UICorner','Tool','ParticleEmitter','Fire','Smoke','Sparkles','Beam','Trail','WeldConstraint','ClickDetector','ProximityPrompt','ForceField','Sky','Atmosphere','BloomEffect','ColorCorrectionEffect','Humanoid']);
const SERVICES=['Workspace','Players','Lighting','ReplicatedFirst','ReplicatedStorage','ServerScriptService','ServerStorage','StarterGui','StarterPack','StarterPlayer','RunService','UserInputService','TweenService','Debris','HttpService','CollectionService','DataStoreService','SoundService','MarketplaceService','ContextActionService','Teams'];
const ISA={Part:['BasePart','PVInstance'],SpawnLocation:['Part','BasePart','PVInstance'],WedgePart:['BasePart','PVInstance'],CornerWedgePart:['BasePart','PVInstance'],Model:['PVInstance'],Script:['BaseScript','LuaSourceContainer'],LocalScript:['BaseScript','LuaSourceContainer'],ModuleScript:['LuaSourceContainer'],
 StringValue:['ValueBase'],IntValue:['ValueBase'],NumberValue:['ValueBase'],BoolValue:['ValueBase'],ObjectValue:['ValueBase'],Color3Value:['ValueBase'],Vector3Value:['ValueBase'],CFrameValue:['ValueBase'],PointLight:['Light'],SpotLight:['Light'],SurfaceLight:['Light'],ScreenGui:['LayerCollector','GuiBase2d'],Frame:['GuiObject','GuiBase2d'],TextLabel:['GuiLabel','GuiObject','GuiBase2d'],TextButton:['GuiButton','GuiObject','GuiBase2d'],Tool:['BackpackItem','Model'],RemoteEvent:['BaseRemoteEvent'],Folder:[],Workspace:['WorldRoot','Model']};
const VAL_DEF={StringValue:'',IntValue:0,NumberValue:0,BoolValue:false};
const SIGS={Instance:['Changed','ChildAdded','ChildRemoved','DescendantAdded','DescendantRemoving','AncestryChanged','Destroying','AttributeChanged'],
 BasePart:['Touched','TouchEnded'],RunService:['Heartbeat','RenderStepped','Stepped','PreSimulation','PostSimulation','PreRender','PreAnimation'],UserInputService:['InputBegan','InputEnded','InputChanged'],Players:['PlayerAdded','PlayerRemoving'],Player:['CharacterAdded','CharacterRemoving','Chatted'],BindableEvent:['Event'],RemoteEvent:['OnServerEvent','OnClientEvent'],ProximityPrompt:['Triggered','PromptShown','PromptHidden'],ClickDetector:['MouseClick'],TextButton:['Activated','MouseButton1Click'],Tool:['Activated','Equipped','Unequipped'],Mouse:['Button1Down','Button1Up','Move','Button2Down']};
const PTYPES={Size:'Vector3',Position:'Vector3',Orientation:'Vector3',Rotation:'Vector3',CFrame:'CFrame',Color:'Color3',Transparency:'number',Reflectance:'number',Anchored:'boolean',CanCollide:'boolean',CanTouch:'boolean',CanQuery:'boolean',Massless:'boolean',CastShadow:'boolean',Locked:'boolean',Material:'EnumItem',Shape:'EnumItem',BrickColor:'BrickColor'};
const PART_DEF=()=>({Size:new V3(4,1,2),CFrame:new CF([0,0,0]),Color:new C3(163/255,162/255,165/255),Transparency:0,Reflectance:0,Anchored:false,CanCollide:true,CanTouch:true,CanQuery:true,Massless:false,CastShadow:true,Locked:false,Material:en('Material','Plastic'),Shape:en('PartType','Block')});
const PART_EXTRA=new Set(['TopSurface','BottomSurface','LeftSurface','RightSurface','FrontSurface','BackSurface','Velocity','AssemblyLinearVelocity','AssemblyAngularVelocity','CollisionGroup','CollisionGroupId','CustomPhysicalProperties','RootPriority','Neutral','Duration','Enabled','AllowTeamChangeOnTouch','TeamColor','Archivable','Mass','AssemblyMass','Parent']);
let IID=0;
class Inst extends LuaUD{
 constructor(cls){super();this.cls=cls;this.id=++IID;this.name=cls;this.parent=null;this.kids=[];this.props=new Map();this.attrs=new Map();this.sigs=new Map();this.dead=false;this.src='';this.disabled=false;this.rc='Legacy';this.tags=new Set();
  this.isBP=BASEPARTS.has(cls);
  if(this.isBP){const d=PART_DEF();for(const k in d)this.props.set(k,d[k]);if(cls==='WedgePart')this.props.set('Shape',en('PartType','Wedge'));if(cls==='CornerWedgePart')this.props.set('Shape',en('PartType','CornerWedge'));if(cls==='SpawnLocation'){this.props.set('Size',new V3(6,1,6));this.props.set('Anchored',true)}}
  else if(cls in VAL_DEF)this.props.set('Value',VAL_DEF[cls]);
  else if(cls==='Color3Value')this.props.set('Value',new C3(0,0,0));else if(cls==='Vector3Value')this.props.set('Value',new V3(0,0,0));else if(cls==='CFrameValue')this.props.set('Value',new CF([0,0,0]));
  else if(cls==='Camera'){this.props.set('CFrame',new CF([0,10,20]));this.props.set('FieldOfView',70);this.props.set('CameraType',en('CameraType','Custom'));this.props.set('Focus',new CF([0,0,0]))}
  else if(cls==='Model'||cls==='Tool')this.props.set('WorldPivot',undefined);
  else if(cls==='PointLight'||cls==='SpotLight'||cls==='SurfaceLight'){this.props.set('Brightness',1);this.props.set('Range',8);this.props.set('Color',new C3(1,1,1));this.props.set('Enabled',true)}
  else if(cls==='Humanoid'){this.props.set('Health',100);this.props.set('MaxHealth',100);this.props.set('WalkSpeed',16)}}
 typeof(){return 'Instance'}tostring(){return this.name}
 sig(n){let s=this.sigs.get(n);if(!s){s=new Signal(n,this);this.sigs.set(n,s)}return s}
 fireS(n,...a){const s=this.sigs.get(n);if(s)s.fire(...a)}
 fullName(){const a=[];for(let i=this;i&&i.cls!=='DataModel';i=i.parent)a.unshift(i.name);return a.join('.')}
 isA(c){return this.cls===c||c==='Instance'||(ISA[this.cls]||[]).includes(c)||(c==='Service'&&SERVICES.includes(this.cls))}
 findChild(n,rec){for(const k of this.kids)if(k.name===n)return k;if(rec)for(const k of this.kids){const r=k.findChild(n,true);if(r)return r}return undefined}
 desc(out){for(const k of this.kids){out.push(k);k.desc(out)}return out}
 sigOK(k){return SIGS.Instance.includes(k)||(this.isBP&&SIGS.BasePart.includes(k))||(SIGS[this.cls]||[]).includes(k)||(this.cls==='Tool'&&false)}
 setParent(p){
  if(this.dead&&p)throw rt_('The Parent property of '+this.name+' is locked, current parent: NULL, new parent '+p.name);
  if(p===this.parent||(p===null&&!this.parent))return;
  if(p&&!(p instanceof Inst))throw rt_("Unable to assign property Parent. Object expected, got "+typeName(p));
  for(let a=p;a;a=a.parent)if(a===this)throw rt_('Attempt to set '+this.fullName()+' as its own descendant');
  const old=this.parent;
  if(old){old.kids.splice(old.kids.indexOf(this),1);for(let a=old;a;a=a.parent)a.fireS('DescendantRemoving',this);old.fireS('ChildRemoved',this)}
  this.parent=p||null;
  if(p){p.kids.push(this);p.fireS('ChildAdded',this);for(let a=p;a;a=a.parent)a.fireS('DescendantAdded',this)}
  this.fireS('AncestryChanged',this,p||undefined);this.fireS('Changed','Parent')}
 destroy(){if(this.dead)return;this.dead=true;
  const all=[this,...this.desc([])];
  for(const i of all){i.fireS('Destroying');if(i.cls==='Script'||i.cls==='LocalScript'||i.cls==='ModuleScript')killThreads(i)}
  const old=this.parent;if(old){old.kids.splice(old.kids.indexOf(this),1);old.fireS('ChildRemoved',this)}this.parent=null;
  for(const i of all){i.dead=true;for(const s of i.sigs.values())s.conns.forEach(c=>c.on=false)}}
 clone(){const c=new Inst(this.cls);c.name=this.name;c.src=this.src;c.disabled=this.disabled;c.rc=this.rc;c.node=this.node;
  this.props.forEach((v,k)=>c.props.set(k,v));this.attrs.forEach((v,k)=>c.attrs.set(k,v));this.tags.forEach(t=>c.tags.add(t));
  for(const k of this.kids){const kc=k.clone();kc.parent=c;c.kids.push(kc)}return c}
 getP(k){ // properti nyata kelas ini
  if(this.isBP){
   switch(k){case 'Position':return toV(this.props.get('CFrame').p);case 'Orientation':case 'Rotation':{const e=eYXZ(this.props.get('CFrame').r).map(x=>x*180/Math.PI);return new V3(e[0],e[1],e[2])}
    case 'BrickColor':return nearBC(this.props.get('Color'));case 'Mass':case 'AssemblyMass':{const s=this.props.get('Size');return s.x*s.y*s.z*0.7}}
   if(this.props.has(k)||PART_EXTRA.has(k))return this.props.get(k)===undefined&&PART_EXTRA.has(k)?(k.endsWith('Surface')?en('SurfaceType','Smooth'):k==='Velocity'||k.startsWith('Assembly')?new V3(0,0,0):undefined):this.props.get(k)}
  if(this.cls==='Script'&&k==='RunContext')return en('RunContext',this.rc);
  if((this.cls==='Script'||this.cls==='LocalScript'||this.cls==='ModuleScript')&&k==='Disabled')return this.disabled;
  if(this.cls==='Model'&&k==='PrimaryPart')return this.props.get('PrimaryPart');
  return NOP}
 index(k){
  switch(k){case 'Name':return this.name;case 'Parent':return this.parent||undefined;case 'ClassName':return this.cls}
  const sv=SVC_GET[this.cls];if(sv&&sv[k]){return sv[k](this)}
  const pv=this.getP(k);if(pv!==NOP)return pv;
  if(this.props.has(k))return this.props.get(k);
  const m=IM[k]||(CM[this.cls]&&CM[this.cls][k])||(this.isBP&&CM.BasePart[k])||(this.cls==='Model'&&CM.Model[k]);if(m)return m;
  if(this.sigOK(k)){if(k==='RenderStepped'&&ctx()!=='client')throw rt_('RenderStepped can only be used on the client');return this.sig(k)}
  const ch=this.findChild(k);if(ch)return ch;
  if(this.cls in LENIENT||!this.isBP&&LENIENT_ALL)return undefined;
  throw rt_(k+' is not a valid member of '+this.cls+' "'+this.fullName()+'"')}
 setindex(k,v){
  if(k==='Name'){if(typeof v!=='string')throw rt_('Unable to assign property Name. string expected, got '+typeName(v));this.name=v;this.fireS('Changed','Name');this.fireS('prop:Name');return}
  if(k==='Parent'){this.setParent(v);return}
  if(this.dead&&false)return;
  if(this.isBP){
   const want=PTYPES[k];
   if(want){const got=typeofName(v);if(got!==want)throw rt_('Unable to assign property '+k+'. '+want+' expected, got '+(v===undefined?'nil':got))}
   else if(!PART_EXTRA.has(k)&&k!=='ClassName')throw rt_(k+' is not a valid member of '+this.cls+' "'+this.fullName()+'"');
   switch(k){
    case 'Position':{const c=this.props.get('CFrame');return this.setP('CFrame',new CF(arr3(v),c.r))}
    case 'Orientation':case 'Rotation':{const c=this.props.get('CFrame');return this.setP('CFrame',new CF(c.p,cfFromOri(v.x*Math.PI/180,v.y*Math.PI/180,v.z*Math.PI/180)))}
    case 'BrickColor':return this.setP('Color',v.c);
    case 'Color':return this.setP('Color',v)}
   return this.setP(k,v)}
  if(this.cls==='Script'&&k==='RunContext'){this.rc=v.n;return}
  if(k==='Disabled'&&(this.cls==='Script'||this.cls==='LocalScript')){this.disabled=!!v;return}
  if(this.cls==='Model'&&k==='PrimaryPart'){this.props.set(k,v);return}
  if(this.cls==='Camera'&&k==='CFrame'&&!(v instanceof CF))throw rt_('Unable to assign property CFrame. CFrame expected, got '+typeofName(v));
  this.setP(k,v)}
 setP(k,v){const o=this.props.get(k);this.props.set(k,v);if(o===v||(o instanceof LuaUD&&o.eq(v)))return;
  this.fireS('Changed',this.cls in VAL_DEF||this.cls.endsWith('Value')?v:k);this.fireS('prop:'+k);
  if(k==='CFrame'){this.fireS('prop:Position');this.fireS('prop:Orientation')}}}
const LENIENT={};let LENIENT_ALL=true;
const typeofName=L.typeofName;
function killThreads(inst){for(const th of E.threads)if(th.T.script===inst){th.dead=true}}
const TBL=a=>LuaTable.from(a);
const need=(x,c,i,f)=>{if(!(x instanceof Inst))throw rt_('invalid argument #'+i+" to '"+f+"' (Instance expected, got "+typeName(x)+')');return x};

/* ===== metode umum Instance ===== */
const IM={
 GetChildren:nat('GetChildren',s=>TBL(s.kids.slice())),
 GetDescendants:nat('GetDescendants',s=>TBL(s.desc([]))),
 FindFirstChild:nat('FindFirstChild',(s,n,r)=>s.findChild(chkStr(n,1,'FindFirstChild'),truthy(r))),
 FindFirstChildOfClass:nat('FindFirstChildOfClass',(s,c)=>s.kids.find(k=>k.cls===c)),
 FindFirstChildWhichIsA:nat('FindFirstChildWhichIsA',(s,c,r)=>{const f=(n)=>{for(const k of n.kids)if(k.isA(c))return k;if(r)for(const k of n.kids){const x=f(k);if(x)return x}};return f(s)}),
 FindFirstAncestor:nat('FindFirstAncestor',(s,n)=>{for(let a=s.parent;a;a=a.parent)if(a.name===n)return a}),
 FindFirstAncestorOfClass:nat('FindFirstAncestorOfClass',(s,c)=>{for(let a=s.parent;a;a=a.parent)if(a.cls===c)return a}),
 FindFirstAncestorWhichIsA:nat('FindFirstAncestorWhichIsA',(s,c)=>{for(let a=s.parent;a;a=a.parent)if(a.isA(c))return a}),
 WaitForChild:gnat('WaitForChild',function*(s,n,to){let el=0,warned=false;for(;;){const c=s.findChild(n);if(c)return c;if(s.dead)return undefined;
  if(to!==undefined&&el>=to)return undefined;if(to===undefined&&el>=5&&!warned){warned=true;RT.host.print('Infinite yield possible on \''+s.fullName()+':WaitForChild("'+n+'")\'','warn',L.getCur())}
  const r=yield {k:'wait',t:0.03};el+=r[0]||0.03}}),
 IsA:nat('IsA',(s,c)=>s.isA(c)),IsDescendantOf:nat('IsDescendantOf',(s,a)=>{for(let p=s.parent;p;p=p.parent)if(p===a)return true;return false}),
 IsAncestorOf:nat('IsAncestorOf',(s,d)=>{for(let p=d.parent;p;p=p.parent)if(p===s)return true;return false}),
 GetFullName:nat('GetFullName',s=>s.fullName()),
 Clone:nat('Clone',s=>s.clone()),Destroy:nat('Destroy',s=>{s.destroy();return NONE}),
 ClearAllChildren:nat('ClearAllChildren',s=>{for(const k of s.kids.slice())k.destroy();return NONE}),
 SetAttribute:nat('SetAttribute',(s,k,v)=>{const o=s.attrs.get(k);if(v===undefined)s.attrs.delete(k);else s.attrs.set(k,v);if(o!==v){s.fireS('AttributeChanged',k);s.fireS('attr:'+k)}return NONE}),
 GetAttribute:nat('GetAttribute',(s,k)=>s.attrs.get(k)),
 GetAttributes:nat('GetAttributes',s=>{const t=new LuaTable();s.attrs.forEach((v,k)=>t.set(k,v));return t}),
 GetAttributeChangedSignal:nat('GetAttributeChangedSignal',(s,k)=>s.sig('attr:'+k)),
 GetPropertyChangedSignal:nat('GetPropertyChangedSignal',(s,k)=>s.sig('prop:'+k)),
 AddTag:nat('AddTag',(s,t)=>{s.tags.add(t);RT.tagSig('added',t).fire(s);return NONE}),RemoveTag:nat('RemoveTag',(s,t)=>{s.tags.delete(t);RT.tagSig('removed',t).fire(s);return NONE}),HasTag:nat('HasTag',(s,t)=>s.tags.has(t)),GetTags:nat('GetTags',s=>TBL([...s.tags])),
 GetPivot:nat('GetPivot',s=>pivotOf(s)),
 PivotTo:nat('PivotTo',(s,cf)=>{pivotTo(s,cf);return NONE})};
function pivotOf(s){if(s.isBP)return s.props.get('CFrame');const pp=s.props.get('PrimaryPart');if(pp)return pp.props.get('CFrame');const w=s.props.get('WorldPivot');if(w)return w;
 const ps=s.desc([]).filter(d=>d.isBP);if(!ps.length)return new CF([0,0,0]);let mn=[1e18,1e18,1e18],mx=[-1e18,-1e18,-1e18];for(const p of ps){const q=p.props.get('CFrame').p;for(let i=0;i<3;i++){mn[i]=Math.min(mn[i],q[i]);mx[i]=Math.max(mx[i],q[i])}}return new CF([(mn[0]+mx[0])/2,(mn[1]+mx[1])/2,(mn[2]+mx[2])/2])}
function pivotTo(s,cf){const piv=pivotOf(s);if(s.isBP){s.setP('CFrame',cf);return}const inv=cfInv(piv);for(const p of s.desc([]))if(p.isBP)p.setP('CFrame',cfMul(cf,cfMul(inv,p.props.get('CFrame'))));if(!s.props.get('PrimaryPart'))s.props.set('WorldPivot',cf)}
const CM={BasePart:{
  GetTouchingParts:nat('GetTouchingParts',()=>new LuaTable()),SetNetworkOwner:nat('SetNetworkOwner',()=>NONE),GetNetworkOwner:nat('GetNetworkOwner',()=>undefined),
  ApplyImpulse:nat('ApplyImpulse',()=>NONE),GetMass:nat('GetMass',s=>{const z=s.props.get('Size');return z.x*z.y*z.z*0.7}),CanCollideWith:nat('CanCollideWith',()=>true)},
 Model:{MoveTo:nat('MoveTo',(s,v)=>{const p=pivotOf(s);pivotTo(s,new CF(arr3(v),p.r));return NONE}),GetBoundingBox:nat('GetBoundingBox',s=>new Multi([pivotOf(s),new V3(1,1,1)]))}};
/* helper: remote */
CM.RemoteEvent={
 FireServer:nat('FireServer',(s,...a)=>{if(ctx()!=='client')throw rt_('FireServer can only be called from the client');s.fireS('OnServerEvent',RT.player,...a);return NONE}),
 FireClient:nat('FireClient',(s,pl,...a)=>{if(ctx()!=='server')throw rt_('FireClient can only be called from the server');s.fireS('OnClientEvent',...a);return NONE}),
 FireAllClients:nat('FireAllClients',(s,...a)=>{s.fireS('OnClientEvent',...a);return NONE})};
CM.RemoteFunction={
 InvokeServer:gnat('InvokeServer',function*(s,...a){const f=s.props.get('OnServerInvoke');if(!f)throw rt_('OnServerInvoke is not a callback');return new Multi(yield* call(f,[RT.player,...a]))}),
 InvokeClient:gnat('InvokeClient',function*(s,pl,...a){const f=s.props.get('OnClientInvoke');if(!f)throw rt_('OnClientInvoke is not a callback');return new Multi(yield* call(f,a))})};
CM.BindableEvent={Fire:nat('Fire',(s,...a)=>{s.fireS('Event',...a);return NONE})};
CM.BindableFunction={Invoke:gnat('Invoke',function*(s,...a){const f=s.props.get('OnInvoke');if(!f)throw rt_('OnInvoke is not a callback');return new Multi(yield* call(f,a))})};
CM.Player={Kick:nat('Kick',(s,m)=>{RT.host.print('Player:Kick("'+(m||'')+'") dipanggil. Simulasi tidak mengeluarkan pemain.','warn',L.getCur());return NONE}),
 LoadCharacter:nat('LoadCharacter',()=>{RT.host.print('LoadCharacter: karakter tidak didukung di simulator ini.','warn',L.getCur());return NONE}),
 GetMouse:nat('GetMouse',s=>RT.mouse)};
/* ===== service ===== */
const SVC_GET={
 Workspace:{CurrentCamera:()=>RT.camera,Gravity:i=>i.props.has('Gravity')?i.props.get('Gravity'):196.2,Terrain:()=>undefined,DistributedGameTime:()=>RT.now()},
 Players:{LocalPlayer:()=>ctx()==='client'?RT.player:undefined,MaxPlayers:()=>1,NumPlayers:()=>RT.player&&RT.player.parent?1:0},
 DataModel:{PlaceId:()=>0,GameId:()=>0,JobId:()=>'studio',Workspace:i=>i.findChild('Workspace')},
 Player:{UserId:()=>1,DisplayName:i=>i.name,AccountAge:()=>0,Character:()=>undefined,Team:()=>undefined,Neutral:()=>true},
 Camera:{},UserInputService:{MouseEnabled:()=>true,KeyboardEnabled:()=>true,TouchEnabled:()=>false,GamepadEnabled:()=>false}};
CM.DataModel={GetService:nat('GetService',(s,n)=>{if(!SERVICES.includes(n))throw rt_("'"+n+"' is not a valid Service name");return RT.service(n)}),FindService:nat('FindService',(s,n)=>RT.service(n,true)),IsLoaded:nat('IsLoaded',()=>true),BindToClose:nat('BindToClose',()=>NONE),
 GetChildren:IM.GetChildren};
CM.Players={GetPlayers:nat('GetPlayers',()=>TBL(RT.player&&RT.player.parent?[RT.player]:[])),GetPlayerByUserId:nat('GetPlayerByUserId',(s,id)=>id===1?RT.player:undefined),GetPlayerFromCharacter:nat('GetPlayerFromCharacter',()=>undefined)};
CM.RunService={IsServer:nat('IsServer',()=>ctx()==='server'),IsClient:nat('IsClient',()=>ctx()==='client'),IsStudio:nat('IsStudio',()=>true),IsRunning:nat('IsRunning',()=>true),IsRunMode:nat('IsRunMode',()=>false),
 BindToRenderStep:nat('BindToRenderStep',(s,n,p,f)=>{RT.renderBinds.set(n,f);return NONE}),UnbindFromRenderStep:nat('UnbindFromRenderStep',(s,n)=>{RT.renderBinds.delete(n);return NONE})};
CM.UserInputService={IsKeyDown:nat('IsKeyDown',(s,k)=>RT.keysDown.has(k.n)),GetMouseLocation:nat('GetMouseLocation',()=>new V2(RT.mx,RT.my)),GetKeysPressed:nat('GetKeysPressed',()=>TBL([...RT.keysDown].map(n=>en('KeyCode',n)))),IsMouseButtonPressed:nat('IsMouseButtonPressed',()=>false)};
CM.Debris={AddItem:nat('AddItem',(s,o,t)=>{const T=L.getCur();const fn=gnat('debris',function*(){yield {k:'wait',t:t===undefined?10:t};if(o instanceof Inst)o.destroy();return NONE});E.spawn(fn,[],T.ctx,T.script,T.chunk);return NONE})};
CM.CollectionService={AddTag:IM.AddTag,RemoveTag:IM.RemoveTag,HasTag:IM.HasTag,GetTags:IM.GetTags,
 GetTagged:nat('GetTagged',(s,t)=>TBL(RT.root.desc([]).filter(i=>i.tags.has(t)))),GetInstanceAddedSignal:nat('GetInstanceAddedSignal',(s,t)=>RT.tagSig('added',t)),GetInstanceRemovedSignal:nat('GetInstanceRemovedSignal',(s,t)=>RT.tagSig('removed',t))};
const toJ=v=>{if(v===undefined)return null;if(typeof v==='number'||typeof v==='boolean'||typeof v==='string')return v;
 if(v instanceof LuaTable){if(v.hash.size===0)return v.arr.map(toJ);const o={};for(const k of v.keys()){if(typeof k==='number'&&v.hash.size===0)continue;o[String(k)]=toJ(v.get(k))}return o}throw rt_("Can't convert "+typeName(v)+' to JSON')};
const fromJ=j=>{if(j===null)return undefined;if(Array.isArray(j))return TBL(j.map(fromJ));if(typeof j==='object'){const t=new LuaTable();for(const k in j)t.set(k,fromJ(j[k]));return t}return j};
const uuid=()=>'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g,c=>{const r=Math.random()*16|0;return(c==='x'?r:(r&3|8)).toString(16)}).toUpperCase();
CM.HttpService={JSONEncode:nat('JSONEncode',(s,v)=>JSON.stringify(toJ(v))),JSONDecode:nat('JSONDecode',(s,j)=>{try{return fromJ(JSON.parse(j))}catch(e){throw rt_("Can't parse JSON")}}),
 GenerateGUID:nat('GenerateGUID',(s,w)=>w===false?uuid():'{'+uuid()+'}'),UrlEncode:nat('UrlEncode',(s,x)=>encodeURIComponent(x)),
 GetAsync:nat('GetAsync',()=>{throw rt_('Http requests are not enabled. Enable via game settings')}),PostAsync:nat('PostAsync',()=>{throw rt_('Http requests are not enabled. Enable via game settings')}),RequestAsync:nat('RequestAsync',()=>{throw rt_('Http requests are not enabled. Enable via game settings')})};
class DStore extends LuaUD{constructor(n){super();this.n=n}typeof(){return 'GlobalDataStore'}
 index(k){const m=DSM[k];if(m)return m;throw bad(k,'GlobalDataStore')}}
const dsk=(s,k)=>s.n+'/'+k,clonev=v=>fromJ(JSON.parse(JSON.stringify(toJ(v))));
const DSM={GetAsync:nat('GetAsync',(s,k)=>{const v=RT.ds.get(dsk(s,k));return v===undefined?undefined:clonev(v)}),
 SetAsync:nat('SetAsync',(s,k,v)=>{RT.ds.set(dsk(s,k),clonev(v));return NONE}),RemoveAsync:nat('RemoveAsync',(s,k)=>{const o=RT.ds.get(dsk(s,k));RT.ds.delete(dsk(s,k));return o}),
 IncrementAsync:nat('IncrementAsync',(s,k,d)=>{const n=(RT.ds.get(dsk(s,k))||0)+(d===undefined?1:d);RT.ds.set(dsk(s,k),n);return n}),
 UpdateAsync:gnat('UpdateAsync',function*(s,k,f){const o=RT.ds.get(dsk(s,k));const r=yield* call(f,[o===undefined?undefined:clonev(o)]);if(r[0]!==undefined)RT.ds.set(dsk(s,k),clonev(r[0]));return new Multi([r[0]])})};
CM.DataStoreService={GetDataStore:nat('GetDataStore',(s,n)=>new DStore(n)),GetGlobalDataStore:nat('GetGlobalDataStore',()=>new DStore('global'))};

/* Raycast (hanya kotak; bola/silinder dianggap kotak) */
class RayRes extends LuaUD{constructor(o){super();this.o=o}typeof(){return 'RaycastResult'}index(k){if(k in this.o)return this.o[k];throw bad(k,'RaycastResult')}}
function rayBox(o,d,part){const cf=part.props.get('CFrame'),sz=part.props.get('Size');
 const lo=rotT(cf.r,[o[0]-cf.p[0],o[1]-cf.p[1],o[2]-cf.p[2]]),ld=rotT(cf.r,d);let t0=0,t1=Infinity,nrm=null;
 for(let i=0;i<3;i++){const h=[sz.x,sz.y,sz.z][i]/2;
  if(Math.abs(ld[i])<1e-12){if(lo[i]<-h||lo[i]>h)return null;continue}
  let a=(-h-lo[i])/ld[i],b=(h-lo[i])/ld[i],s=-1;if(a>b){const x=a;a=b;b=x;s=1}
  if(a>t0){t0=a;nrm=[0,0,0];nrm[i]=s}if(b<t1)t1=b;if(t0>t1)return null}
 if(!nrm)return null;return {t:t0,n:rotv(cf.r,nrm)}}
CM.Workspace={Raycast:nat('Raycast',(s,o,d,params)=>{const dl=Math.hypot(d.x,d.y,d.z);if(!dl)return undefined;
  let flt=[],inc=false;if(params instanceof LuaTable){const f=params.get('FilterDescendantsInstances');if(f instanceof LuaTable)flt=f.arr;const ft=params.get('FilterType');inc=ft&&ft.n==='Include'}
  const inF=p=>flt.some(f=>f===p||(f instanceof Inst&&p.isDescendantOf0(f)));
  let best=null;for(const p of s.desc([])){if(!p.isBP||p.props.get('CanQuery')===false)continue;const f=inF(p);if(inc?!f:f)continue;const r=rayBox(arr3(o),[d.x,d.y,d.z],p);if(r&&r.t<=1&&(!best||r.t<best.t))best={...r,p}}
  if(!best)return undefined;const pos=[o.x+d.x*best.t,o.y+d.y*best.t,o.z+d.z*best.t];
  return new RayRes({Instance:best.p,Position:toV(pos),Normal:toV(best.n),Distance:best.t*dl,Material:best.p.props.get('Material')})}),
 GetServerTimeNow:nat('GetServerTimeNow',()=>Date.now()/1000)};
Inst.prototype.isDescendantOf0=function(a){for(let p=this.parent;p;p=p.parent)if(p===a)return true;return false};

/* ===== Tween ===== */
const bounceOut=t=>{const n=7.5625,d=2.75;if(t<1/d)return n*t*t;if(t<2/d)return n*(t-=1.5/d)*t+0.75;if(t<2.5/d)return n*(t-=2.25/d)*t+0.9375;return n*(t-=2.625/d)*t+0.984375};
const easeIn=(s,t)=>{switch(s){case 'Sine':return 1-Math.cos(t*Math.PI/2);case 'Quad':return t*t;case 'Cubic':return t**3;case 'Quart':return t**4;case 'Quint':return t**5;case 'Exponential':return t===0?0:2**(10*t-10);case 'Circular':return 1-Math.sqrt(1-t*t);case 'Back':return 2.70158*t**3-1.70158*t*t;case 'Elastic':return t===0||t===1?t:-(2**(10*t-10))*Math.sin((t*10-10.75)*(2*Math.PI/3));case 'Bounce':return 1-bounceOut(1-t);default:return t}};
const ease=(s,d,t)=>d==='In'?easeIn(s,t):d==='Out'?1-easeIn(s,1-t):(t<0.5?easeIn(s,2*t)/2:1-easeIn(s,2-2*t)/2);
const lerpV=(a,b,t)=>typeof a==='number'?a+(b-a)*t:a instanceof V3?new V3(a.x+(b.x-a.x)*t,a.y+(b.y-a.y)*t,a.z+(b.z-a.z)*t):a instanceof C3?new C3(a.r+(b.r-a.r)*t,a.g+(b.g-a.g)*t,a.b+(b.b-a.b)*t):a instanceof CF?CFM.Lerp.fn(a,b,t):t>=1?b:a;
class TInfo extends LuaUD{constructor(o){super();this.o=o}typeof(){return 'TweenInfo'}index(k){const m={Time:'t',EasingStyle:'s',EasingDirection:'d',RepeatCount:'rc',Reverses:'rv',DelayTime:'dl'}[k];if(!m)throw bad(k,'TweenInfo');const v=this.o[m];return m==='s'||m==='d'?en(m==='s'?'EasingStyle':'EasingDirection',v):v}}
class Tween extends LuaUD{
 constructor(inst,info,goal){super();this.inst=inst;this.info=info.o;this.goal=goal;this.state='Begin';this.t=0;this.start=null;this.completed=new Signal('Completed')}
 typeof(){return 'Tween'}
 index(k){if(k==='Completed')return this.completed;if(k==='PlaybackState')return en('PlaybackState',this.state);if(k==='Instance')return this.inst;if(k==='TweenInfo')return new TInfo(this.info);const m=TWM[k];if(m)return m;throw bad(k,'Tween')}
 step(dt){if(this.state!=='Playing')return;const I=this.info;this.t+=dt;let el=this.t-I.dl;if(el<0)return;
  const dur=Math.max(I.t,1e-6),cyc=I.rv?dur*2:dur;let n=Math.floor(el/cyc);
  if(I.rc>=0&&n>I.rc){n=I.rc;el=cyc*(I.rc+1)}
  let ph=el-n*cyc;if(I.rv&&ph>dur)ph=2*dur-ph;let a=Math.min(Math.max(ph/dur,0),1);
  const done=I.rc>=0&&el>=cyc*(I.rc+1);if(done)a=I.rv?0:1;
  const k=ease(I.s,I.d,a);for(const p in this.start){this.inst.setindex(p,lerpV(this.start[p],this.goal[p],k))}
  if(done){this.state='Completed';this.completed.fire(en('PlaybackState','Completed'));RT.tweens.delete(this)}}}
const TWM={Play:nat('Play',t=>{if(t.state==='Playing')return NONE;if(t.state!=='Paused'){t.start={};for(const p in t.goal)t.start[p]=t.inst.index(p);t.t=0}t.state='Playing';RT.tweens.add(t);return NONE}),
 Pause:nat('Pause',t=>{t.state='Paused';RT.tweens.delete(t);return NONE}),Cancel:nat('Cancel',t=>{if(t.state==='Playing'||t.state==='Paused'){t.state='Cancelled';t.completed.fire(en('PlaybackState','Cancelled'))}RT.tweens.delete(t);return NONE})};
CM.TweenService={Create:nat('Create',(s,inst,info,goal)=>{need(inst,0,1,'Create');const g={};for(const k of goal.keys())g[k]=goal.get(k);return new Tween(inst,info,g)})};
/* Mouse stub */
class MouseU extends LuaUD{constructor(){super();this.sg={}}typeof(){return 'Instance'}tostring(){return 'Mouse'}
 index(k){if(['Button1Down','Button1Up','Move','Button2Down'].includes(k)){return this.sg[k]||(this.sg[k]=new Signal(k))}
  switch(k){case 'X':return RT.mx;case 'Y':return RT.my;case 'Hit':return new CF([0,0,0]);case 'Target':return undefined;case 'UnitRay':return undefined}throw bad(k,'Mouse')}}

/* ===== runtime ===== */
function killAll(){}
function create(host){
 host=Object.assign({print(){},error(){},now:()=>performance.now()/1000},host||{});
 const I=L.create({print:(t,k,T)=>host.print(t,k,T),error:(e,th)=>host.error(e,th),now:host.now,debug:host.debug});
 E=I;const R={host,I,tweens:new Set(),renderBinds:new Map(),keysDown:new Set(),mx:0,my:0,ds:new Map(),svc:new Map(),tags:new Map(),last:null,player:null,camera:null,mouse:new MouseU(),cache:new Map(),running:false,modCache:new Map()};
 RT=R;R.now=()=>I.now();
 R.tagSig=(w,t)=>{const k=w+':'+t;let s=R.tags.get(k);if(!s){s=new Signal(k);R.tags.set(k,s)}return s};
 const root=new Inst('DataModel');root.name='Game';R.root=root;
 R.service=(n,soft)=>{let s=root.findChild(n);if(!s&&!soft){s=new Inst(n);s.parent=root;root.kids.push(s)}return s};
 const G=I.G;
 const def=(n,v)=>G.set(n,v);
 const tbl=o=>{const t=new LuaTable();for(const k in o)t.set(k,o[k]);return t};
 def('game',root);def('Game',root);def('Enum',new EnumRoot());
 def('Vector3',tbl({new:nat('new',(x,y,z)=>new V3(x||0,y||0,z||0)),zero:new V3(0,0,0),one:new V3(1,1,1),xAxis:new V3(1,0,0),yAxis:new V3(0,1,0),zAxis:new V3(0,0,1)}));
 def('Vector2',tbl({new:nat('new',(x,y)=>new V2(x||0,y||0)),zero:new V2(0,0),one:new V2(1,1)}));
 def('UDim',tbl({new:nat('new',(s,o)=>new UDim(s||0,o||0))}));
 def('UDim2',tbl({new:nat('new',(a,b,c,d)=>new UDim2(a||0,b||0,c||0,d||0)),fromScale:nat('fromScale',(x,y)=>new UDim2(x||0,0,y||0,0)),fromOffset:nat('fromOffset',(x,y)=>new UDim2(0,x||0,0,y||0))}));
 const cfNew=(a,b,c,...r)=>{if(a===undefined)return new CF([0,0,0]);
  if(a instanceof V3){if(b instanceof V3)return lookAt(arr3(a),arr3(b));return new CF(arr3(a))}
  if(r.length>=9)return new CF([a,b,c],r.slice(0,9));
  if(r.length===4){const q=r.slice(3).concat(r.slice(0,3));const n=Math.hypot(...q);const qq=[q[0],q[1],q[2],q[3]];const w=r[3],x=r[0],y=r[1],z=r[2];return new CF([a,b,c],q2r([w,x,y,z].map(v=>v/Math.hypot(w,x,y,z))))}
  return new CF([a,b||0,c||0])};
 def('CFrame',tbl({new:nat('new',cfNew),identity:new CF([0,0,0]),Angles:nat('Angles',(x,y,z)=>new CF([0,0,0],mmul(mmul(Rx(x||0),Ry(y||0)),Rz(z||0)))),fromEulerAnglesXYZ:nat('fromEulerAnglesXYZ',(x,y,z)=>new CF([0,0,0],mmul(mmul(Rx(x||0),Ry(y||0)),Rz(z||0)))),
  fromOrientation:nat('fromOrientation',(x,y,z)=>new CF([0,0,0],cfFromOri(x||0,y||0,z||0))),fromEulerAnglesYXZ:nat('fromEulerAnglesYXZ',(x,y,z)=>new CF([0,0,0],cfFromOri(x||0,y||0,z||0))),
  lookAt:nat('lookAt',(p,t,u)=>lookAt(arr3(p),arr3(t),u?arr3(u):null)),fromAxisAngle:nat('fromAxisAngle',(ax,an)=>{const n=Math.hypot(ax.x,ax.y,ax.z),x=ax.x/n,y=ax.y/n,z=ax.z/n,c=Math.cos(an),s=Math.sin(an),t=1-c;return new CF([0,0,0],[t*x*x+c,t*x*y-s*z,t*x*z+s*y,t*x*y+s*z,t*y*y+c,t*y*z-s*x,t*x*z-s*y,t*y*z+s*x,t*z*z+c])})}));
 def('Color3',tbl({new:nat('new',(r,g,b)=>new C3(r||0,g||0,b||0)),fromRGB:nat('fromRGB',(r,g,b)=>new C3((r||0)/255,(g||0)/255,(b||0)/255)),fromHSV:nat('fromHSV',(h,s,v)=>hsv(h,s,v)),
  fromHex:nat('fromHex',h=>{h=String(h).replace('#','');return new C3(parseInt(h.slice(0,2),16)/255,parseInt(h.slice(2,4),16)/255,parseInt(h.slice(4,6),16)/255)})}));
 const bcn=n=>{if(!BC[n])n='Medium stone grey';return new BCol(n)};
 const bcT={new:nat('new',(a,b,c)=>{if(typeof a==='string')return bcn(a);if(typeof a==='number'&&b!==undefined)return nearBC(new C3(a,b,c));return bcn('Medium stone grey')}),Random:nat('Random',()=>{const k=Object.keys(BC);return new BCol(k[Math.floor(Math.random()*k.length)])})};
 for(const n of ['White','Black','Red','Blue','Green','Yellow','Gray']){const map={Red:'Bright red',Blue:'Bright blue',Green:'Bright green',Yellow:'Bright yellow',Gray:'Medium stone grey'};bcT[n]=nat(n,()=>bcn(map[n]||n))}
 def('BrickColor',tbl(bcT));
 def('TweenInfo',tbl({new:nat('new',(t,s,d,rc,rv,dl)=>new TInfo({t:t===undefined?1:t,s:s?s.n:'Quad',d:d?d.n:'Out',rc:rc||0,rv:!!rv,dl:dl||0}))}));
 def('RaycastParams',tbl({new:nat('new',()=>{const t=new LuaTable();t.set('FilterDescendantsInstances',new LuaTable());t.set('FilterType',en('RaycastFilterType','Exclude'));t.set('IgnoreWater',false);return t})}));
 def('Random',tbl({new:nat('new',seed=>{const r=L.makeRng(seed===undefined?Date.now():seed);const o=new LuaTable();const m=new LuaTable();o.meta=m;
  m.set('__index',tbl({NextNumber:nat('NextNumber',(s,a,b)=>a===undefined?r():a+(b-a)*r()),NextInteger:nat('NextInteger',(s,a,b)=>a+Math.floor(r()*(b-a+1))),NextUnitVector:nat('NextUnitVector',()=>{const z=r()*2-1,t=r()*Math.PI*2,q=Math.sqrt(1-z*z);return new V3(q*Math.cos(t),z,q*Math.sin(t))})}));m.set('__metatable','locked');return o})}));
 def('Instance',tbl({new:nat('new',(c,p)=>{if(!CREATABLE.has(c))throw rt_("Unable to create an Instance of type '"+c+"'");const i=new Inst(c);if(p instanceof Inst)i.setParent(p);return i})}));
 def('shared',new LuaTable());
 /* require */
 def('require',gnat('require',function*(m){
  if(!(m instanceof Inst)||m.cls!=='ModuleScript')throw rt_('Attempted to call require with invalid argument(s).');
  const key=m.id+':'+ctx();const c=R.modCache.get(key);
  if(c){if(c.running)throw rt_('Requested module was required recursively');if(c.err)throw new L.LuaError(c.err);return c.val}
  const ent={running:true};R.modCache.set(key,ent);
  try{const f=I.compile(m.src,m.fullName());const T=L.getCur();const sv=[T.chunk,T.script];
   const r=yield* call(f,[]);if(r.length!==1){throw rt_('Module code did not return exactly one value')}
   ent.val=r[0];ent.running=false;return r[0]}
  catch(e){ent.running=false;if(e instanceof L.LuaError)ent.err=e.value;else{R.modCache.delete(key)}throw e}}));
 /* script global per thread: dipasang lewat scope root */
 R.startScript=(inst,context)=>{
  const chunk=inst.fullName();let fn;
  try{fn=I.compile(inst.src,chunk)}catch(e){if(e instanceof L.LuaError){host.error(e.value,{T:{script:inst,chunk}});return}throw e}
  const sc=fn.env;sc.v.set('script',inst);
  return I.spawn(fn,[],context,inst,chunk)};
 /* bangun DataModel dari proyek: tree = [{cls,name,src,dis,rc,kids}] */
 const mk=(n,parent)=>{const i=new Inst(n.cls==='StarterPlayerScripts'||n.cls==='StarterCharacterScripts'||SERVICES.includes(n.cls)?n.cls:n.cls);i.name=n.name;i.src=n.src||'';i.disabled=!!n.dis;i.rc=n.rc||'Legacy';i.node=n;
  if(i.isBP){if(n.pos)i.props.set('CFrame',new CF(n.pos.slice()));if(n.size)i.props.set('Size',new V3(n.size[0],n.size[1],n.size[2]));
   if(n.col){const h=parseInt(n.col.slice(1),16);i.props.set('Color',new C3((h>>16)/255,((h>>8)&255)/255,(h&255)/255))}
   if(n.tr)i.props.set('Transparency',n.tr);if(n.shape&&(n.cls==='Part'||n.cls==='SpawnLocation'))i.props.set('Shape',en('PartType',n.shape))}
  i.parent=parent;if(parent)parent.kids.push(i);for(const k of n.kids||[])mk(k,i);return i};
 R.build=(tree)=>{root.kids=[];R.svc.clear();
  for(const n of tree){const s=new Inst(n.cls);s.name=n.name;s.parent=root;root.kids.push(s);s.node=n;for(const k of n.kids||[])mk(k,s)}
  for(const n of SERVICES)if(!root.findChild(n)){const s=new Inst(n);s.parent=root;root.kids.push(s)}
  const ws=root.findChild('Workspace');R.camera=new Inst('Camera');R.camera.name='Camera';R.camera.parent=ws;ws.kids.push(R.camera);G.set('workspace',ws);G.set('Workspace',ws);
  return root};
 const inside=(i,cls)=>{for(let a=i.parent;a;a=a.parent)if(a.cls===cls)return true;return false};
 R.start=()=>{
  R.running=true;const out=[];
  const all=root.desc([]).filter(d=>d.cls==='Script'||d.cls==='LocalScript');
  const srv=[],cli=[];
  for(const s of all){
   if(s.disabled)continue;
   const inSrvArea=inside(s,'Workspace')||inside(s,'ServerScriptService');
   if(s.cls==='Script'){
    if(s.rc==='Client'){cli.push(s);continue}
    if(s.rc==='Server'||inSrvArea)srv.push(s);
    else host.print("Script '"+s.fullName()+"' tidak berjalan: Script RunContext Legacy hanya jalan di Workspace atau ServerScriptService.",'warn',null)}
   else{
    if(inside(s,'StarterPlayerScripts')||inside(s,'StarterGui')||inside(s,'ReplicatedFirst'))continue; // dijalankan dari salinan klien
    if(inside(s,'StarterCharacterScripts'))host.print("LocalScript '"+s.fullName()+"' tidak dijalankan: tidak ada karakter di simulator ini.",'warn',null);
    else host.print("LocalScript '"+s.fullName()+"' tidak berjalan di Roblox asli pada lokasi ini. Pindahkan ke StarterPlayerScripts atau StarterGui.",'warn',null)}}
  for(const s of srv)R.startScript(s,'server');
  // pemain
  const P=new Inst('Player');P.name='Player1';R.player=P;
  const pg=new Inst('PlayerGui'),pscr=new Inst('PlayerScripts'),bp=new Inst('Backpack');
  for(const c of [pg,bp,pscr]){c.parent=P;P.kids.push(c)}
  const players=root.findChild('Players');P.setParent(players);
  // klien: salin StarterGui & StarterPlayerScripts
  const spl=root.findChild('StarterPlayer');
  const cp=(from,to)=>{if(!from)return;for(const k of from.kids){const c=k.clone();c.parent=to;to.kids.push(c);cli.push(...[c,...c.desc([])].filter(d=>d.cls==='LocalScript'&&!d.disabled))}};
  cp(spl&&spl.findChild('StarterPlayerScripts'),pscr);cp(root.findChild('StarterGui'),pg);
  const rf=root.findChild('ReplicatedFirst');if(rf)for(const d of rf.desc([]))if(d.cls==='LocalScript'&&!d.disabled)cli.push(d);
  for(const s of cli)R.startScript(s,'client');
  R.last=I.now()};
 R.frame=()=>{
  if(!R.running)return;const n=I.now(),dt=Math.min(Math.max(n-(R.last||n),0),0.25);R.last=n;
  I.tick();
  for(const t of [...R.tweens])t.step(dt);
  const rs=root.findChild('RunService');
  if(rs){rs.fireS('PreRender',dt);rs.fireS('RenderStepped',dt);for(const f of R.renderBinds.values())I.spawn(f,[dt],'client',null,'RenderStep');rs.fireS('Stepped',n,dt);rs.fireS('PreSimulation',dt);rs.fireS('Heartbeat',dt);rs.fireS('PostSimulation',dt)}
  I.tick()};
 R.input=(kind,key,down)=>{ // kind: 'key'|'mouse'
  const uis=root.findChild('UserInputService');if(!uis)return;
  const o=new LuaTable();const kc=kind==='key'?en('KeyCode',KEYS[key]!==undefined?key:'Unknown'):en('KeyCode','Unknown');
  o.set('KeyCode',kc);o.set('UserInputType',kind==='key'?en('UserInputType','Keyboard'):en('UserInputType',key||'MouseButton1'));o.set('UserInputState',undefined);
  if(kind==='key'){if(down)R.keysDown.add(kc.n);else R.keysDown.delete(kc.n)}
  uis.fireS(down?'InputBegan':'InputEnded',o,false);
  if(kind==='mouse'){const m=R.mouse.sg[down?'Button1Down':'Button1Up'];if(m)m.fire()}};
 R.stop=()=>{R.running=false;I.stop();R.tweens.clear();R.modCache.clear();R.renderBinds.clear();R.keysDown.clear();R.ds.clear()};
 R.parts=()=>root.findChild('Workspace')?root.findChild('Workspace').desc([]).filter(d=>d.isBP):[];
 return R}
const API={create,Inst,V3,V2,CF,C3,en,KEYS,SERVICES,lookAt:null};
if(typeof module!=='undefined'&&module.exports)module.exports=API;else root.HkaRbx=API;
})(typeof window!=='undefined'?window:globalThis);

/* Halaman /roblox/ untuk HKA: explorer + editor Luau + simulasi + tampilan 3D. Ikon skrip dari gambar pengguna. */
(function(){'use strict';
if(window.hkaRoblox)return;
const ICON={"Workspace": "data:image/png;base64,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", "Players": "data:image/png;base64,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", "Lighting": "data:image/png;base64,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", "MaterialService": "data:image/png;base64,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", "ReplicatedFirst": "data:image/png;base64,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", "ReplicatedStorage": "data:image/png;base64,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", "Folder": "data:image/png;base64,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", "ModuleScript": "data:image/png;base64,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", "Model": "data:image/png;base64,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", "ServerScriptService": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAARa0lEQVR42q2Za4xd11XHf2vtfc65z7nz9NiOYyepHadxSyimBByqGqRK8AGBhBwkVImX1CKkfuTzzPAdpKpCiEogJD4RfwIEAcTDEaIgaNoSSNo8moyT+DWep2fu3Hseey8+nHPHM7GTQssZjWbOuXfvs/7r+V9rCx9+CUsIy0v3n1x9TXj+apjcXvzCxc63f+yx80U/ezZk/kdx7uPm5CRKDyQhmgPLETaI3MDiOyDfxqf/jcTXSd98j596qTry1heuOBbWhMsvBQTje1z+Iz9dxpAVA2keRAEBQxb/9HOdl2cXFon+OKKz4qWLkSI4xJSoigBmglmCSAvVDlGmiczT1nX809vYS9sPCHr52PcU/GEAmm2atcvLjdQrdvAMMcyE1eXBnc+MTrB17zFyzhHiI1YyQxk6mKWgDjGHGSAO0bSxyhzKPhZGjGRMQs5f/TK8sDhma1jxha9WPA9c+YBMH2GJ+wAMWF4SLl9Wrh1TLgCvAktUrBxsYPCrGTJ/kpJPkCRPI/YE0U5gYZHIFGVoYaSAEsXAPBLbqJ9GRDHLKOliMaUKirY8ydY6j/Z3ePniiCtErq0Jl5cEWzYQwQxEHgrCHSBlSVgGVh8TVu8K3Y7y8UWleDRy9bXmOxg/8dNTaPUJRsVz5OEnKeIPY3KSMs4RrYtZSiTBzNWeZ4pogmoLRx9klhjnMOki4lGDDoE0G1MMxuz/QmT/OlxYgOVrAiiPrcLKS/ZRFjBWVoyVA1sElhBe/ILjC1fjfb+C9uZOK98tH3FRPonKp5jK+tGDVREro5kiOJ3ETL1SVPEKiZuoa44y9IEMXEIRjbi7S4d1nn8+HHHry5+F5Q+PAcWW9APPrAZE5ItfLY/4n5n2Vnc7g29tzvRf2VwcvLHbH6zu078xorWe4/dLkRBruyYC3gnOCU5Aml+v0EmE1M/j9RxWfQLsY2R++iHyGW+cF3jNs/RZjy0pdpBRDiygGPawQPnsZ/EvLf+K5/KPGC+eA/6go2U+13t7p+/HIdE0hZkh+SBlPPCMZrzZXCtWqSreCYpQiVGBFAGqiGkDIlGlinOUcgb0Onmc40zX33dpjKUlZeaeZ2YLbrWFa8C1pYitHAS2B+Ih4QXB+LMX3Gz+591/29ubZejb3Lxu/OzYWF/vj3rp41m02WS7UF+VUbZLkZlUbD6jilmIqTPzogEg0Yk9oYqGEBAgqKftwbkMCfMQFnE6y116wN5hl4X34Ym3K668XCF/07j7YQvISgTk7Jd+Jl37TL97r9Pvk/zdzM44WbDO9ByeNmtjo7gD22W3nEtPFSe7pyRKJ+6VUUWMshK3h6RbmCUCFikrI3Y85hqrCxGowKwWTxypE/KqQ2mzOObYG8/zT7+1x927gSdmKnYxLl8pkCNxMXEuOQjipyFZ69tsFdMTzofHA/Kx4DklKjMYGTsVMh6Z5SErp9PB7rnpY/l0Nkh3Cuf3LWgZhGjih5XaRo4EQUqhqozQ8YTUg0MQhIhQR0Mjg6SIDAhyHG9nKPNAqzVkY39Mul0A+8CDAK6+oCz8vvglSP/0cz8xvb/YO16qfzJE/RE8zyD6uCX0MDx5hMLATKvMaXy0lxbH2i3dKyXdKn26mZPuFkgezI9McCWmCk6IXkUyw8QJ4JAIZq4WaSKXtFFOIPIkFlNafhPVEfs7I6798xZvfOkuT34lPwLgyqvGNUTO//qlk2uPLcwNT/Ufi1Puh6rUXSLVi6S6SOoh2v3gsIZVOKm9dBxw2zmttRHZRo6/VyLBiKlQ9j3FdItiNiMMEixxhhCJESIqicOcRMaVELmN2OsYb6F2A9hEdJ/KRjg2ieVNyuIOeRiyNZPzxa+WACyh/vpzj5yLPpmLHc5Y5h4XZ6ct0Xn6bVAgxBpErI2OWA2gyauhn0hRGaJCyBQtY8TMYqrRfJOVzUDMDqqpRSWoYUQwQSxF5RgRRXQB1V0iOVLlGNuY3kZa15mSd+lt3cSWNpCVyArRFwu9TwDTJpxEOG0m86g6YoQKKCsIhokcrh61UDEKCqGXkHvQrkfH0aQK0RQLbW/mBDMxojRrADRYtFoxBqAZIS5gMgVWIJQQAlARbURknURfR/lPQjfyr6/tASMAHxOeRqQLMo+xgFmLaMY4QFVBGcEs1HFneihP138cxFSISYp0IlJGJ2VwGs1MHZYquCadinC0DAGiACkiXVRApfbXqKBWs4LIkGiPYOLxtkc+2MKWbrK8gkfkYyAtYAphBpMMi4ZpdVAflFDTYhwGgrna3AgimBdwgonWBDQaJog4B05R7xCVidfdr/cTVYiASk1BksOAEbwqVZxmffeTDMtK1G+6wu10/n5L00u/OfbACZAErI3RQ0gwVSw4QvOa2OhNRMHETKQR/75QEw07gUSJzuESh3qPc85QQaQJfg6BqAEIKoZrhJdGdV6glRiJGt57u7511lV8PBW3nsZIi96mJ8oAokckrRsSq+lrwGGRA1ZWx7A+1A1i49tidXyo1q1DGTENtXZFHlh2AIDGbSbWiNGIQOKETiJkDoYFFoNFk1ZEpnKz6aFWuUfoYGhNrc2hEohBiHKf5FnzduFB8x/QP0PMgmE5YmOIo2g2wmIRLVSEYEf2Y8LCDpuEWGeqWGIYqp5uVoPYzT2j/A5Ovl1SvE81WofRuq+1iiOaIhhmdXpTMaIpJg8jiQ1/UsU14EKEYDnobUTeRfQ9pLqFjTaohvuMhpEybzKY1hXZSayLmRiG4SxiYlRVBImkzpF1oPTKqEjY3t/zbK862bjR2is2zrqdPY/aCMOj4iCmmLoD7apYQ7/um7smZ/WPNoTNCeRgVRzj5F2c+zrGK7jqu3DvDuXLQ75719hr8JcIFUKbAx+lOETgNpv/ZxGOA08At1Beoar+kd3qLfIceBnwRDYQS4EWpn2gQ6Ie1dqvLdQCHzY0ZqgEwKEK3tU1w4V9sPcI1X+ltP6jeGrmOqf/ZKSihHjElMJVhCuHAHxwInLUWQ9XIM9NOtxbdxs7W+JRfRezHiIDxFIEyJJaq0Vs6kkMR1xJpCIS0OjwoIkKBcQQh2i8iYS35gp99+ajXxnz17+3wFzxCCUpSS1QSWnJleSDwn4UAAOshCzZYarYvdtfyzdbezZyHrHvgpvG7DgS2yDzuKbpKGPt76YVavFQYJcIAVARJ+o80ZUCcR+X32V0a+3Wz7+0v/e3f3gs6dx87h7DS1OjR6aypFMBkpAEIBLxDwVQoU2za+h9KyQV2Wi4Nb0edvrb5X5rFMbOY8kbYLNYzFHJCHGRKmSo2CS/QXSYOJQaQIyKUIGmgiCJmqAKAap7I9xre2Ym/Htx8ka1/ZnNpPzFLImDrBZagIgSUZRwSEQ5TFWa+9jcgwVK3dMiGUqV5FSukohH9Q0kToMOscphMksZPKotsASvCqI4d5/EVdFhpCQO6WVor2VEk7AV+8Sxsn43AEIvTBVDe3xwbPb0VLt3X7iHzUX+F5fzCcELlYVhMBtFwzxi7xDpgNwjGojr1HkmLlKFWUwyMgeZN3zztqphmKmDXooMWpEYFJU24yLhdmP+4+1qbnvBpJ9FQGKslR4/NHYPR2v9PVU9MMK4yGNZVW+rc/+l6taQCk93/Rb5gmM83MMElISAkZdjghRYmMO0g+j9mhACWDNlKAKMK0cZIVqgjLCHqqjlFstee37LfBgBXVWthyy1GexDAvgg1Sk1gZowI6/uzqA39Y+K/cPezr03idE8l66OmqFqYCrzRJfUVDoOQTZwMkcVZ9nLewhps3VAouHEmSFWGbYzEqJdJ8o9Cixa1LIsVdvJGHSfQDuv8mo8HktRFFVVVVFEvKoecSozw8wqEQlJkqRpmkqWZSRJgqremur1/ntKe/966tlT7x8dLT5/dcRff2mN6p7H+ZIg6zgWMKZQ+mAdIGneUg+7Ak4NcSba9NirTuR6qCiAhIRWs8aCher27dvhO9/5jt64caPa29sLIoJzzqlq3e0BMUZijKX3PszOzrqzZ8/K2bNnGQwGdbmDXTrsAmJmH5hO790e0ktvMqr2EH2foB3akmGWElJPMkmjFUQxvEqqTqfTjh8lIRYxbieW3Ag32Qd8QtIFOkBaVmVy69Yt/frXv67f+MY3bH19XZ1zSZIkRwCEEKiqylqtlp45cyapqkpOnjzJYDBAVVOg1+y5A8hRAM9fDRi7LC/tceE14dU14fLl+rM3bgkXH5wJn1yr9Iunn/X/vr4Tr053yp8ro129SgDSiqrt8RngVVXG47Hb2tqSO3fuuDt37iAirtVquYkXmRlVVZHnuW+1WpKmqdvZ2ZEQDoYSEwDTZnYHMM8LV+rU8urTxspKQ9JW7pfwlZc+Mlu8Bfw29ycGL9iEuqIe7w/QitDv93n00UfZ3t5mYWEBgFarVbcDqsQYKcuS/f19vPecOnWKwWCA937iXqqqCZCtrq6mq6ureK48XQv7S78T+X+8dnZ23GAwEEAikHjPyZMnuXTpEmfPnmU8HmNm+LrhQaSeehRFwWg0IsZIt9vl9OnTtFqtOrXWWcwAGw6Hsd/v22Qy9wNdZibygfl9jDEGiEKMioIIx44dY25ujqqqiDFOhEJEDgCEECjLkqqqT56yLKPdbh9ugQJQXrhwoRQR8w+O6wyuPl875ZU14eXzwsvAzNZDc/aVUz/u/oh/8Us3/iKsfPV3i2WWI2AzMzMVkIOGh7DKxqvkwPcngLz3TNLmw64QAs65Dzliqo9phIWnhf4t4eUZ+JdMOQdw/KEbbu9G3d0u3Xv31uDnzh8GWY9FmvGbmbG2tsb777/P2toaeZ4faL7JPDjn6Ha7zM7Ocvz4cWZnZ+l2u3bIdYJz7sh5hT+q/8nkgMAywrIZf7ks/Cwfeshw6cIZ+6nxU0y3CH/81G9Uy8BKPT6WwxStqipu3rzJ1772NV555RW2t7cREZIkoSgKiqLAe8/s7CynT5/m/PnzPPnkkzz11FPW6XQsxjgB8j1PKe2gB1uRB8bZDxxkmgVAn+F4+DVpDgHv792KMXpVFTNjd3eX9957j9dff527d+/inCNJEvI8J89zvPcsLCyQ5zmdTofBYMATTzyhnU6n5vBlmSRJ4g5TEP99xu2Rdh6I1xqzLi8vy8WLF/2bb745OHfu3BTQmixqtVoH7uG9F+89SZJQluUBgLm5ORYWFuj3+2RZRlMjDJCtra2+976Vpqnr9/vfP4BJ1WyC0IBwuRmsrKysZJ///Of777zzziPz8/PHB4NBD3DOOU6cOMGnP/1pFhcXdTweR0Cccwf5X1XpdrssLCzY4uKizczMkGXZQfBubGxkIYQ0TVM1M0Tk+wOwfHCGjImIWc2NOHv2bPrss89OP/fcc4+KyNObm5uPOeeme72eOudYXFxkenqaZ555BjOTGCPOuQmBO0irrVaLLMswM9I0JcbI+vo6GxsbIzMbhxDC+fPnv38LLC8vSwMiNpYwgC9/+ctZt9t9ZH5+/plut/sp4JyZzTQVlFarNSlK8pDWxj4Q+ApYjLEcjUaju3fvjnZ3d18viuLOvXv3xj9QDFy7dk0uXLigHyxgs7Oz3V6vd6bdbn+q1Wp9qt1uL3rvB03fNSE0GmOshzZSk0Or1R9rXYiamVNVaZqgvbIsb1RV9d7+/v63dnd3V4fD4cE52v8ZgNScRkaj0QOFbX5+PnPOnUiS5Enn3Ll2u91OkiRthDkA0Nw/UNAmQkn9wAFWluX+cDi8XRTFa/v7+69tbm7eWF1d3T88Z/k/B/DFixdpt9sPAKjlTaa99yfa7fZsu91up2nqG4FCwzAmhUtCCAfUoSgKq6rKQgjEGMXMJIRgVVXleZ5vmtm7eZ6vvv322xsvvvhi/gO50KuvvipZlj0AIEkSF0LoqurUYDCQVqtlD6ECVpalTLLIJMOYmamqTIjdhC6EEMqqqoZlWW6ORqONb37zm7tvvfVWOdnvfwDmQ9A/x9q5pQAAAABJRU5ErkJggg==", "Script": "data:image/png;base64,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", "ServerStorage": "data:image/png;base64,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", "StarterGui": "data:image/png;base64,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", "ScreenGui": "data:image/png;base64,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", "ViewportFrame": "data:image/png;base64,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", "LocalScript": "data:image/png;base64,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", "ImageButton": "data:image/png;base64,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", "TextButton": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAYAAABXAvmHAAAKSUlEQVR42tWZW28kx3XHf/9T1d0zQ3Kv1K4lrQzLluPASJCnBMmT4Q+R13yXfJ18hgCJnpJXI0biyEhiS+vdSOaa3OVlZrq7zslD9ZBDci/iamXHBRTRHPSpOvfLv+GPfgW69n/9Ra/Z9b2rtN+Mh81ZL79TL+dVAD/5p5/ktv+o27lzMhvT3g6MC5uZdcC6B3qgrTTWWDQ7jZcPGk9dCiPFWzG9AmbTmevexoPBylA0Ho4GW3dO9/pq6bBzlsvx6enR7qpvf7D+9Kd/P+rHP/9x+8Odv1yMvz2+F7n5Th7tu6Pi/dylzszw3mFwSAYGkeR5l4FFGvNOGtKCQmqAUi+dVvHNn2klw0AkkKVQigCI4oqTyMPzoS1nNLEsuXIMmGOt4Q7jul83TfNk6MsXqfWndntx+PhZd5o/OfpkPxjvyJpHEfqRW/yFiD/1kVshJ0aHCPACnpD7OBz7Oo9lOa7Tyo80onFj0nox4DH9sLGPBLhkIJPTpmIFvERi8LasfR7rWHiJDjchDzwUQOBIvPDi/5ESP2NI/6kTf/z9sj7MzGY/Kn25H8b3UsSfh8dfN4v2+81um0HE4CBQsnrUqkRZjT4eDF6GftBIISLqS5Mjb/7okr8SgSahXI5DEElmKbVpkZq0SNbuZMNsowHUCCnoj/txWA77SpYxtaWw57N0kEPxV3K/K/Qh8CdK9qi93eVmtw2BfAxIwrIREZQXgzj1ND7z5Ad9U45LdTEZJKBqGCVB0jn3UaiWHANfB9E7EYHNE839jvRoRrPXkHdbaC8EsCRIBMlyWZWP3ONIYBHlfqDDHIW/UWIO3CV4CGrKyqH0inMtGNYZUYLhaM36N0tWn52w/vWKcjDgawcTSoCpPjdUITba9wCHGAJfFeLMiQDbS3QfzYhVARNhgRap0pQpzSRT6QughsL7JOGjP5SG0wz6swhL4B2yOSUYX/QxQtWaAs0trDOiR8PBmvXTFevPlyz/+0zlqwFfVTcjCU0+Hwa6GgNWPcjXkwAe2F7Cx0LaS6E7iWhBe1YjaAgJoWREOO4B4pZX2z6IiDFLfFhvlBFVAx4xKqJETIm3QIxVIxByQmFSNIhOUmWVCKpr9I4PAb0TY1SLdEZaJDQzNLMqcAnoRCTCFe5BRDgqk9gRRFQlOjKBIS0EM1CEIrLlPKv2sqqdIIASoVQVKAiFHHkAGdLtpPxBq3mD/AMXY3URXxXi+Uh5PjAejowlYKzKT4tE+7AjPWixnTQpxSGLfC+THjSmHStuQqhmhdCkFYFCkpKkvLFwQuRw2E4Xql6Xsa1M4hExIDywbOR7LTKjfThjY6UYgnJcGL5cMzxdoWY13V1QJ5r9lubjObNPFjTvtZBVrTUG6ox8N0u72UgGVYnShgeiuqZt81lXpnC9ktqVZiIQTj0ki7SbUGsoCBowEz4E5dmIMsTg+IsRe14ovUNn2F4iv9fSfndG99EMdYnonbIqtXZ0JnVGZXpqEa6ul/CaQ7Gt/Rp0canr4dzBp6PVGCkRyqDOUBa2ru6SjjJpliDbORc1EIXNE2kvk+5lbJ7x3tGJVYGn1CsB8dJ+6bLqNwLIpNe9cJV+w1BYiO18n6h7ctuaOmvgh9ecD1HfyYJGqEx0RSR79d1b3nDNhzLx1h3kRevgW/9/ne2voLvp/UDGp8erEt5EiJsyEC8x602WX1Dm84C96VJtGy5tvcENtul0A5pXJZkg7BsMIX/4pU3SelsB/CU73mj+t6N7pTHeXvp3rc3fswC8clq+Oc03UIbxR77sWwisKcPUAqdpY3r3bld7y9eW3LdMr8KsDmmbFCsDbXc4b1M3XsKTvfMgnbJTeJ0jzrdftFPvMsDza1+Or1mBt3aMQfSFclYoJ3WHB2VZiHV9Pm8Wv241f02gv9qFIqoWX5HLN0DE+azrMTHv+CqI0xE/GSnHIxQjTgu+dmKIyzSl7te5lGyrwdbrBNhokfj6PnpVe6otsRpBngb9ND3b1pB/gzsmCOyiVdOrBJgmIJMuI5XXLBBEqM4BrdXpSk5aGOlOJj9saY7nRAnSvUxaGO2jGXm/rcNQZxWmaSFmVpEIYwuGucq9NrjSZbCsttNxaf7ZaExpArO2R8spCmMCIWSTpqeZwG5D8349L+0mmkctfuZYK9J7Hd3Hc/L9FpslaIUkTInoJhZsC8GYmK3JoA7rjBO+dGH5yGzc2QNMCncUNuE7XORwtnqWKai0QeAmXMtmRr7fVLDqvZZutZhQCbBFIt3K2G7FfBijztMmaLYMLS7fxxRbQ1QQANUZXRWxy2psQhWcWHkd8zxQI2ye6+ybNU1ZcdHEGZezyZZi1Kq6TuRr2c3PnDjzKwRXxtgpjs6TwnIkhgmeaQ21klpDSWR1BhH4KYy/GxgPevysIBO2k7GFocaqAO6TaXXhn9uj6HblbWqMVE6qFhmi4kXDdM7GZezCZaoF6jwdg+NnBT+t6dcWibzfkO+12AysM7JaC1+PlOXI8GVP/19n9F+uK4Sy25B2DWtT5bWUesdmjL4igMxqDGVVTLOxc+1GcaIP6AMvfsUVt84TKCUk8L7WET+p4FLznS66sqjgwK2mwjFqpo8fa6f8bmD96yXrX57iK8d2M2kvo1YXwTQhZedcx9azbeJd16ct36ofvi31VvEJXVjSIPqgHI/48YjmiVg7+U6Dv99VyDOLnOYmz5MGVoVyODI86RlfDKhLNe01WwLoBnUhtqruJjW/qX2OLQGGqJV85eTbmbLfKvopk2ShmZEvVSFBlAjvSynLMVgWYjnB5v7yoL16efhUpPyKcieLmHS9A7vaWmxSaqEi30AszMLj4nvWVBeyD+PKSyHMjRnotlm613kM8vAyVU9duI3FZC7Fm/qu7ebNrhVFXe5dNJ3r07kSWJBTgiTSvTbSXoLOiovw4l56jxwjvwGSGrq0l+fdo/kOgxp/2FYYvGo+poKnc+3Fm5vHeMNvLyWqcRKqLqdkgi6R7ze0j2Zjvm1najmNoA/3Mfvo/xawsGx3093mYfdx7MwezMUy8KHUtOfUQvAtDSXX3TCkydUsG9YlmAufgd1pniun/yU4itFPc4z6F7nu0DYfprvhatN+t9M2uckRY8gHv/B/2yo63w5MclEopzhQk1BSDMOo4Wzds0hPrLVfmnjMGEc5De2/Dhr2bT4eWNu473GHmf3AdnImhIZAm8DUFAv+Svz4G2g+puqu6Wug6leepvYrOvbRbrWfp6RfKPHzEL9Ka3+W01flM9/nt275hbDBmhhFHJQ2btVcDGFyPOz1OPG7cJ6Lc8/vzHV+0O101Cj9Qu4/i9E/S0N6rOcnR/mrf/7ewYO/e7rsF+tlXsdZdM1XIf/3vGg6s/r9ClMwhn5vGIYDWYGHLCfcC3HmKwVPYj08jtXwNJ51h1989vmpAP42/iEtn/xjN/+gzDjsd0uxxXx/Vtld/4Fxk67y0K+HsizDMidOT/8nVv3hF+tPf/rpqGnQuQb/4996vnnb4T624ub/H483Xf8H5mHnkdQYCeYAAAAASUVORK5CYII=", "TextLabel": "data:image/png;base64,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", "StarterPack": "data:image/png;base64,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", "StarterPlayer": "data:image/png;base64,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", "Teams": "data:image/png;base64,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", "SoundService": "data:image/png;base64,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", "TextChatService": "data:image/png;base64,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"};
const $=(s,r)=>(r||document).querySelector(s),$$=(s,r)=>[...(r||document).querySelectorAll(s)];
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const LS='hka_rbx';
const SVC=['Workspace','Players','Lighting','MaterialService','ReplicatedFirst','ReplicatedStorage','ServerScriptService','ServerStorage','StarterGui','StarterPack','StarterPlayer','Teams','SoundService','TextChatService'];
let seq=0;const nid=()=>'n'+Date.now().toString(36)+(seq++).toString(36);
const mkSvc=()=>SVC.map(n=>({id:nid(),cls:n,name:n,x:n==='StarterPlayer',kids:n==='StarterPlayer'?[{id:nid(),cls:'StarterPlayerScripts',name:'StarterPlayerScripts',x:true,kids:[]},{id:nid(),cls:'StarterCharacterScripts',name:'StarterCharacterScripts',kids:[]}]:[]}));
const FIXED=new Set([...SVC,'StarterPlayerScripts','StarterCharacterScripts']);
const SCR=new Set(['Script','LocalScript','ModuleScript']);
const DEF={Script:'print("Hello world!")',LocalScript:'print("Hello world!")',ModuleScript:'local module = {}\n\nreturn module'};
let P=null;
function load(){try{const j=JSON.parse(localStorage.getItem(LS)||'null');if(j&&Array.isArray(j.tree)){P=j;P.open=P.open||[];fixSvc();return}}catch(e){}P={name:'Proyek Roblox',tree:mkSvc(),open:[],cur:null,sel:null,started:false}}
let svT=0;const save=()=>{pvDirty=true;dirty=true;clearTimeout(svT);svT=setTimeout(()=>{try{localStorage.setItem(LS,JSON.stringify(P))}catch(e){}},350)};
function walk(list,fn,par){for(const n of list){if(fn(n,par)===false)return false;if(n.kids&&walk(n.kids,fn,n)===false)return false}}
const find=id=>{let r=null;walk(P.tree,(n,p)=>{if(n.id===id){r={n,p};return false}});return r};
const pathOf=id=>{const a=[];(function f(list,acc){for(const n of list){if(n.id===id){a.push(...acc,n.name);return true}if(f(n.kids||[],[...acc,n.name]))return true}return false})(P.tree,[]);return a.join('.')};
const svcNode=cls=>P.tree.find(n=>n.cls===cls);
const defHome=cls=>cls==='Script'?svcNode('ServerScriptService'):cls==='LocalScript'?svcNode('StarterPlayer').kids[0]:(PARTISH.has(cls)||cls==='Model')?svcNode('Workspace'):cls==='ScreenGui'?svcNode('StarterGui'):svcNode('ReplicatedStorage');
const PARTISH=new Set(['Part','SpawnLocation','WedgePart','CornerWedgePart']);
const ALIAS={StarterPlayerScripts:'StarterPlayer',StarterCharacterScripts:'StarterPlayer',Configuration:'Folder',Frame:'ScreenGui',BillboardGui:'ScreenGui',SurfaceGui:'ScreenGui',ImageLabel:'ImageButton',TextBox:'TextLabel',Sound:'SoundService',PointLight:'Lighting',SpotLight:'Lighting',SurfaceLight:'Lighting',Sky:'Lighting',Atmosphere:'Lighting',BloomEffect:'Lighting',ColorCorrectionEffect:'Lighting',Tool:'StarterPack',Humanoid:'Players'};
const CUBE='<svg class="ri" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M8 1.5l5.5 3v7L8 14.5l-5.5-3v-7z" fill="#4aa3ff"/><path d="M8 8L2.5 4.5 8 1.5l5.5 3z" fill="#9bd0ff"/><path d="M8 8v6.5l-5.5-3v-7z" fill="#2878d6"/></svg>';
const ico=cls=>{const k=ICON[cls]?cls:ALIAS[cls];return k&&ICON[k]?'<img class="ri" src="'+ICON[k]+'" alt="" width="16" height="16" draggable="false">':CUBE};
const SV=(p,z)=>'<svg viewBox="0 0 16 16" width="'+(z||16)+'" height="'+(z||16)+'" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+p+'</svg>';
const IC={plus:SV('<path d="M8 3v10M3 8h10"/>'),copy:SV('<rect x="5.5" y="5.5" width="8" height="8" rx="1.5"/><path d="M10.5 3.5v-.5a1 1 0 0 0-1-1h-6a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h.5"/>'),paste:SV('<path d="M5.5 3.5h-1a1 1 0 0 0-1 1v8a1 1 0 0 0 1 1h7a1 1 0 0 0 1-1v-8a1 1 0 0 0-1-1h-1"/><rect x="5.5" y="2" width="5" height="3" rx="1"/>'),dup:SV('<rect x="2.5" y="2.5" width="11" height="11" rx="2"/><path d="M8 5.5v5M5.5 8h5"/>'),edit:SV('<path d="M3 13l1-3.5 7-7 2.5 2.5-7 7z"/>'),trash:SV('<path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5"/>'),move:SV('<path d="M8 2v12M2 8h12M8 2L6 4M8 2l2 2M8 14l-2-2M8 14l2-2M2 8l2-2M2 8l2 2M14 8l-2-2M14 8l-2 2"/>'),power:SV('<path d="M8 2v6M4.6 4.6a5 5 0 1 0 6.8 0"/>'),
 back:SV('<path d="M10 3L5 8l5 5"/>',22),play:SV('<path d="M5 3l8 5-8 5z" fill="currentColor"/>',22),stop:SV('<rect x="3.5" y="3.5" width="9" height="9" rx="1.5" fill="currentColor"/>',22),tpl:SV('<rect x="2.5" y="2.5" width="11" height="11" rx="1.5"/><path d="M2.5 6.5h11M6.5 6.5v7"/>',22),imp:SV('<path d="M8 2.5v7M5 7l3 3 3-3M3 12.5h10"/>',22),exp:SV('<path d="M8 10V3M5 5.5l3-3 3 3M3 12.5h10"/>',22),nw:SV('<path d="M4 2.5h5l3 3v8H4z"/><path d="M9 2.5v3h3M8 8v3.5M6.25 9.75h3.5"/>',22)};
const ARROW='<svg viewBox="0 0 10 10"><path d="M3 1l4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';
function fixSvc(){const have=new Map(P.tree.filter(n=>SVC.includes(n.cls)).map(n=>[n.cls,n])),rest=P.tree.filter(n=>!SVC.includes(n.cls)),fresh=mkSvc();P.tree=[...SVC.map((c,k)=>have.get(c)||fresh[k]),...rest]}
const INS=[['Script',['Script','LocalScript','ModuleScript']],['Organisasi',['Folder','Model','Configuration']],['Part',['Part','SpawnLocation','WedgePart','CornerWedgePart']],
 ['Cahaya dan efek',['PointLight','SpotLight','SurfaceLight','ParticleEmitter','Fire','Smoke','Sparkles','Beam','Trail','Highlight','Sky','Atmosphere','BloomEffect','ColorCorrectionEffect']],
 ['GUI',['ScreenGui','Frame','TextLabel','TextButton','TextBox','ImageLabel','BillboardGui','SurfaceGui','UIListLayout','UICorner']],
 ['Nilai dan event',['StringValue','IntValue','NumberValue','BoolValue','ObjectValue','Color3Value','Vector3Value','CFrameValue','BindableEvent','BindableFunction','RemoteEvent','RemoteFunction']],
 ['Lainnya',['Tool','Sound','Decal','Texture','Attachment','WeldConstraint','ClickDetector','ProximityPrompt','ForceField','Humanoid','Camera']]];
const ALLCLS=new Set(INS.flatMap(g=>g[1]));
function partDef(cls){let c=0;walk(P.tree,x=>{if(PARTISH.has(x.cls))c++});return {pos:[(c%6)*6-15,0.5,Math.floor(c/6)*6],size:cls==='SpawnLocation'?[6,1,6]:[4,1,2],col:'#a3a2a5',tr:0,shape:'Block'}}

/* ---------- CSS ---------- */
const CSS=`
#rbx{position:fixed;inset:0;z-index:90;display:none;flex-direction:column;--bg:#1e1f22;--card:#28292d;--tray:#34353a;--hl:#3b3c42;--t1:#e8e8ea;--t2:#9c9ea6;--pr:#0d99ff;--er:#ff6b5e;background:var(--bg);color:var(--t1);font:13px/1.45 var(--ui,system-ui,sans-serif);--rb-line:var(--hl);--rb-mute:var(--t2);--rb-acc:var(--pr);--rb-tray:var(--tray);--rb-card:var(--card);--rb-er:var(--er);--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;padding-top:env(safe-area-inset-top,0);color-scheme:dark}
#rbx.on{display:flex}
#rbx[data-th=dark]{--k1:#c792ea;--k2:#82aaff;--k3:#c3e88d;--k4:#f78c6c;--k5:#6b7694;--k6:#ffcb6b;--k7:#89ddff}
#rbx[data-th=light]{--k1:#8a3fb5;--k2:#1d58c9;--k3:#2f7d32;--k4:#c0480f;--k5:#7a8294;--k6:#9a6700;--k7:#0b7285}
#rbx button{font:inherit;color:inherit}
.rbh{display:flex;align-items:center;gap:6px;padding:6px 8px;border-bottom:1px solid var(--rb-line);background:var(--rb-card);overflow-x:auto;flex:none}
.rbh h1{font-size:15px;margin:0 8px 0 2px;font-weight:650;white-space:nowrap}
.rbb{display:inline-flex;align-items:center;gap:6px;height:34px;padding:0 11px;border:1px solid var(--rb-line);background:var(--rb-card);border-radius:9px;cursor:pointer;white-space:nowrap;flex:none}
.rbb:hover{background:var(--rb-tray)}.rbb:active{transform:scale(.97)}.rbb:disabled{opacity:.45;cursor:default}
.rbb:focus-visible,.rbr:focus-visible,.rbt:focus-visible,.rbn button:focus-visible{outline:2px solid var(--rb-acc);outline-offset:1px}
.rbb.run{background:#1f9d55;border-color:#1f9d55;color:#fff;font-weight:600}.rbb.run.stop{background:#c8372d;border-color:#c8372d}
.rbsp{flex:1}
.rbm{position:relative;flex:1;min-height:0;display:grid;grid-template-columns:290px minmax(0,1fr);grid-template-rows:minmax(0,1fr) 200px;grid-template-areas:"ex mid" "ex out"}
#rbEx{grid-area:ex;border-right:1px solid var(--rb-line);display:flex;flex-direction:column;min-height:0;background:var(--rb-card)}
#rbMid{grid-area:mid;display:flex;flex-direction:column;min-width:0;min-height:0;position:relative}
#rbOut{grid-area:out;border-top:1px solid var(--rb-line);display:flex;flex-direction:column;min-height:0;background:var(--rb-card)}
.rbtool{display:flex;gap:4px;flex-wrap:wrap;padding:6px;border-bottom:1px solid var(--rb-line)}
.rbtool .rbb{height:30px;padding:0 9px;font-size:12.5px}
#rbTree{flex:1;overflow:auto;padding:4px 0}
.rbr{display:flex;align-items:center;gap:5px;height:30px;padding-right:8px;cursor:pointer;white-space:nowrap;border:0;background:none;width:100%;text-align:left}
.rbr:hover{background:var(--rb-tray)}.rbr[aria-selected=true]{background:color-mix(in srgb,var(--rb-acc) 16%,transparent)}
.rbr.off .nm,.rbr.off .ri{opacity:.45}
.rbr .ar{width:16px;flex:none;display:grid;place-items:center;color:var(--rb-mute)}.rbr .ar svg{width:10px;height:10px;transition:transform .12s}.rbr .ar.o svg{transform:rotate(90deg)}
.ri{flex:none;object-fit:contain}.rf{color:#d9a441}
.rbr .nm{overflow:hidden;text-overflow:ellipsis}.rbr input{flex:1;min-width:0;height:24px;font:inherit;padding:0 6px;border:1px solid var(--rb-acc);border-radius:6px;background:var(--rb-card);color:inherit}
.rbtabs{display:flex;align-items:center;gap:2px;border-bottom:1px solid var(--rb-line);background:var(--rb-card);overflow-x:auto;flex:none;padding:0 4px}
.rbt{display:inline-flex;align-items:center;gap:6px;height:34px;padding:0 10px;border:0;border-bottom:2px solid transparent;background:none;cursor:pointer;white-space:nowrap;flex:none;color:var(--rb-mute)}
.rbt[aria-selected=true]{color:var(--t1,inherit);border-bottom-color:var(--rb-acc)}.rbt .x{opacity:.55;padding:0 3px;border-radius:4px}.rbt .x:hover{opacity:1;background:var(--rb-tray)}
.rbpane{flex:1;min-height:0;position:relative;display:none}.rbpane.on{display:flex;flex-direction:column}
.rbe{flex:1;min-height:0;display:flex;font:13px/1.55 var(--mono);background:var(--rb-card)}
.rbe .gut{width:46px;flex:none;overflow:hidden;text-align:right;color:var(--rb-mute);padding:10px 8px 10px 0;border-right:1px solid var(--rb-line);user-select:none;position:relative}
.rbe .gut div{white-space:pre;transform:translateY(0)}.rbe .gut .bad{color:var(--rb-er);font-weight:700}
.rbe .stk{flex:1;position:relative;min-width:0;overflow:hidden}
.rbe pre,.rbe textarea{margin:0;padding:10px 12px;border:0;font:inherit;tab-size:4;white-space:pre;letter-spacing:0;position:absolute;inset:0}
.rbe pre{pointer-events:none;overflow:visible;color:var(--t1,inherit);width:max-content;min-width:100%;height:max-content;min-height:100%;inset:auto;top:0;left:0}
.rbe textarea{background:transparent;color:transparent;caret-color:var(--t1,#000);resize:none;outline:0;overflow:auto;width:100%;height:100%}
.rbe textarea::selection{background:color-mix(in srgb,var(--rb-acc) 30%,transparent);color:transparent}
.k1{color:var(--k1)}.k2{color:var(--k2)}.k3{color:var(--k3)}.k4{color:var(--k4)}.k5{color:var(--k5);font-style:italic}.k6{color:var(--k6)}.k7{color:var(--k7)}
.rbst{flex:none;height:26px;padding:0 10px;display:flex;align-items:center;gap:10px;border-top:1px solid var(--rb-line);font-size:12px;color:var(--rb-mute);background:var(--rb-card);white-space:nowrap;overflow:hidden}
.rbst .er{color:var(--rb-er)}.rbst .ok{color:#1f9d55}
.rbempty{margin:auto;max-width:360px;text-align:center;color:var(--rb-mute);padding:20px}
#rbVp{position:absolute;inset:0;width:100%;height:100%;touch-action:none;outline:0;cursor:grab;display:block}
.rbvh{position:absolute;left:10px;right:10px;bottom:10px;display:flex;gap:8px;align-items:center;justify-content:space-between;pointer-events:none;font-size:12px}
.rbvh span{background:color-mix(in srgb,var(--rb-card) 88%,transparent);padding:4px 9px;border-radius:8px;border:1px solid var(--rb-line);pointer-events:auto}
.rbvh .rbb{pointer-events:auto;height:28px;font-size:12px}
.rbo{flex:1;overflow:auto;padding:4px 0;font:12.5px/1.5 var(--mono)}
.rbo div{display:flex;gap:10px;padding:1px 10px;white-space:pre-wrap;word-break:break-word}.rbo .tm{color:var(--rb-mute);flex:none}.rbo .tx{flex:1}
.rbo .w{color:#b7791f;background:color-mix(in srgb,#e8a317 9%,transparent)}.rbo .e{color:var(--rb-er);background:color-mix(in srgb,var(--rb-er) 8%,transparent)}.rbo .s{color:var(--rb-mute)}
.rbo a{color:var(--rb-acc);cursor:pointer;flex:none;text-decoration:underline;text-underline-offset:2px}
.rbn{display:none}
.rbs{position:absolute;inset:0;z-index:5;background:var(--bg,var(--rb-card));overflow:auto;padding:24px 18px 40px}
.rbs h2{font-size:21px;margin:0 0 4px;font-weight:680;letter-spacing:-.01em}.rbs p{margin:0 0 16px;color:var(--rb-mute);max-width:620px}
.rbcards{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;max-width:760px;margin-bottom:22px}
.rbcard{display:flex;flex-direction:column;align-items:flex-start;gap:10px;padding:14px;border:1px solid var(--rb-line);border-radius:14px;background:var(--rb-card);cursor:pointer;text-align:left}
.rbcard:hover{border-color:var(--rb-acc)}.rbcard img{width:52px;height:52px;object-fit:contain}.rbcard b{font-size:15px}.rbcard small{color:var(--rb-mute);font-size:12.5px}
.rbs h3{font-size:13px;margin:0 0 8px;color:var(--rb-mute);font-weight:600}
.rbrow{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:24px}
.rbs ul{margin:0;padding-left:18px;max-width:660px;color:var(--rb-mute)}.rbs li{margin:3px 0}
.rbmenu{position:fixed;z-index:95;min-width:200px;max-width:min(92vw,360px);max-height:60vh;overflow:auto;background:var(--rb-card);border:1px solid var(--rb-line);border-radius:12px;box-shadow:0 12px 32px -12px rgba(0,0,0,.35);padding:5px}
.rbmenu button{display:flex;align-items:center;gap:9px;width:100%;height:34px;padding:0 10px;border:0;background:none;border-radius:8px;cursor:pointer;text-align:left;white-space:nowrap}.rbmenu button:hover{background:var(--rb-tray)}
.rbmenu small{color:var(--rb-mute);font-size:11.5px;overflow:hidden;text-overflow:ellipsis}
/* Studio look */
.rbh{gap:2px;padding:4px 8px;background:#18191b}
.rbh h1{font-size:13px;margin:0 10px 0 4px;color:var(--rb-mute);font-weight:600}
.rbh .rbb{flex-direction:column;justify-content:center;gap:1px;height:54px;min-width:58px;padding:4px 8px;font-size:11px;border-color:transparent;background:transparent;border-radius:6px}
.rbh .rbb:hover{background:var(--rb-tray)}
.rbh .rbb.run{background:transparent;color:#3ddc6c;font-weight:600}.rbh .rbb.run.stop{background:transparent;color:#ff6b5e}
.rbdv{width:1px;align-self:stretch;margin:6px 4px;background:var(--rb-line);flex:none}
.rbph{display:flex;align-items:center;gap:8px;padding:6px 10px;background:var(--rb-tray);border-bottom:1px solid var(--rb-line);font-size:12px;font-weight:600;flex:none}.rbph span{color:var(--rb-mute);font-weight:400}
.rbtool{gap:2px;padding:4px 6px;align-items:center}
.rbi{display:grid;place-items:center;width:30px;height:28px;border:1px solid transparent;background:transparent;border-radius:6px;color:inherit;cursor:pointer;flex:none}.rbi:hover{background:var(--rb-tray)}.rbi:active{transform:scale(.95)}.rbi:disabled{opacity:.3;cursor:default}.rbi svg{width:16px;height:16px}
.rbi.add{width:auto;padding:0 9px 0 6px;gap:4px;grid-auto-flow:column;background:var(--rb-acc);color:#fff;font-weight:600}.rbi.add:hover{filter:brightness(1.1);background:var(--rb-acc)}
.rbtool i{width:1px;height:18px;background:var(--rb-line);margin:0 3px;flex:none}
.rbr{height:28px;user-select:none;-webkit-user-select:none;outline:0}.rbr .nm{flex:0 1 auto}.rbr .ri{width:16px;height:16px;image-rendering:auto}
.rbr .pl{margin-left:auto;width:22px;height:22px;display:grid;place-items:center;border-radius:5px;opacity:0;color:var(--rb-mute);flex:none}.rbr .pl svg{width:14px;height:14px}
.rbr:hover .pl,.rbr[aria-selected=true] .pl{opacity:1}.rbr .pl:hover{background:var(--rb-line);color:var(--t1)}
.rbr.dr{outline:1px dashed var(--rb-acc);outline-offset:-1px;background:color-mix(in srgb,var(--rb-acc) 14%,transparent)}
@media(hover:none){.rbr .pl{opacity:.55}}
#rbTree:focus-visible{outline:1px solid var(--rb-acc);outline-offset:-1px}
#rbProp{flex:none;max-height:46%;overflow:auto;border-top:1px solid var(--rb-line);background:var(--rb-card)}
.rbpg{display:grid;grid-template-columns:70px minmax(0,1fr);gap:5px 8px;padding:8px 10px;align-items:center;font-size:12px}.rbpg>label{color:var(--rb-mute)}
.rbpg>div{min-width:0}.rbpg input,.rbpg select{box-sizing:border-box;height:26px;width:100%;min-width:0;background:var(--rb-card);border:1px solid var(--rb-line);color:inherit;border-radius:4px;padding:0 6px;font:inherit}
.rbpg input:focus,.rbpg select:focus{outline:1px solid var(--rb-acc);border-color:var(--rb-acc)}.rbpg input[type=color]{padding:1px 2px;cursor:pointer}
.rbpg .v3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px}.rbpe{padding:10px;color:var(--rb-mute);font-size:12px}
.rbmenu hr{border:0;border-top:1px solid var(--rb-line);margin:4px 2px}.rbmenu .mh{display:block;padding:5px 10px 3px;color:var(--rb-mute);font-size:11px;text-transform:uppercase;letter-spacing:.04em}.rbmenu.flt .mh{display:none}
.rbmenu button[hidden]{display:none}.rbmenu button:disabled{opacity:.38;cursor:default}.rbmenu button:disabled:hover{background:none}.rbmenu button.dg{color:var(--rb-er)}.rbmenu button svg,.rbmenu button img{width:16px;height:16px;flex:none}
.rbmenu .mf{display:block;width:calc(100% - 8px);margin:2px 4px 4px;height:30px;padding:0 9px;border:1px solid var(--rb-line);border-radius:7px;background:var(--rb-tray);color:inherit;font:inherit}.rbmenu .mf:focus{outline:1px solid var(--rb-acc)}
.rbmenu{--rb-card:#2b2c31;--rb-line:#3b3c42;--rb-mute:#9c9ea6;--rb-tray:#3a3b41;--rb-acc:#0d99ff;--rb-er:#ff6b5e;background:#2b2c31;color:#e8e8ea;font:13px/1.4 system-ui,sans-serif;color-scheme:dark}
.rbs{left:290px;bottom:200px}
.rbvh .rbsp{flex:1}
.rbpad{position:absolute;bottom:50px;display:grid;gap:4px;touch-action:none;pointer-events:none;z-index:2}
.rbpad.l{left:10px;grid-template-columns:repeat(3,40px);grid-template-rows:repeat(2,40px)}.rbpad.r{right:10px;grid-template-columns:40px;grid-template-rows:repeat(2,40px)}
.rbpad button{pointer-events:auto;border:1px solid var(--rb-line);background:color-mix(in srgb,var(--rb-card) 80%,transparent);color:var(--t1);border-radius:10px;font-size:14px;touch-action:none;user-select:none;-webkit-user-select:none;cursor:pointer}.rbpad button:active{background:var(--rb-acc)}
@media(hover:hover) and (pointer:fine){.rbpad{display:none}}
@media(max-width:899px){
 .rbm{grid-template-columns:100%;grid-template-rows:minmax(0,1fr) 54px;grid-template-areas:"mid" "nav"}
 #rbEx,#rbOut{grid-area:mid;display:none;border:0}#rbMid{grid-area:mid;display:none}
 #rbx[data-v=ex] #rbEx,#rbx[data-v=out] #rbOut,#rbx[data-v=ed] #rbMid,#rbx[data-v=vp] #rbMid{display:flex}
 .rbs{left:0;bottom:calc(54px + env(safe-area-inset-bottom,0px))}
 .rbn{display:flex;grid-area:nav;border-top:1px solid var(--rb-line);background:var(--rb-card);padding-bottom:env(safe-area-inset-bottom,0)}
 .rbn button{flex:1;border:0;background:none;color:var(--rb-mute);cursor:pointer;font-size:12px}.rbn button[aria-current=true]{color:var(--rb-acc);font-weight:650}
 .rbm{grid-template-rows:minmax(0,1fr) calc(54px + env(safe-area-inset-bottom,0px))}
 #rbMid .rbtabs .seg{display:none}
 #rbx[data-v=ed] #rbPvp,#rbx[data-v=vp] #rbPed{display:none!important}
}
@media(min-width:900px){#rbx .rbtabs .seg.m{display:none}}
@media(prefers-reduced-motion:reduce){#rbx *{transition:none!important}}
`;

/* ---------- state UI ---------- */
let root,R=null,raf=0,view='ex',mid='ed',dirty=true,outLines=[],menuEl=null,chkT=0,PV=null,pvDirty=true,CLIP=null,showGrid=true,lastCtx=0,free=false,lastT=0;const held=new Set();
function build(){
 if(root)return;
 const st=document.createElement('style');st.id='rbxCss';st.textContent=CSS;document.head.appendChild(st);
 root=document.createElement('div');root.id='rbx';root.setAttribute('role','dialog');root.setAttribute('aria-label','Roblox');root.dataset.v='ex';
 root.innerHTML=`
<div class="rbh">
 <button class="rbb" id="rbBack" aria-label="Kembali ke Hka">${IC.back}<span>Kembali</span></button>
 <i class="rbdv"></i>
 <button class="rbb run" id="rbRun"></button>
 <i class="rbdv"></i>
 <button class="rbb" id="rbTpl">${IC.tpl}<span>Template</span></button>
 <button class="rbb" id="rbImp">${IC.imp}<span>Impor</span></button>
 <button class="rbb" id="rbExp">${IC.exp}<span>Ekspor</span></button>
 <input type="file" id="rbFile" multiple accept=".rbxlx,.rbxmx,.xml,.lua,.luau,.txt,.json" hidden>
 <span class="rbsp"></span>
 <h1>Roblox</h1>
 <button class="rbb" id="rbNew">${IC.nw}<span>Proyek baru</span></button>
</div>
<div class="rbm">
 <aside id="rbEx" aria-label="Explorer"><div class="rbph"><b>Explorer</b></div><div class="rbtool" id="rbTool"></div><div id="rbTree" role="tree" tabindex="0"></div><div id="rbProp"></div></aside>
 <section id="rbMid">
  <div class="rbtabs" id="rbTabs"></div>
  <div class="rbpane on" id="rbPed"><div class="rbe" id="rbE"><div class="gut" id="rbG"></div><div class="stk"><pre id="rbHl" aria-hidden="true"></pre><textarea id="rbTa" spellcheck="false" autocapitalize="off" autocomplete="off" wrap="off" aria-label="Kode Luau"></textarea></div></div><div class="rbst" id="rbSt"></div></div>
  <div class="rbpane" id="rbPvp"><canvas id="rbVp" tabindex="0" aria-label="Tampilan 3D simulasi"></canvas><div class="rbvh"><span id="rbVi"></span><i class="rbsp"></i><button class="rbb" id="rbFoc" title="Fokus ke objek terpilih (F)">Fokus</button><button class="rbb" id="rbGrid" title="Tampilkan atau sembunyikan alas dan grid">Grid</button><button class="rbb" id="rbCam">Reset kamera</button></div><div class="rbpad l" id="rbPadL"><button data-k="KeyW" style="grid-area:1/2" aria-label="Maju">▲</button><button data-k="KeyA" style="grid-area:2/1" aria-label="Kiri">◀</button><button data-k="KeyS" style="grid-area:2/2" aria-label="Mundur">▼</button><button data-k="KeyD" style="grid-area:2/3" aria-label="Kanan">▶</button></div><div class="rbpad r" id="rbPadR"><button data-k="KeyE" aria-label="Naik">↑</button><button data-k="KeyQ" aria-label="Turun">↓</button></div></div>
 </section>
 <section id="rbOut" aria-label="Output"><div class="rbtool"><b style="padding:4px 6px">Output</b><span class="rbsp"></span><button class="rbb" id="rbClr">Bersihkan</button></div><div class="rbo" id="rbOo" role="log" aria-live="off"></div></section>
 <div class="rbs" id="rbStart" hidden></div>
 <nav class="rbn" id="rbNav"><button data-v="ex">Explorer</button><button data-v="ed">Editor</button><button data-v="vp">3D</button><button data-v="out">Output</button></nav>
</div>`;
 document.body.appendChild(root);
 bind();
}
function themeSet(){root.dataset.th='dark'}

/* ---------- explorer ---------- */
function rowsOf(list,d,out){for(const n of list){out.push([n,d]);if(n.x&&n.kids.length)rowsOf(n.kids,d+1,out)}return out}
function exRender(){
 const T=$('#rbTree'),rows=rowsOf(P.tree,0,[]);
 T.innerHTML=rows.map(([n,d])=>`<div class="rbr${n.dis?' off':''}" role="treeitem" draggable="${FIXED.has(n.cls)?'false':'true'}" data-id="${n.id}" aria-selected="${P.sel===n.id}" ${n.kids.length?`aria-expanded="${!!n.x}"`:''} style="padding-left:${6+d*16}px"><span class="ar${n.x?' o':''}" data-ar>${n.kids.length?ARROW:''}</span>${ico(n.cls)}<span class="nm">${esc(n.name)}</span><span class="pl" data-plus role="button" aria-label="Tambah atau aksi lain" title="Tambah / aksi">${IC.plus}</span></div>`).join('');
 toolRender();propRender()}
function toolRender(){
 const s=P.sel&&find(P.sel),n=s&&s.n,fx=n&&FIXED.has(n.cls);
 const b=(id,ic,t,dis)=>`<button class="rbi" id="${id}" title="${t}" aria-label="${t}"${dis?' disabled':''}>${ic}</button>`;
 $('#rbTool').innerHTML=`<button class="rbi add" id="rbAdd" title="Tambah objek">${IC.plus}<span>Tambah</span></button><i></i>`+b('rbCp',IC.copy,'Salin (Ctrl+C)',!n||fx)+b('rbPs',IC.paste,'Tempel (Ctrl+V)',!CLIP)+b('rbDup',IC.dup,'Duplikat (Ctrl+D)',!n||fx)+'<i></i>'+b('rbRn',IC.edit,'Ganti nama (F2)',!n||fx)+b('rbDel',IC.trash,'Hapus (Delete)',!n||fx)}
function openAnc(id){(function f(list,acc){for(const n of list){if(n.id===id){acc.forEach(a=>a.x=true);return true}if(f(n.kids||[],[...acc,n]))return true}return false})(P.tree,[])}
function select(id,openEd){P.sel=id;const f=find(id);if(f&&SCR.has(f.n.cls)&&openEd!==false){if(!P.open.includes(id))P.open.push(id);P.cur=id;edShow()}exRender();tabsRender();save()}
function addNode(parent,cls){
 const n={id:nid(),cls,name:cls,kids:[]};if(SCR.has(cls)){n.src=DEF[cls];if(cls==='Script')n.rc='Legacy'}
 if(PARTISH.has(cls))Object.assign(n,partDef(cls));
 parent.kids.push(n);parent.x=true;P.started=true;showStart(false);return n}
function doAdd(par,c){const t=par||defHome(c),n=addNode(t,c);openAnc(n.id);select(n.id,SCR.has(c));if(SCR.has(c))setView('ed');save()}
function insItems(par){return INS.flatMap(([g,l])=>[{head:g},...l.map(c=>({label:c,icon:ico(c),fn:()=>doAdd(par,c)}))])}
function addMenu(btn){const f=P.sel&&find(P.sel),par=f?f.n:null;menu(btn,insItems(par),par?('Tambah di '+par.name):'Tambah di lokasi bawaan',true)}
const pseudo=(x,y)=>({getBoundingClientRect:()=>({left:x,bottom:y})});
function rowMenu(id,x,y){
 const f=find(id);if(!f)return;P.sel=id;exRender();
 const anc=x==null?($(`.rbr[data-id="${id}"] [data-plus]`)||$('#rbTree')):pseudo(x,y),n=f.n,fx=FIXED.has(n.cls),isS=SCR.has(n.cls);
 const quick=['Script','LocalScript','ModuleScript','Folder','Model','Part'].map(c=>({label:c,icon:ico(c),fn:()=>doAdd(n,c)}));
 menu(anc,[{head:'Tambah di '+n.name},...quick,{label:'Semua objek…',icon:IC.plus,fn:()=>menu(anc,insItems(n),'Tambah di '+n.name,true)},{sep:1},
  {label:'Salin',icon:IC.copy,dis:fx,fn:()=>copyNode()},{label:'Potong',icon:IC.copy,dis:fx,fn:()=>copyNode(true)},{label:'Tempel',icon:IC.paste,dis:!CLIP,fn:pasteNode},{label:'Duplikat',icon:IC.dup,dis:fx,fn:dupSel},
  {label:'Ganti nama',icon:IC.edit,dis:fx,fn:()=>renameInline(id)},{label:'Pindah ke…',icon:IC.move,dis:fx,fn:()=>ctxMove(anc)},
  ...(isS?[{label:n.dis?'Aktifkan script':'Matikan script',icon:IC.power,fn:toggleDis}]:[]),
  {label:'Kelompokkan ke Folder',icon:ico('Folder'),dis:fx,fn:()=>groupNode('Folder')},{label:'Kelompokkan ke Model',icon:ico('Model'),dis:fx,fn:()=>groupNode('Model')},
  {sep:1},{label:'Hapus',icon:IC.trash,dis:fx,danger:1,fn:()=>delNode()}],null)}
function toggleDis(){const f=find(P.sel);if(f){f.n.dis=!f.n.dis;exRender();save()}}
function dupSel(){const f=find(P.sel);if(!f||FIXED.has(f.n.cls))return;const c=dupNode(f.n),a=f.p?f.p.kids:P.tree;a.splice(a.indexOf(f.n)+1,0,c);select(c.id,false);save()}
function copyNode(cut){const f=find(P.sel);if(!f||FIXED.has(f.n.cls))return;CLIP=dupNode(f.n);if(cut)delNode(true);else toolRender();out('Disalin: '+f.n.name,'s')}
const isBox=n=>FIXED.has(n.cls)||n.cls==='Folder'||n.cls==='Model';
function pasteNode(){
 if(!CLIP)return out('Clipboard kosong. Salin objek dulu.','w');
 const f=P.sel&&find(P.sel);let t;if(f)t=isBox(f.n)?f.n:(f.p||defHome(CLIP.cls));else t=defHome(CLIP.cls);
 const c=dupNode(CLIP);t.kids.push(c);t.x=true;openAnc(c.id);select(c.id,false);save()}
function groupNode(cls){const f=find(P.sel);if(!f||FIXED.has(f.n.cls))return;const a=f.p?f.p.kids:P.tree,g={id:nid(),cls,name:cls,kids:[f.n],x:true};a.splice(a.indexOf(f.n),1,g);select(g.id,false);save()}
function propRender(){
 const el=$('#rbProp');if(!el)return;const f=P.sel&&find(P.sel);
 if(!f){el.innerHTML='<div class="rbph"><b>Properti</b></div><div class="rbpe">Pilih objek di Explorer.</div>';return}
 const n=f.n,fx=FIXED.has(n.cls),row=(l,c)=>`<label>${l}</label><div>${c}</div>`,num=(k,v,st)=>`<input type="number" step="${st||0.5}" data-p="${k}" value="${v}">`,v3=(k,a)=>`<div class="v3">${num(k+'x',a[0])}${num(k+'y',a[1])}${num(k+'z',a[2])}</div>`;
 let h=`<div class="rbph"><b>Properti</b><span>${esc(n.cls)}</span></div><div class="rbpg">`+row('Nama',fx?esc(n.name):`<input data-p="name" value="${esc(n.name)}">`);
 if(PARTISH.has(n.cls)){const p=n.pos||[0,0.5,0],z=n.size||[4,1,2];
  h+=row('Posisi',v3('p',p))+row('Ukuran',v3('s',z))+row('Warna',`<input type="color" data-p="col" value="${n.col||'#a3a2a5'}">`)+row('Transparan',num('tr',n.tr||0,0.1));
  if(n.cls==='Part'||n.cls==='SpawnLocation')h+=row('Bentuk',`<select data-p="shape">${['Block','Ball','Cylinder'].map(x=>`<option${(n.shape||'Block')===x?' selected':''}>${x}</option>`).join('')}</select>`)}
 if(n.cls==='Script')h+=row('RunContext',`<select data-p="rc">${['Legacy','Server','Client'].map(x=>`<option${(n.rc||'Legacy')===x?' selected':''}>${x}</option>`).join('')}</select>`);
 el.innerHTML=h+'</div>'}
function propSet(e){
 const i=e.target.closest('[data-p]'),f=P.sel&&find(P.sel);if(!i||!f)return;const n=f.n,k=i.dataset.p,v=i.value;
 if(k==='name'){const t=v.trim().replace(/[\\/:*?"<>|]/g,'');if(t)n.name=t;exRender();tabsRender()}
 else if(k==='col')n.col=v;else if(k==='shape')n.shape=v;else if(k==='rc')n.rc=v;
 else if(k==='tr')n.tr=Math.min(1,Math.max(0,+v||0));
 else{const a=k[0]==='p'?'pos':'size',j='xyz'.indexOf(k[1]);n[a]=(n[a]||(a==='pos'?[0,0.5,0]:[4,1,2])).slice();n[a][j]=a==='size'?Math.max(0.05,+v||0.05):(+v||0)}
 save()}
function menu(anchor,items,title,filter){
 closeMenu();const m=document.createElement('div');m.className='rbmenu';m.setAttribute('role','menu');
 const bt=(it,i)=>it.head?`<small class="mh">${esc(it.head)}</small>`:it.sep?'<hr>':`<button role="menuitem" data-i="${i}" data-l="${esc(it.label.toLowerCase())}"${it.dis?' disabled':''}${it.danger?' class="dg"':''}>${it.icon||''}<span>${esc(it.label)}</span>${it.sub?`<small>${esc(it.sub)}</small>`:''}</button>`;
 m.innerHTML=(title?`<small class="mh" style="display:block">${esc(title)}</small>`:'')+(filter?'<input class="mf" placeholder="Cari objek…" aria-label="Cari objek">':'')+items.map(bt).join('');
 document.body.appendChild(m);const r=anchor.getBoundingClientRect();const mw=m.offsetWidth,mh=m.offsetHeight;
 m.style.left=Math.max(6,Math.min(r.left,innerWidth-mw-6))+'px';m.style.top=Math.max(6,Math.min(r.bottom+4,innerHeight-mh-6))+'px';
 m.onclick=e=>{const b=e.target.closest('button');if(!b||b.disabled)return;const it=items[+b.dataset.i];closeMenu();it.fn()};
 const mf=$('.mf',m);if(mf){mf.oninput=()=>{const q=mf.value.trim().toLowerCase();m.classList.toggle('flt',!!q);$$('button',m).forEach(b=>{b.hidden=!!q&&!b.dataset.l.includes(q)})};if(matchMedia('(hover:hover)').matches)mf.focus()}
 menuEl=m;setTimeout(()=>document.addEventListener('pointerdown',outside,true),0)}
function outside(e){if(menuEl&&!menuEl.contains(e.target))closeMenu()}
function closeMenu(){if(menuEl){menuEl.remove();menuEl=null}document.removeEventListener('pointerdown',outside,true)}
function renameInline(id){
 const row=$(`.rbr[data-id="${id}"]`);if(!row)return;const f=find(id);const nm=$('.nm',row);
 const inp=document.createElement('input');inp.value=f.n.name;nm.replaceWith(inp);inp.focus();inp.select();
 let done=false;const fin=ok=>{if(done)return;done=true;if(ok){const v=inp.value.trim().replace(/[\\/:*?"<>|]/g,'');if(v)f.n.name=v}exRender();tabsRender();save()};
 inp.onkeydown=e=>{if(e.key==='Enter')fin(true);else if(e.key==='Escape')fin(false);e.stopPropagation()};inp.onblur=()=>fin(true);inp.onclick=e=>e.stopPropagation()}
function dupNode(n){const c=JSON.parse(JSON.stringify(n));(function r(x){x.id=nid();(x.kids||[]).forEach(r)})(c);return c}
function inside(a,b){let ok=false;walk([a],x=>{if(x.id===b){ok=true;return false}});return ok}
function ctxMove(btn){
 const f=find(P.sel);if(!f)return;const items=[];
 walk(P.tree,n=>{if(n.cls==='Script'||n.cls==='LocalScript'||n.cls==='ModuleScript'||n.cls==='Folder'||n.cls==='Model'||FIXED.has(n.cls)){if(!inside(f.n,n.id))items.push({label:n.name,sub:pathOf(n.id),icon:ico(n.cls),fn:()=>{const src=f.p?f.p.kids:P.tree;src.splice(src.indexOf(f.n),1);n.kids.push(f.n);n.x=true;exRender();save()}})}});
 menu(btn,items,'Pindahkan "'+f.n.name+'" ke')}
function delNode(silent){const f=find(P.sel);if(!f||FIXED.has(f.n.cls))return;
 const sub=[];walk([f.n],n=>{sub.push(n.id)});if(f.n.kids.length&&!silent&&!confirm('Hapus "'+f.n.name+'" beserta '+(sub.length-1)+' isi di dalamnya?'))return;
 (f.p?f.p.kids:P.tree).splice((f.p?f.p.kids:P.tree).indexOf(f.n),1);P.open=P.open.filter(i=>!sub.includes(i));if(sub.includes(P.cur))P.cur=P.open[P.open.length-1]||null;P.sel=null;
 exRender();tabsRender();edShow();save()}

/* ---------- editor ---------- */
const KW=new Set('and break do else elseif end for function if in local not or repeat return then until while continue export type'.split(' '));
const CONST=new Set(['true','false','nil']);
const GLOB=new Set('game workspace script Instance Vector3 Vector2 CFrame Color3 BrickColor Enum UDim2 UDim TweenInfo Random RaycastParams task math string table os bit32 utf8 coroutine print warn error assert pcall xpcall select type typeof tostring tonumber ipairs pairs next require wait delay spawn tick time shared setmetatable getmetatable rawget rawset rawequal unpack self _G'.split(' '));
const TOK=/(--\[(=*)\[[\s\S]*?\]\2\]|--[^\n]*)|(\[(=*)\[[\s\S]*?\]\4\]|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?|`(?:\\.|[^`\\])*`?)|(\b0[xX][0-9a-fA-F_]+\b|\b\d[\d_]*\.?\d*(?:[eE][+-]?\d+)?\b)|([A-Za-z_]\w*)|([\s\S])/g;
function hl(src){
 let o='',m;TOK.lastIndex=0;
 while((m=TOK.exec(src))){
  if(m[1])o+='<span class="k5">'+esc(m[1])+'</span>';
  else if(m[3])o+='<span class="k3">'+esc(m[3])+'</span>';
  else if(m[5])o+='<span class="k4">'+esc(m[5])+'</span>';
  else if(m[6]){const w=m[6];const nx=src[TOK.lastIndex];
   if(KW.has(w))o+='<span class="k1">'+w+'</span>';
   else if(CONST.has(w))o+='<span class="k4">'+w+'</span>';
   else if(GLOB.has(w))o+='<span class="k6">'+w+'</span>';
   else if(nx==='('||nx==='"'||nx==="'")o+='<span class="k2">'+w+'</span>';
   else o+=w}
  else o+=esc(m[7]==='\n'?'\n':m[7])}
 return o+'\n'}
function curNode(){const f=P.cur&&find(P.cur);return f&&SCR.has(f.n.cls)?f.n:null}
let badLine=0;
function edDraw(){const n=curNode(),ta=$('#rbTa');if(!n)return;const s=ta.value;$('#rbHl').innerHTML=hl(s);
 const lines=s.split('\n').length;$('#rbG').innerHTML=Array.from({length:lines},(_,i)=>`<div${i+1===badLine?' class="bad"':''}>${i+1}</div>`).join('');edScroll()}
function edScroll(){const ta=$('#rbTa');$('#rbHl').style.transform=`translate(${-ta.scrollLeft}px,${-ta.scrollTop}px)`;const g=$('#rbG');if(g.firstChild)g.firstChild.style.marginTop=(-ta.scrollTop)+'px'}
function edShow(){
 const n=curNode(),ta=$('#rbTa'),has=!!n;
 $('#rbE').style.display=has?'':'none';
 let em=$('#rbEm');if(!has){if(!em){em=document.createElement('div');em.id='rbEm';em.className='rbempty';$('#rbPed').insertBefore(em,$('#rbSt'))}em.innerHTML='<b>Belum ada script terbuka.</b><br>Pilih script di Explorer, atau tambah dengan tombol Tambah.'}else if(em)em.remove();
 if(has){if(ta.dataset.id!==n.id){ta.value=n.src||'';ta.dataset.id=n.id;badLine=0}edDraw();check()}else{ta.dataset.id='';$('#rbSt').innerHTML=''}}
function check(){
 const n=curNode();if(!n)return;badLine=0;const st=$('#rbSt');
 try{HkaLuau.parse(n.src||'',pathOf(n.id));st.innerHTML='<span class="ok">Sintaks OK</span><span>'+esc(n.cls)+(n.cls==='Script'?' · '+(n.rc==='Client'?'RunContext Client':n.rc==='Server'?'RunContext Server':'Legacy'):'')+'</span><span>'+esc(pathOf(n.id))+'</span>'}
 catch(e){const m=String(e.value||e.message),ln=+(m.match(/:(\d+):/)||[])[1]||0;badLine=ln;st.innerHTML='<span class="er">'+esc(m.replace(/^.*?:\d+: /,'Baris '+ln+': '))+'</span>'}
 edDraw()}
function tabsRender(){
 const T=$('#rbTabs');
 const t=P.open.map(id=>{const f=find(id);if(!f)return '';return `<button class="rbt" role="tab" data-id="${id}" aria-selected="${P.cur===id}">${ico(f.n.cls)}<span>${esc(f.n.name)}</span><span class="x" data-x aria-label="Tutup tab" role="button">×</span></button>`}).join('');
 const sg=`<span class="rbsp"></span><button class="rbt seg" id="rbSEd" aria-selected="${mid==='ed'}">Editor</button><button class="rbt seg" id="rbSVp" aria-selected="${mid==='vp'}">Tampilan 3D</button>`;
 T.innerHTML=t+sg;P.open=P.open.filter(id=>find(id))}
function setMid(m){mid=m;$('#rbPed').classList.toggle('on',m==='ed');$('#rbPvp').classList.toggle('on',m==='vp');tabsRender();if(m==='vp'){dirty=true;vpResize()}}
function setView(v){view=v;root.dataset.v=v;$$('#rbNav button').forEach(b=>b.setAttribute('aria-current',b.dataset.v===v));if(v==='ed'||v==='vp')setMid(v);if(v==='vp'){dirty=true;requestAnimationFrame(vpResize)}}

/* ---------- output ---------- */
const tmf=()=>{const d=new Date(),p=(n,l)=>String(n).padStart(l||2,'0');return p(d.getHours())+':'+p(d.getMinutes())+':'+p(d.getSeconds())+'.'+p(d.getMilliseconds(),3)};
function out(text,kind,src){
 const o=$('#rbOo');if(!o)return;const near=o.scrollHeight-o.scrollTop-o.clientHeight<40;
 const d=document.createElement('div');if(kind)d.className=kind;
 let link='';const m=!src&&kind==='e'&&String(text).match(/^([\w.]+):(\d+):/);if(m)src=m[1]+':'+m[2];
 if(src&&/^[\w. ]+:\d+$/.test(src))link=`<a data-src="${esc(src)}">${esc(src)}</a>`;
 d.innerHTML=`<span class="tm">${tmf()}</span><span class="tx">${esc(text)}</span>${link}`;o.appendChild(d);
 if(o.childElementCount>600)o.firstChild.remove();if(near)o.scrollTop=o.scrollHeight}
function jump(src){const [path,ln]=src.split(':');let hit=null;walk(P.tree,n=>{if(SCR.has(n.cls)&&pathOf(n.id)===path){hit=n;return false}});if(!hit)return;P.sel=hit.id;openAnc(hit.id);if(!P.open.includes(hit.id))P.open.push(hit.id);P.cur=hit.id;exRender();tabsRender();setView('ed');edShow();
 const ta=$('#rbTa');const lines=ta.value.split('\n');let pos=0;for(let i=0;i<Math.min(+ln-1,lines.length);i++)pos+=lines[i].length+1;ta.focus();ta.setSelectionRange(pos,pos+(lines[+ln-1]||'').length);ta.scrollTop=Math.max(0,(+ln-4)*20.15);edScroll()}

/* ---------- jalankan ---------- */
function toTree(list){return list.map(n=>({id:n.id,cls:n.cls,name:n.name,src:n.src,dis:n.dis,rc:n.rc,pos:n.pos,size:n.size,col:n.col,tr:n.tr,shape:n.shape,kids:toTree(n.kids||[])}))}
function runBtn(){const b=$('#rbRun');b.classList.toggle('stop',!!R);b.innerHTML=(R?IC.stop:IC.play)+'<span>'+(R?'Hentikan':'Jalankan')+'</span>'}
function run(){
 if(R){stop();return}
 if(!window.HkaRbx){out('Mesin Roblox belum termuat. Muat ulang halaman.','e');return}
 P.started=true;showStart(false);
 R=HkaRbx.create({print:(t,k,T)=>out(t,k==='warn'?'w':'',T&&T.chunk&&T.line?T.chunk+':'+T.line:''),error:(e,th)=>out(HkaLuau.tostr(e),'e')});
 out('Simulasi dimulai','s');
 try{R.build(toTree(P.tree));R.start()}catch(e){out('Gagal memulai: '+(e.value||e.message),'e');R=null}
 runBtn();free=false;setView('vp');dirty=true;loop()}
function stop(){if(!R)return;try{R.stop()}catch(e){}R=null;out('Simulasi dihentikan','s');runBtn();dirty=true;vpDraw()}
function loop(){cancelAnimationFrame(raf);const f=t=>{if(!root.classList.contains('on'))return;const dt=Math.min(.1,(t-lastT)/1000||0);lastT=t;if(held.size&&vpVisible()&&(free||!scriptCam()))camMove(dt);if(R){try{R.frame()}catch(e){out('Error internal: '+e.message,'e')}}if(R||dirty){if(vpVisible())vpDraw();dirty=false}raf=requestAnimationFrame(f)};raf=requestAnimationFrame(f)}

/* ---------- viewport 3D (z-buffer perangkat lunak) ---------- */
const cam={yaw:0.78,pitch:0.42,d:70,t:[0,4,0]};const camDef=()=>{cam.yaw=0.78;cam.pitch=0.42;cam.d=70;cam.t=[0,4,0];free=true;dirty=true};
let W=0,H=0,ctx2=null,img=null,px32=null,zb=null,sky=null;
const vpVisible=()=>{const c=$('#rbVp');return c&&c.offsetParent!==null};
function vpResize(){const c=$('#rbVp');if(!c)return;const r=c.getBoundingClientRect();if(r.width<2)return;let s=Math.min(window.devicePixelRatio||1,1.25);if(r.width*r.height*s*s>1.3e6)s=Math.sqrt(1.3e6/(r.width*r.height));
 W=Math.max(2,Math.round(r.width*s));H=Math.max(2,Math.round(r.height*s));c.width=W;c.height=H;ctx2=c.getContext('2d');img=ctx2.createImageData(W,H);px32=new Uint32Array(img.data.buffer);zb=new Float32Array(W*H);
 sky=new Uint32Array(H);for(let y=0;y<H;y++){const t=y/H;const a=[88,150,226],b=[196,224,247];const r_=a[0]+(b[0]-a[0])*t,g=a[1]+(b[1]-a[1])*t,bb=a[2]+(b[2]-a[2])*t;sky[y]=(255<<24)|(bb<<16)|(g<<8)|r_}
 dirty=true}
const GEO={};
GEO.block={v:[[-1,-1,-1],[1,-1,-1],[1,1,-1],[-1,1,-1],[-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1]].map(a=>a.map(x=>x/2)),f:[[0,1,2,3],[4,5,6,7],[0,1,5,4],[3,2,6,7],[0,3,7,4],[1,2,6,5]]};
GEO.wedge={v:[[-.5,-.5,-.5],[.5,-.5,-.5],[.5,-.5,.5],[-.5,-.5,.5],[-.5,.5,.5],[.5,.5,.5]],f:[[0,1,2,3],[3,2,5,4],[0,1,5,4],[0,3,4],[1,2,5]]};
(function(){const N=20,v=[],f=[];for(let i=0;i<N;i++){const a=i/N*Math.PI*2,y=Math.cos(a)*.5,z=Math.sin(a)*.5;v.push([-.5,y,z],[.5,y,z])}
 for(let i=0;i<N;i++){const j=(i+1)%N;f.push([i*2,i*2+1,j*2+1,j*2])}f.push(Array.from({length:N},(_,i)=>i*2));f.push(Array.from({length:N},(_,i)=>i*2+1));GEO.cyl={v,f}})();
function camBasis(){
 const kc=window.HkaRbx&&R&&R.camera;
 if(!free&&kc&&kc.props.get('CameraType')&&kc.props.get('CameraType').n==='Scriptable'){const cf=kc.props.get('CFrame');return {p:cf.p,r:[cf.r[0],cf.r[3],cf.r[6]],u:[cf.r[1],cf.r[4],cf.r[7]],f:[-cf.r[2],-cf.r[5],-cf.r[8]],fov:(kc.props.get('FieldOfView')||70)*Math.PI/180}}
 const cp=Math.cos(cam.pitch),sp=Math.sin(cam.pitch),p=[cam.t[0]+cam.d*cp*Math.sin(cam.yaw),cam.t[1]+cam.d*sp,cam.t[2]+cam.d*cp*Math.cos(cam.yaw)];
 let f=[cam.t[0]-p[0],cam.t[1]-p[1],cam.t[2]-p[2]];const n=Math.hypot(...f);f=f.map(x=>x/n);
 let r=[-f[2],0,f[0]];const rn=Math.hypot(...r)||1;r=r.map(x=>x/rn);const u=[r[1]*f[2]-r[2]*f[1],r[2]*f[0]-r[0]*f[2],r[0]*f[1]-r[1]*f[0]];
 return {p,r,u,f,fov:70*Math.PI/180}}
const LD=(()=>{const l=[.35,.85,.42],n=Math.hypot(...l);return l.map(x=>x/n)})();
function tri(x0,y0,i0,x1,y1,i1,x2,y2,i2,col,al,wr){
 const minx=Math.max(0,Math.floor(Math.min(x0,x1,x2))),maxx=Math.min(W-1,Math.ceil(Math.max(x0,x1,x2))),miny=Math.max(0,Math.floor(Math.min(y0,y1,y2))),maxy=Math.min(H-1,Math.ceil(Math.max(y0,y1,y2)));
 const area=(x1-x0)*(y2-y0)-(x2-x0)*(y1-y0);if(!area||minx>maxx||miny>maxy)return;const inv=1/area;
 const dw0x=(y1-y2)*inv,dw0y=(x2-x1)*inv,dw1x=(y2-y0)*inv,dw1y=(x0-x2)*inv;
 const sx=minx+.5,sy=miny+.5;
 let w0r=((x1*y2-x2*y1)+sy*(x2-x1)+sx*(y1-y2))*inv,w1r=((x2*y0-x0*y2)+sy*(x0-x2)+sx*(y2-y0))*inv;
 const cr=col&255,cg=(col>>8)&255,cb=(col>>16)&255;
 for(let y=miny;y<=maxy;y++){let w0=w0r,w1=w1r,idx=y*W+minx;
  for(let x=minx;x<=maxx;x++,idx++){
   if(w0>=0&&w1>=0&&w0+w1<=1){const iz=w0*i0+w1*i1+(1-w0-w1)*i2;
    if(iz>zb[idx]){if(al>=1){px32[idx]=col;zb[idx]=iz}else{const d=px32[idx],a=al,dr=d&255,dg=(d>>8)&255,db=(d>>16)&255;px32[idx]=(255<<24)|(((db+(cb-db)*a)|0)<<16)|(((dg+(cg-dg)*a)|0)<<8)|((dr+(cr-dr)*a)|0)}}}
   w0+=dw0x;w1+=dw1x}
  w0r+=dw0y;w1r+=dw1y}}
function poly(vs,col,al,B,f){ // vs: titik ruang-kamera [x,y,z]
 const near=0.1,o=[];for(let i=0;i<vs.length;i++){const a=vs[i],b=vs[(i+1)%vs.length];if(a[2]>=near)o.push(a);if((a[2]>=near)!==(b[2]>=near)){const t=(near-a[2])/(b[2]-a[2]);o.push([a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t,near])}}
 if(o.length<3)return;const P2=o.map(v=>[W/2+v[0]/v[2]*f,H/2-v[1]/v[2]*f,1/v[2]]);
 for(let i=1;i<P2.length-1;i++)tri(P2[0][0],P2[0][1],P2[0][2],P2[i][0],P2[i][1],P2[i][2],P2[i+1][0],P2[i+1][1],P2[i+1][2],col,al)}
const pack=(r,g,b)=>(255<<24)|((b|0)<<16)|((g|0)<<8)|(r|0);
function partDraw(p,B,f,pass){
 const cf=p.props.get('CFrame'),sz=p.props.get('Size'),c=p.props.get('Color'),tr=p.props.get('Transparency')||0,mat=p.props.get('Material')&&p.props.get('Material').n,sh=p.props.get('Shape')&&p.props.get('Shape').n;
 let al=1-tr;if(mat==='Glass')al=Math.min(al,0.45);else if(mat==='ForceField')al=Math.min(al,0.5);
 if(al<=0.02)return;const transp=al<1;if(transp!==pass)return;
 const neon=mat==='Neon',base=[c.r*255,c.g*255,c.b*255];
 const rel=v=>[v[0]-B.p[0],v[1]-B.p[1],v[2]-B.p[2]];
 const toV=w=>{const q=rel(w);return [q[0]*B.r[0]+q[1]*B.r[1]+q[2]*B.r[2],q[0]*B.u[0]+q[1]*B.u[1]+q[2]*B.u[2],q[0]*B.f[0]+q[1]*B.f[1]+q[2]*B.f[2]]};
 if(sh==='Ball'){
  const cv=toV(cf.p),r=Math.min(sz.x,sz.y,sz.z)/2;if(cv[2]<=0.1)return;const R2=r/cv[2]*f,cx=W/2+cv[0]/cv[2]*f,cy=H/2-cv[1]/cv[2]*f;
  const x0=Math.max(0,Math.floor(cx-R2)),x1=Math.min(W-1,Math.ceil(cx+R2)),y0=Math.max(0,Math.floor(cy-R2)),y1=Math.min(H-1,Math.ceil(cy+R2));
  for(let y=y0;y<=y1;y++)for(let x=x0;x<=x1;x++){const dx=(x+.5-cx)/R2,dy=-(y+.5-cy)/R2,d2=dx*dx+dy*dy;if(d2>1)continue;const nz=Math.sqrt(1-d2),iz=1/(cv[2]-nz*r);const idx=y*W+x;if(iz<=zb[idx])continue;
   const n=[B.r[0]*dx+B.u[0]*dy-B.f[0]*nz,B.r[1]*dx+B.u[1]*dy-B.f[1]*nz,B.r[2]*dx+B.u[2]*dy-B.f[2]*nz];const l=neon?1:0.58+0.5*Math.max(0,n[0]*LD[0]+n[1]*LD[1]+n[2]*LD[2]);
   const rr=Math.min(255,base[0]*l),gg=Math.min(255,base[1]*l),bb=Math.min(255,base[2]*l);
   if(al>=1){px32[idx]=pack(rr,gg,bb);zb[idx]=iz}else{const d=px32[idx];px32[idx]=pack((d&255)*(1-al)+rr*al,((d>>8)&255)*(1-al)+gg*al,((d>>16)&255)*(1-al)+bb*al)}}
  return}
 const g=sh==='Cylinder'?GEO.cyl:sh==='Wedge'?GEO.wedge:GEO.block,R=cf.r,wv=g.v.map(v=>{const a=v[0]*sz.x,b=v[1]*sz.y,d=v[2]*sz.z;return [R[0]*a+R[1]*b+R[2]*d+cf.p[0],R[3]*a+R[4]*b+R[5]*d+cf.p[1],R[6]*a+R[7]*b+R[8]*d+cf.p[2]]});
 for(const fi of g.f){
  const a=wv[fi[0]],b=wv[fi[1]],c2=wv[fi[2]];let n=[(b[1]-a[1])*(c2[2]-a[2])-(b[2]-a[2])*(c2[1]-a[1]),(b[2]-a[2])*(c2[0]-a[0])-(b[0]-a[0])*(c2[2]-a[2]),(b[0]-a[0])*(c2[1]-a[1])-(b[1]-a[1])*(c2[0]-a[0])];
  const nl=Math.hypot(...n);if(!nl)continue;n=n.map(x=>x/nl);
  let cx=0,cy=0,cz=0;for(const i of fi){cx+=wv[i][0];cy+=wv[i][1];cz+=wv[i][2]}cx/=fi.length;cy/=fi.length;cz/=fi.length;
  if(n[0]*(cx-cf.p[0])+n[1]*(cy-cf.p[1])+n[2]*(cz-cf.p[2])<0)n=n.map(x=>-x);
  if(n[0]*(B.p[0]-cx)+n[1]*(B.p[1]-cy)+n[2]*(B.p[2]-cz)<=0)continue;
  const l=neon?1:0.58+0.5*Math.max(0,n[0]*LD[0]+n[1]*LD[1]+n[2]*LD[2]);
  poly(fi.map(i=>toV(wv[i])),pack(Math.min(255,base[0]*l),Math.min(255,base[1]*l),Math.min(255,base[2]*l)),al,B,f)}}
function pvBuild(){pvDirty=false;PV=null;if(!window.HkaRbx)return;try{PV=HkaRbx.create({print(){},error(){}});PV.build(toTree(P.tree))}catch(e){PV=null}}
function scriptCam(){const t=R&&R.camera&&R.camera.props.get('CameraType');return !!(t&&t.n==='Scriptable')}
function userCam(){if(free)return;if(scriptCam()){const B=camBasis();cam.d=Math.max(cam.d,20);cam.t=[B.p[0]+B.f[0]*cam.d,B.p[1]+B.f[1]*cam.d,B.p[2]+B.f[2]*cam.d];cam.pitch=Math.asin(Math.max(-1,Math.min(1,-B.f[1])));cam.yaw=Math.atan2(-B.f[0],-B.f[2])}free=true}
function camMove(dt){
 const B=camBasis(),m=[0,0,0],add=(v,k)=>{m[0]+=v[0]*k;m[1]+=v[1]*k;m[2]+=v[2]*k},h=c=>held.has(c);
 if(h('KeyW')||h('ArrowUp'))add(B.f,1);if(h('KeyS')||h('ArrowDown'))add(B.f,-1);if(h('KeyD')||h('ArrowRight'))add(B.r,1);if(h('KeyA')||h('ArrowLeft'))add(B.r,-1);if(h('KeyE'))add([0,1,0],1);if(h('KeyQ'))add([0,1,0],-1);
 const sp=Math.max(10,cam.d*0.7)*(h('ShiftLeft')||h('ShiftRight')?3:1)*dt;for(let i=0;i<3;i++)cam.t[i]+=m[i]*sp;dirty=true}
function focusSel(){
 const f=P.sel&&find(P.sel);if(!f)return out('Pilih objek di Explorer dulu.','w');const mn=[1e9,1e9,1e9],mx=[-1e9,-1e9,-1e9];let any=false;
 walk([f.n],n=>{if(PARTISH.has(n.cls)){const p=n.pos||[0,0.5,0],z=n.size||[4,1,2];any=true;for(let i=0;i<3;i++){mn[i]=Math.min(mn[i],p[i]-z[i]/2);mx[i]=Math.max(mx[i],p[i]+z[i]/2)}}});
 if(!any)return out('Objek terpilih tidak punya Part untuk difokuskan.','w');
 free=true;cam.t=mn.map((v,i)=>(v+mx[i])/2);cam.d=Math.min(1500,Math.max(6,Math.hypot(mx[0]-mn[0],mx[1]-mn[1],mx[2]-mn[2])*1.6));dirty=true}
function line3(a,b,col,f){
 const near=.1;if(a[2]<near&&b[2]<near)return;
 if(a[2]<near){const t=(near-a[2])/(b[2]-a[2]);a=[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t,near]}else if(b[2]<near){const t=(near-b[2])/(a[2]-b[2]);b=[b[0]+(a[0]-b[0])*t,b[1]+(a[1]-b[1])*t,near]}
 const x0=W/2+a[0]/a[2]*f,y0=H/2-a[1]/a[2]*f,x1=W/2+b[0]/b[2]*f,y1=H/2-b[1]/b[2]*f,z0=1/a[2],z1=1/b[2],dx=x1-x0,dy=y1-y0;let t0=0,t1=1;
 for(const [p,q] of [[-dx,x0],[dx,W-1-x0],[-dy,y0],[dy,H-1-y0]]){if(p===0){if(q<0)return}else{const r=q/p;if(p<0){if(r>t1)return;if(r>t0)t0=r}else{if(r<t0)return;if(r<t1)t1=r}}}
 const n=Math.ceil(Math.max(Math.abs(dx),Math.abs(dy))*(t1-t0))+1;
 for(let i=0;i<=n;i++){const t=t0+(t1-t0)*i/n,x=(x0+dx*t)|0,y=(y0+dy*t)|0;if(x<0||y<0||x>=W||y>=H)continue;const idx=y*W+x;px32[idx]=col;zb[idx]=z0+(z1-z0)*t}}
function groundDraw(B,f){
 const toV=w=>{const q=[w[0]-B.p[0],w[1]-B.p[1],w[2]-B.p[2]];return [q[0]*B.r[0]+q[1]*B.r[1]+q[2]*B.r[2],q[0]*B.u[0]+q[1]*B.u[1]+q[2]*B.u[2],q[0]*B.f[0]+q[1]*B.f[1]+q[2]*B.f[2]]};
 const Y=-0.2,E=4000;poly([[-E,Y,-E],[E,Y,-E],[E,Y,E],[-E,Y,E]].map(toV),pack(178,192,176),1,B,f);
 const d=Math.max(5,cam.d),S=d<160?16:d<640?32:128,N=12,cx=Math.round((free||!R?cam.t[0]:B.p[0])/S)*S,cz=Math.round((free||!R?cam.t[2]:B.p[2])/S)*S,gc=pack(138,156,136),L=N*S;
 for(let i=-N;i<=N;i++){line3(toV([cx-L,Y+.01,cz+i*S]),toV([cx+L,Y+.01,cz+i*S]),gc,f);line3(toV([cx+i*S,Y+.01,cz-L]),toV([cx+i*S,Y+.01,cz+L]),gc,f)}}
function vpDraw(){
 const c=$('#rbVp');if(!c||!vpVisible())return;if(!ctx2||c.width<2||W!==c.width)vpResize();if(!ctx2)return;
 for(let y=0;y<H;y++)px32.fill(sky[y],y*W,y*W+W);zb.fill(0);
 const B=camBasis(),f=(H/2)/Math.tan(B.fov/2);
 if(!R&&(pvDirty||!PV))pvBuild();
 if(showGrid)groundDraw(B,f);
 const parts=(R||PV)?(R||PV).parts():[];let n=0;
 for(const pass of [false,true]){
  const list=pass?parts.slice().sort((a,b)=>{const da=a.props.get('CFrame').p,db=b.props.get('CFrame').p;return Math.hypot(db[0]-B.p[0],db[1]-B.p[1],db[2]-B.p[2])-Math.hypot(da[0]-B.p[0],da[1]-B.p[1],da[2]-B.p[2])}):parts;
  for(const p of list){if(!pass)n++;partDraw(p,B,f,pass)}}
 ctx2.putImageData(img,0,0);
 // sumbu asal (0,0,0): X merah, Y hijau, Z biru
 const pr=v=>{const q=[v[0]-B.p[0],v[1]-B.p[1],v[2]-B.p[2]],x=q[0]*B.r[0]+q[1]*B.r[1]+q[2]*B.r[2],y=q[0]*B.u[0]+q[1]*B.u[1]+q[2]*B.u[2],z=q[0]*B.f[0]+q[1]*B.f[1]+q[2]*B.f[2];return z>0.1?[W/2+x/z*f,H/2-y/z*f]:null};
 const o=pr([0,0,0]);if(o){ctx2.lineWidth=2;for(const [d,col] of [[[5,0,0],'#e5484d'],[[0,5,0],'#30a46c'],[[0,0,5],'#3e63dd']]){const e=pr(d);if(e){ctx2.strokeStyle=col;ctx2.beginPath();ctx2.moveTo(o[0],o[1]);ctx2.lineTo(e[0],e[1]);ctx2.stroke()}}}
 const selIds=new Set(),sf=P.sel&&find(P.sel);if(sf)walk([sf.n],x=>{selIds.add(x.id)});
 if(selIds.size){ctx2.strokeStyle='#2f9bff';ctx2.lineWidth=2*(W/Math.max(300,c.clientWidth));
  for(const p of parts){if(!p.node||!selIds.has(p.node.id))continue;const cf=p.props.get('CFrame'),sz=p.props.get('Size'),M=cf.r,cs=[];
   for(const sx of[-.5,.5])for(const sy of[-.5,.5])for(const sw of[-.5,.5]){const a=sx*sz.x,b=sy*sz.y,d=sw*sz.z;cs.push(pr([M[0]*a+M[1]*b+M[2]*d+cf.p[0],M[3]*a+M[4]*b+M[5]*d+cf.p[1],M[6]*a+M[7]*b+M[8]*d+cf.p[2]]))}
   for(const [i,j] of [[0,1],[2,3],[4,5],[6,7],[0,2],[1,3],[4,6],[5,7],[0,4],[1,5],[2,6],[3,7]])if(cs[i]&&cs[j]){ctx2.beginPath();ctx2.moveTo(cs[i][0],cs[i][1]);ctx2.lineTo(cs[j][0],cs[j][1]);ctx2.stroke()}}}
 if(!n){ctx2.fillStyle='rgba(20,30,50,.7)';ctx2.font='600 '+Math.round(14*(W/Math.max(300,c.clientWidth)))+'px system-ui,sans-serif';ctx2.textAlign='center';ctx2.fillText(R?'Belum ada Part. Script belum membuat apa pun.':'Belum ada Part. Tambah lewat Explorer (+), atau jalankan script.',W/2,H*0.52)}
 $('#rbVi').textContent=(R?'Berjalan · ':'Berhenti · ')+n+' Part'+(R&&scriptCam()&&!free?' · kamera dari script (geser untuk ambil alih)':'')}
function vpBind(){
 const c=$('#rbVp'),ptr=new Map();let last=null;
 c.addEventListener('pointerdown',e=>{c.focus();userCam();c.setPointerCapture(e.pointerId);ptr.set(e.pointerId,{x:e.clientX,y:e.clientY,b:e.button,sh:e.shiftKey});c.style.cursor='grabbing';if(R)R.input('mouse','MouseButton'+(e.button===2?2:1),true)});
 c.addEventListener('pointermove',e=>{const r=c.getBoundingClientRect();if(R){R.mx=e.clientX-r.left;R.my=e.clientY-r.top}const p=ptr.get(e.pointerId);if(!p)return;
  if(ptr.size===2){const o=[...ptr.entries()].find(([k])=>k!==e.pointerId)[1];const d0=Math.hypot(p.x-o.x,p.y-o.y),nx=e.clientX,ny=e.clientY,d1=Math.hypot(nx-o.x,ny-o.y);cam.d=Math.min(1500,Math.max(2,cam.d*(d0/(d1||1))));{const B=camBasis(),k=cam.d*0.0012,mx=(e.clientX-p.x)*.5,my=(e.clientY-p.y)*.5;for(let i=0;i<3;i++)cam.t[i]+=(-B.r[i]*mx+B.u[i]*my)*k}}
  else{const dx=e.clientX-p.x,dy=e.clientY-p.y;if(p.b===2||p.sh||e.shiftKey){const B=camBasis(),s=cam.d*0.0016;for(let i=0;i<3;i++)cam.t[i]+=(-B.r[i]*dx+B.u[i]*dy)*s}else{cam.yaw-=dx*0.006;cam.pitch=Math.max(-1.5,Math.min(1.5,cam.pitch+dy*0.006))}}
  p.x=e.clientX;p.y=e.clientY;dirty=true});
 const up=e=>{ptr.delete(e.pointerId);if(!ptr.size)c.style.cursor='grab';if(R)R.input('mouse','MouseButton'+(e.button===2?2:1),false)};
 c.addEventListener('pointerup',up);c.addEventListener('pointercancel',up);c.addEventListener('contextmenu',e=>e.preventDefault());
 c.addEventListener('wheel',e=>{e.preventDefault();userCam();cam.d=Math.min(1500,Math.max(2,cam.d*Math.exp(e.deltaY*0.0012)));dirty=true},{passive:false});
 const kn=e=>{const m={ArrowUp:'Up',ArrowDown:'Down',ArrowLeft:'Left',ArrowRight:'Right',Space:'Space',Enter:'Return',Escape:'Escape',Tab:'Tab',Backspace:'Backspace',ShiftLeft:'LeftShift',ShiftRight:'RightShift',ControlLeft:'LeftControl',ControlRight:'RightControl',AltLeft:'LeftAlt',AltRight:'RightAlt'};
  if(m[e.code])return m[e.code];if(/^Key[A-Z]$/.test(e.code))return e.code[3];const d=e.code.match(/^Digit(\d)$/);return d?['Zero','One','Two','Three','Four','Five','Six','Seven','Eight','Nine'][+d[1]]:null};
 c.addEventListener('keydown',e=>{if(/^(Key[WASDQE]|Arrow(Up|Down|Left|Right)|Shift(Left|Right))$/.test(e.code)&&!e.ctrlKey&&!e.metaKey){if(e.code[0]!=='S'||e.code[1]!=='h')userCam();held.add(e.code)}else if(e.code==='KeyF'&&!e.ctrlKey&&!e.metaKey)focusSel();const k=kn(e);if(R&&k){e.preventDefault();if(!e.repeat)R.input('key',k,true)}});
 c.addEventListener('blur',()=>held.clear());c.addEventListener('keyup',e=>{held.delete(e.code);const k=kn(e);if(R&&k)R.input('key',k,false)});
 for(const pd of $$('.rbpad button')){const k=pd.dataset.k,on=e=>{e.preventDefault();userCam();held.add(k)},off=()=>held.delete(k);pd.addEventListener('pointerdown',on);for(const t of['pointerup','pointercancel','pointerleave'])pd.addEventListener(t,off)}
 new ResizeObserver(()=>{if(root.classList.contains('on'))vpResize()}).observe(c.parentElement)}

/* ---------- ekspor / impor ---------- */
const xe=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
const cd=s=>'<![CDATA['+String(s).replace(/\]\]>/g,']]]]><![CDATA[>')+']]>';
let ref=0;const rf=()=>'RBX'+(++ref).toString(16).toUpperCase().padStart(8,'0');
function xItem(n,ind,svcAsFolder){
 const cls=svcAsFolder&&FIXED.has(n.cls)?'Folder':n.cls,t='\t'.repeat(ind);
 let pr='\t'.repeat(ind+2)+`<string name="Name">${xe(n.name)}</string>\n`;
 if(PARTISH.has(n.cls)){const t2='\t'.repeat(ind+2),p=n.pos||[0,0.5,0],z=n.size||[4,1,2];pr+=t2+`<Vector3 name="size"><X>${z[0]}</X><Y>${z[1]}</Y><Z>${z[2]}</Z></Vector3>\n`+t2+`<CoordinateFrame name="CFrame"><X>${p[0]}</X><Y>${p[1]}</Y><Z>${p[2]}</Z><R00>1</R00><R01>0</R01><R02>0</R02><R10>0</R10><R11>1</R11><R12>0</R12><R20>0</R20><R21>0</R21><R22>1</R22></CoordinateFrame>\n`+t2+`<Color3uint8 name="Color3uint8">${parseInt((n.col||'#a3a2a5').slice(1),16)+4278190080}</Color3uint8>\n`+t2+`<float name="Transparency">${n.tr||0}</float>\n`+t2+`<bool name="Anchored">true</bool>\n`}
 if(n.cls==='Script'){pr+='\t'.repeat(ind+2)+`<bool name="Disabled">${!!n.dis}</bool>\n`+'\t'.repeat(ind+2)+`<token name="RunContext">${{Legacy:0,Server:1,Client:2}[n.rc||'Legacy']}</token>\n`}
 if(n.cls==='LocalScript')pr+='\t'.repeat(ind+2)+`<bool name="Disabled">${!!n.dis}</bool>\n`;
 if(SCR.has(n.cls))pr+='\t'.repeat(ind+2)+`<ProtectedString name="Source">${cd(n.src||'')}</ProtectedString>\n`;
 return `${t}<Item class="${cls}" referent="${rf()}">\n${t}\t<Properties>\n${pr}${t}\t</Properties>\n${(n.kids||[]).map(k=>xItem(k,ind+1,svcAsFolder)).join('')}${t}</Item>\n`}
const XH='<roblox xmlns:xmime="http://www.w3.org/2005/05/xmlmime" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="http://www.roblox.com/roblox.xsd" version="4">\n\t<Meta name="ExplicitAutoJoints">true</Meta>\n';
const fnm=s=>String(s).replace(/[^\w.-]+/g,'_');
function dl(name,text,mime){const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([text],{type:mime||'text/plain'}));a.download=name;document.body.appendChild(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},500)}
function exportMenu(btn){
 const f=P.sel&&find(P.sel),n=f&&f.n;
 const items=[
  {label:'Seluruh proyek (.rbxlx)',sub:'dibuka langsung di Roblox Studio',fn:()=>{ref=0;dl(fnm(P.name)+'.rbxlx',XH+P.tree.map(s=>xItem(s,1,false)).join('')+'</roblox>\n','application/xml')}},
  {label:n?'Terpilih: '+n.name+' (.rbxmx)':'Terpilih (.rbxmx)',sub:'Studio: Insert > Import / seret ke Explorer',fn:()=>{if(!n)return out('Pilih item di Explorer dulu.','w');ref=0;dl(fnm(n.name)+'.rbxmx',XH+xItem(n,1,true)+'</roblox>\n','application/xml')}},
  {label:n&&SCR.has(n.cls)?'Kode terpilih (.luau)':'Kode script terpilih (.luau)',sub:'.server / .client / .luau ala Rojo',fn:()=>{if(!n||!SCR.has(n.cls))return out('Pilih script di Explorer dulu.','w');dl(fnm(n.name)+(n.cls==='Script'?'.server':n.cls==='LocalScript'?'.client':'')+'.luau',n.src||'')}},
  {label:'Cadangan proyek (.json)',sub:'untuk Impor kembali di Hka',fn:()=>dl(fnm(P.name)+'.hkarbx.json',JSON.stringify({format:'hka-roblox',v:1,name:P.name,tree:P.tree},null,1),'application/json')}];
 menu(btn,items,'Ekspor')}
function readItems(el,out_){for(const it of [...el.children].filter(c=>c.tagName==='Item')){
 const cls=it.getAttribute('class'),props={};const pe=[...it.children].find(c=>c.tagName==='Properties');
 if(pe)for(const p of pe.children)props[p.getAttribute('name')]=p.textContent;
 out_.push({cls,props,kids:readItems(it,[])})}return out_}
function conv(it,skipped){
 const k=it.kids.map(x=>conv(x,skipped)).filter(Boolean);
 if(SCR.has(it.cls)){const n={id:nid(),cls:it.cls,name:it.props.Name||it.cls,src:it.props.Source||'',dis:it.props.Disabled==='true',kids:k};if(it.cls==='Script')n.rc=['Legacy','Server','Client'][+it.props.RunContext||0];return n}
 if(it.cls==='Folder'||FIXED.has(it.cls))return {id:nid(),cls:it.cls==='Folder'?'Folder':it.cls,name:it.props.Name||it.cls,kids:k,x:false};
 if(ALLCLS.has(it.cls))return {id:nid(),cls:it.cls,name:it.props.Name||it.cls,kids:k,...(PARTISH.has(it.cls)?partDef(it.cls):{})};
 if(k.length){skipped.push(it.cls+' "'+(it.props.Name||'')+'" (jadi Folder)');return {id:nid(),cls:'Folder',name:it.props.Name||it.cls,kids:k}}
 skipped.push(it.cls+' "'+(it.props.Name||'')+'"');return null}
function mergeInto(target,nodes){for(const n of nodes){if(FIXED.has(n.cls)){const ex=target.kids.find(x=>x.cls===n.cls);if(ex){mergeInto(ex,n.kids);continue}}target.kids.push(n)}target.x=true}
async function importFiles(files){
 let added=0;const skipped=[];
 for(const f of files){
  const text=await f.text(),nm=f.name,low=nm.toLowerCase();
  try{
   if(/\.(rbxlx|rbxmx|xml)$/.test(low)){
    const doc=new DOMParser().parseFromString(text,'application/xml');if(doc.querySelector('parsererror'))throw Error('XML tidak valid');
    const top=readItems(doc.documentElement,[]),nodes=top.map(t=>conv(t,skipped)).filter(Boolean);
    for(const n of nodes){if(SVC.includes(n.cls)){mergeInto(svcNode(n.cls),n.kids);added+=1+n.kids.length}else{const t=(P.sel&&find(P.sel)&&!SCR.has(find(P.sel).n.cls)?find(P.sel).n:null)||defHome(n.cls==='Folder'?'Script':n.cls);t.kids.push(n);t.x=true;added++}}
   }else if(/\.json$/.test(low)){const j=JSON.parse(text);if(j.format!=='hka-roblox'||!Array.isArray(j.tree))throw Error('bukan cadangan Hka Roblox');if(!confirm('Ganti seluruh proyek dengan cadangan "'+(j.name||nm)+'"?'))continue;P.tree=j.tree;P.name=j.name||P.name;P.open=[];P.cur=null;P.sel=null;added++}
   else{const base=nm.replace(/\.(lua|luau|txt)$/i,'');const cls=/\.server$/i.test(base)?'Script':/\.client$/i.test(base)?'LocalScript':/\breturn\b[^\n]*\s*$/.test(text)?'ModuleScript':'Script';
    const n={id:nid(),cls,name:base.replace(/\.(server|client)$/i,''),src:text,kids:[]};if(cls==='Script')n.rc='Legacy';const t=defHome(cls);t.kids.push(n);t.x=true;added++;P.sel=n.id;P.open.push(n.id);P.cur=n.id}
  }catch(e){out('Impor gagal ('+nm+'): '+e.message,'e')}}
 if(added){P.started=true;showStart(false);exRender();tabsRender();edShow();save();out('Impor: '+added+' item'+(skipped.length?'. Dilewati (tidak didukung simulator): '+skipped.slice(0,6).join(', ')+(skipped.length>6?' …':''):''),skipped.length?'w':'s')}}

/* ---------- template lobi ---------- */
const TPL_CFG=`-- Konfigurasi lobi. Dipakai bersama oleh Script (server) dan LocalScript (klien).
local Config = {}

Config.Size = 96
Config.Palette = {
	Floor = Color3.fromRGB(88, 94, 104),
	Plaza = Color3.fromRGB(226, 226, 220),
	Pillar = Color3.fromRGB(52, 58, 68),
	Accent = Color3.fromRGB(0, 190, 160),
	Trunk = Color3.fromRGB(124, 92, 70),
	Leaf = Color3.fromRGB(75, 151, 75),
}
Config.Pads = {
	{ Name = "PadMerah", Color = Color3.fromRGB(196, 40, 28) },
	{ Name = "PadBiru", Color = Color3.fromRGB(13, 105, 172) },
	{ Name = "PadKuning", Color = Color3.fromRGB(245, 205, 48) },
	{ Name = "PadHijau", Color = Color3.fromRGB(75, 151, 75) },
}

return Config
`;
const TPL_SRV=`-- Semua Part lobi dibuat dari sini. Workspace sengaja kosong sebelum script ini jalan.
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Config = require(ReplicatedStorage:WaitForChild("LobbyConfig"))
local P = Config.Palette

local lobby = Instance.new("Folder")
lobby.Name = "Lobby"
lobby.Parent = workspace

local function make(name: string, shape: Enum.PartType, size: Vector3, cframe: CFrame, color: Color3, material: Enum.Material?): Part
	local part = Instance.new("Part")
	part.Name = name
	part.Shape = shape
	part.Size = size
	part.CFrame = cframe
	part.Color = color
	part.Material = material or Enum.Material.SmoothPlastic
	part.Anchored = true
	part.Parent = lobby
	return part
end

-- Silinder Roblox berporos X. Putar 90 derajat di Z supaya berdiri tegak.
local UPRIGHT = CFrame.Angles(0, 0, math.rad(90))

make("Floor", Enum.PartType.Block, Vector3.new(Config.Size, 1, Config.Size), CFrame.new(0, -0.5, 0), P.Floor, Enum.Material.Concrete)
make("Plaza", Enum.PartType.Cylinder, Vector3.new(0.4, 40, 40), CFrame.new(0, 0.2, 0) * UPRIGHT, P.Plaza, Enum.Material.Marble)

local spawn = Instance.new("SpawnLocation")
spawn.Size = Vector3.new(6, 0.6, 6)
spawn.Position = Vector3.new(0, 0.7, 0)
spawn.Color = P.Accent
spawn.Anchored = true
spawn.Parent = lobby

-- Empat pilar di sudut
local edge = Config.Size / 2 - 5
for _, sx in { -1, 1 } do
	for _, sz in { -1, 1 } do
		make("Pillar", Enum.PartType.Block, Vector3.new(4, 16, 4), CFrame.new(sx * edge, 8, sz * edge), P.Pillar, Enum.Material.Metal)
		make("PillarCap", Enum.PartType.Block, Vector3.new(4.6, 0.6, 4.6), CFrame.new(sx * edge, 16.3, sz * edge), P.Accent, Enum.Material.Neon)
	end
end

-- Pad warna melingkar
for i, pad in ipairs(Config.Pads) do
	local angle = (i - 1) / #Config.Pads * math.pi * 2 + math.pi / 4
	make(pad.Name, Enum.PartType.Cylinder, Vector3.new(0.3, 8, 8), CFrame.new(math.cos(angle) * 24, 0.15, math.sin(angle) * 24) * UPRIGHT, pad.Color)
end

-- Pohon di tepi
local ring = Config.Size / 2 - 4
for i = 1, 8 do
	local a = i / 8 * math.pi * 2
	local x, z = math.cos(a) * ring, math.sin(a) * ring
	make("Trunk", Enum.PartType.Cylinder, Vector3.new(8, 1.6, 1.6), CFrame.new(x, 4, z) * UPRIGHT, P.Trunk, Enum.Material.Wood)
	make("Leaves", Enum.PartType.Ball, Vector3.new(9, 9, 9), CFrame.new(x, 10.5, z), P.Leaf, Enum.Material.Grass)
end

make("Beacon", Enum.PartType.Block, Vector3.new(3, 3, 3), CFrame.new(0, 12, 0), P.Accent, Enum.Material.Neon)

print(\`Lobi dibuat: {#lobby:GetChildren()} Part\`)
`;
const TPL_CLI=`-- Sisi klien: animasi Beacon dan ganti sudut kamera. Tekan E di tampilan 3D.
local RunService = game:GetService("RunService")
local UserInputService = game:GetService("UserInputService")
local Players = game:GetService("Players")

local player = Players.LocalPlayer
local lobby = workspace:WaitForChild("Lobby")
local beacon = lobby:WaitForChild("Beacon")
print(\`{player.Name} masuk lobi ({#lobby:GetChildren()} objek)\`)

local baseY = beacon.Position.Y
local t = 0
RunService.Heartbeat:Connect(function(dt)
	t += dt
	beacon.CFrame = CFrame.new(0, baseY + math.sin(t * 2) * 0.8, 0) * CFrame.Angles(t * 0.7, t, 0)
end)

local camera = workspace.CurrentCamera
local views = {
	CFrame.lookAt(Vector3.new(60, 40, 60), Vector3.new(0, 4, 0)),
	CFrame.lookAt(Vector3.new(0, 9, 22), Vector3.new(0, 7, 0)),
	CFrame.lookAt(Vector3.new(0, 90, 1), Vector3.new(0, 0, 0)),
}
local index = 0

UserInputService.InputBegan:Connect(function(input, processed)
	if input.KeyCode == Enum.KeyCode.E then
		index = index % #views + 1
		camera.CameraType = Enum.CameraType.Scriptable
		camera.CFrame = views[index]
		print("Kamera", index)
	elseif input.KeyCode == Enum.KeyCode.Q then
		camera.CameraType = Enum.CameraType.Custom
		print("Kamera bebas")
	end
end)
`;
function applyTemplate(){
 if(P.started&&hasWork()&&!confirm('Ganti proyek saat ini dengan template lobi? Proyek lama akan hilang.'))return;
 stop();P.tree=mkSvc();const mk=(cls,name,src,rc)=>({id:nid(),cls,name,src,kids:[],...(rc?{rc}:{})});
 const cfg=mk('ModuleScript','LobbyConfig',TPL_CFG),srv=mk('Script','LobbyBuilder',TPL_SRV,'Legacy'),cli=mk('LocalScript','LobbyClient',TPL_CLI);
 svcNode('ReplicatedStorage').kids.push(cfg);svcNode('ReplicatedStorage').x=true;svcNode('ServerScriptService').kids.push(srv);svcNode('ServerScriptService').x=true;svcNode('StarterPlayer').kids[0].kids.push(cli);
 P.name='Lobi sandbox';P.started=true;P.open=[srv.id];P.cur=srv.id;P.sel=srv.id;showStart(false);exRender();tabsRender();edShow();save();out('Template lobi dimuat: 3 script. Tekan Jalankan, lalu buka tab 3D.','s')}
const hasWork=()=>{let w=false;walk(P.tree,n=>{if(SCR.has(n.cls)&&(n.src||'')!==DEF[n.cls]){w=true;return false}});return w};

/* ---------- layar mulai ---------- */
function showStart(on){const s=$('#rbStart');if(!s)return;s.hidden=!on;if(on)startRender()}
function startRender(){
 const s=$('#rbStart');
 s.innerHTML=`<h2>Mulai dengan script</h2><p>Tiga jenis script Roblox, dengan bahasa Luau. Pilih satu untuk membuat file pertama, atau muat template lobi yang isinya tiga script.</p>
<div class="rbcards">
<button class="rbcard" data-new="Script"><img src="${ICON.Script}" alt=""><b>Script</b><small>Jalan di server. Masuk ke ServerScriptService.</small></button>
<button class="rbcard" data-new="LocalScript"><img src="${ICON.LocalScript}" alt=""><b>LocalScript</b><small>Jalan di klien pemain. Masuk ke StarterPlayerScripts.</small></button>
<button class="rbcard" data-new="ModuleScript"><img src="${ICON.ModuleScript}" alt=""><b>ModuleScript</b><small>Kode yang dipakai ulang lewat require. Masuk ke ReplicatedStorage.</small></button></div>
<h3>Lainnya</h3><div class="rbrow"><button class="rbb" data-a="tpl">Template lobi 3D (3 script)</button><button class="rbb" data-a="imp">Impor dari Roblox Studio</button></div>
<h3>Yang bisa dan tidak bisa dites di sini</h3>
<ul><li>Script dijalankan oleh interpreter Luau buatan Hka. Hasilnya meniru perilaku Roblox, tapi bukan mesin Roblox asli.</li><li>Part, Model, sinyal, TweenService, Raycast sederhana, RemoteEvent lokal, dan require bisa dites. Part bisa ditambah lewat Explorer (tombol +) atau dibuat oleh script.</li><li>Tidak ada fisika, karakter, jaringan, dan layar GUI. Part tidak jatuh dan Touched tidak terpicu. Kamera 3D bisa digerakkan: seret, scroll, WASD/QE, F untuk fokus.</li><li>Ekspor .rbxlx berisi struktur Explorer dan kode script. Buka di Roblox Studio untuk tes yang sebenarnya.</li></ul>`}

/* ---------- ikat event ---------- */
function bind(){
 $('#rbBack').onclick=()=>api.close();
 $('#rbRun').onclick=run;$('#rbFoc').onclick=focusSel;$('#rbGrid').onclick=()=>{showGrid=!showGrid;dirty=true};
 $('#rbTpl').onclick=applyTemplate;
 $('#rbExp').onclick=e=>exportMenu(e.currentTarget);
 $('#rbImp').onclick=()=>$('#rbFile').click();
 $('#rbFile').onchange=e=>{importFiles([...e.target.files]);e.target.value=''};
 $('#rbNew').onclick=()=>{if(P.started&&hasWork()&&!confirm('Mulai proyek baru? Proyek saat ini akan dihapus dari perangkat ini. Ekspor dulu bila perlu.'))return;stop();P={name:'Proyek Roblox',tree:mkSvc(),open:[],cur:null,sel:null,started:false};$('#rbTa').dataset.id='';exRender();tabsRender();edShow();showStart(true);save()};
 $('#rbClr').onclick=()=>{$('#rbOo').innerHTML=''};
 $('#rbCam').onclick=camDef;
 $('#rbOo').onclick=e=>{const a=e.target.closest('a[data-src]');if(a)jump(a.dataset.src)};
 $('#rbNav').onclick=e=>{const b=e.target.closest('button');if(b)setView(b.dataset.v)};
 $('#rbStart').onclick=e=>{const c=e.target.closest('[data-new]'),a=e.target.closest('[data-a]');
  if(c){const n=addNode(defHome(c.dataset.new),c.dataset.new);openAnc(n.id);select(n.id);setView('ed');save()}
  else if(a){if(a.dataset.a==='tpl')applyTemplate();else $('#rbFile').click()}};
 $('#rbTool').onclick=e=>{const b=e.target.closest('button');if(!b||b.disabled)return;
  if(b.id==='rbAdd')addMenu(b);else if(b.id==='rbRn')renameInline(P.sel);else if(b.id==='rbDup')dupSel();else if(b.id==='rbCp')copyNode();else if(b.id==='rbPs')pasteNode();
  else if(b.id==='rbDis')toggleDis();else if(b.id==='rbMv')ctxMove(b);else if(b.id==='rbDel')delNode()};
 $('#rbProp').addEventListener('change',propSet);
 const T=$('#rbTree');let lpT=0,lpFlag=false,lpX=0,lpY=0,dragId=null;
 T.addEventListener('pointerdown',e=>{if(e.pointerType!=='touch')return;const r=e.target.closest('.rbr');if(!r||e.target.closest('[data-plus]'))return;lpX=e.clientX;lpY=e.clientY;clearTimeout(lpT);lpT=setTimeout(()=>{lpFlag=true;lastCtx=Date.now();setTimeout(()=>{lpFlag=false},700);rowMenu(r.dataset.id,lpX,lpY)},480)});
 for(const t of['pointerup','pointercancel'])T.addEventListener(t,()=>clearTimeout(lpT));
 T.addEventListener('pointermove',e=>{if(Math.hypot(e.clientX-lpX,e.clientY-lpY)>8)clearTimeout(lpT)});
 T.addEventListener('contextmenu',e=>{const r=e.target.closest('.rbr');if(!r)return;e.preventDefault();if(Date.now()-lastCtx<800)return;lastCtx=Date.now();rowMenu(r.dataset.id,e.clientX,e.clientY)});
 T.addEventListener('keydown',e=>{if(e.target.tagName==='INPUT')return;const k=e.key,c=e.ctrlKey||e.metaKey,l=k.toLowerCase();
  if(k==='Delete'){e.preventDefault();delNode()}else if(k==='F2'){e.preventDefault();const f=find(P.sel);if(f&&!FIXED.has(f.n.cls))renameInline(P.sel)}
  else if(c&&l==='c'){e.preventDefault();copyNode()}else if(c&&l==='x'){e.preventDefault();copyNode(true)}else if(c&&l==='v'){e.preventDefault();pasteNode()}else if(c&&l==='d'){e.preventDefault();dupSel()}});
 T.addEventListener('dragstart',e=>{const r=e.target.closest('.rbr'),f=r&&find(r.dataset.id);if(!f||FIXED.has(f.n.cls)){e.preventDefault();return}dragId=r.dataset.id;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',dragId)});
 T.addEventListener('dragover',e=>{$$('.rbr.dr',T).forEach(x=>x.classList.remove('dr'));const r=e.target.closest('.rbr'),s=dragId&&find(dragId);if(!r||!s||inside(s.n,r.dataset.id))return;e.preventDefault();r.classList.add('dr')});
 T.addEventListener('drop',e=>{const r=e.target.closest('.rbr'),s=dragId&&find(dragId),t=r&&find(r.dataset.id);dragId=null;$$('.rbr.dr',T).forEach(x=>x.classList.remove('dr'));if(!s||!t||inside(s.n,t.n.id))return;e.preventDefault();
  const a=s.p?s.p.kids:P.tree;a.splice(a.indexOf(s.n),1);t.n.kids.push(s.n);t.n.x=true;exRender();save()});
 T.addEventListener('dragend',()=>{dragId=null;$$('.rbr.dr',T).forEach(x=>x.classList.remove('dr'))});
 $('#rbTree').onclick=e=>{if(lpFlag){lpFlag=false;return}
  const r=e.target.closest('.rbr');if(!r)return;const f=find(r.dataset.id);if(!f)return;
  if(e.target.closest('[data-plus]')){rowMenu(r.dataset.id);return}
  if(e.target.closest('[data-ar]')&&f.n.kids.length){f.n.x=!f.n.x;exRender();save();return}
  select(r.dataset.id);if(SCR.has(f.n.cls))setView('ed')};
 $('#rbTree').ondblclick=e=>{const r=e.target.closest('.rbr');if(!r)return;const f=find(r.dataset.id);if(f&&!FIXED.has(f.n.cls))renameInline(r.dataset.id);else if(f&&f.n.kids.length){f.n.x=!f.n.x;exRender()}};
 $('#rbTabs').onclick=e=>{
  if(e.target.closest('#rbSEd')){setMid('ed');if(innerWidth<900)setView('ed');return}
  if(e.target.closest('#rbSVp')){setMid('vp');return}
  const t=e.target.closest('.rbt[data-id]');if(!t)return;const id=t.dataset.id;
  if(e.target.closest('[data-x]')){P.open=P.open.filter(i=>i!==id);if(P.cur===id)P.cur=P.open[P.open.length-1]||null;tabsRender();edShow();save()}
  else{P.cur=id;P.sel=id;exRender();tabsRender();edShow();setMid('ed')}};
 const ta=$('#rbTa');
 ta.addEventListener('input',()=>{const n=curNode();if(!n)return;n.src=ta.value;edDraw();clearTimeout(chkT);chkT=setTimeout(check,350);save()});
 ta.addEventListener('scroll',edScroll);
 ta.addEventListener('keydown',e=>{
  if(e.key==='Tab'){e.preventDefault();const s=ta.selectionStart,en=ta.selectionEnd;ta.setRangeText('\t',s,en,'end');ta.dispatchEvent(new Event('input'))}
  else if(e.key==='Enter'){const s=ta.selectionStart,v=ta.value,ls=v.lastIndexOf('\n',s-1)+1,line=v.slice(ls,s),ind=line.match(/^[\t ]*/)[0],more=/(\bthen|\bdo|\belse|\brepeat|\)|\bfunction\b[^\n]*\))\s*$/.test(line)&&!/\bend\b\s*$/.test(line)?'\t':'';e.preventDefault();ta.setRangeText('\n'+ind+more,s,ta.selectionEnd,'end');ta.dispatchEvent(new Event('input'))}
  else if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();run()}});
 vpBind();
 addEventListener('keydown',e=>{if(e.key==='Escape'&&root.classList.contains('on'))closeMenu()});
}

/* ---------- buka / tutup ---------- */
const api={
 open(push){build();load();themeSet();if(push!==false&&!/^\/roblox\/?$/.test(location.pathname))history.pushState(null,'','/roblox/');
  root.classList.add('on');exRender();tabsRender();edShow();showStart(!P.started);setView(innerWidth<900?'ex':'ed');runBtn();loop();setTimeout(vpResize,60);
  if(!$('#rbOo').childElementCount)out('Simulator Luau siap. Tekan Jalankan, atau Ctrl+Enter di editor.','s')},
 close(){if(!root)return;stop();root.classList.remove('on');closeMenu();cancelAnimationFrame(raf);if(/^\/roblox/.test(location.pathname))history.pushState(null,'','/dash')},
 isOpen:()=>!!root&&root.classList.contains('on')};
{const o0=api.open;api.open=function(p){if(window.hkaFeat2&&window.hkaFeat2('roblox'))return;return o0.call(api,p)}}
window.hkaRoblox=api;
addEventListener('popstate',()=>{if(/^\/roblox/.test(location.pathname)){if(!api.isOpen())api.open(false)}else if(api.isOpen()){stop();root.classList.remove('on');closeMenu()}});
if(/^\/roblox/.test(location.pathname))(function t(n){const w=window.hkaFeat2&&window.hkaFeat2('roblox');if(w==='wait'&&n<40)return setTimeout(()=>t(n+1),250);api.open(false)})(0);
})();
