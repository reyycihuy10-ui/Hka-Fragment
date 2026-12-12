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
const ICON={"script": "data:image/png;base64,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", "localscript": "data:image/png;base64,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", "modulescript": "data:image/png;base64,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"};
const $=(s,r)=>(r||document).querySelector(s),$$=(s,r)=>[...(r||document).querySelectorAll(s)];
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const LS='hka_rbx';
const SVC=['Workspace','ReplicatedFirst','ReplicatedStorage','ServerScriptService','ServerStorage','StarterGui','StarterPack','StarterPlayer'];
let seq=0;const nid=()=>'n'+Date.now().toString(36)+(seq++).toString(36);
const mkSvc=()=>SVC.map(n=>({id:nid(),cls:n,name:n,x:n==='StarterPlayer',kids:n==='StarterPlayer'?[{id:nid(),cls:'StarterPlayerScripts',name:'StarterPlayerScripts',x:true,kids:[]},{id:nid(),cls:'StarterCharacterScripts',name:'StarterCharacterScripts',kids:[]}]:[]}));
const FIXED=new Set([...SVC,'StarterPlayerScripts','StarterCharacterScripts']);
const SCR=new Set(['Script','LocalScript','ModuleScript']);
const DEF={Script:'print("Hello world!")',LocalScript:'print("Hello world!")',ModuleScript:'local module = {}\n\nreturn module'};
let P=null;
function load(){try{const j=JSON.parse(localStorage.getItem(LS)||'null');if(j&&Array.isArray(j.tree)){P=j;P.open=P.open||[];return}}catch(e){}P={name:'Proyek Roblox',tree:mkSvc(),open:[],cur:null,sel:null,started:false}}
let svT=0;const save=()=>{clearTimeout(svT);svT=setTimeout(()=>{try{localStorage.setItem(LS,JSON.stringify(P))}catch(e){}},350)};
function walk(list,fn,par){for(const n of list){if(fn(n,par)===false)return false;if(n.kids&&walk(n.kids,fn,n)===false)return false}}
const find=id=>{let r=null;walk(P.tree,(n,p)=>{if(n.id===id){r={n,p};return false}});return r};
const pathOf=id=>{const a=[];(function f(list,acc){for(const n of list){if(n.id===id){a.push(...acc,n.name);return true}if(f(n.kids||[],[...acc,n.name]))return true}return false})(P.tree,[]);return a.join('.')};
const svcNode=cls=>P.tree.find(n=>n.cls===cls);
const defHome=cls=>cls==='Script'?svcNode('ServerScriptService'):cls==='LocalScript'?svcNode('StarterPlayer').kids[0]:svcNode('ReplicatedStorage');
const ico=cls=>SCR.has(cls)?'<img class="ri" src="'+ICON[cls.toLowerCase()]+'" alt="" width="18" height="18">':'<svg class="ri rf" viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d="M2.5 5.5a1.5 1.5 0 0 1 1.5-1.5h3.6l1.7 1.8H16a1.5 1.5 0 0 1 1.5 1.5v7.7a1.5 1.5 0 0 1-1.5 1.5H4a1.5 1.5 0 0 1-1.5-1.5z" fill="currentColor" opacity=".78"/></svg>';

/* ---------- CSS ---------- */
const CSS=`
#rbx{position:fixed;inset:0;z-index:90;display:none;flex-direction:column;background:var(--bg,var(--card,#fff));color:var(--t1,#15171c);font:13.5px/1.45 var(--ui,system-ui,sans-serif);--rb-line:var(--hl,#e4e6ea);--rb-mute:var(--t2,#667085);--rb-acc:var(--pr,#2f6df6);--rb-tray:var(--tray,#f1f3f6);--rb-card:var(--card,#fff);--rb-er:var(--er,#d92d20);--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;padding-top:env(safe-area-inset-top,0)}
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
.rbm{position:relative;flex:1;min-height:0;display:grid;grid-template-columns:260px minmax(0,1fr);grid-template-rows:minmax(0,1fr) 200px;grid-template-areas:"ex mid" "ex out"}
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
@media(max-width:899px){
 .rbm{grid-template-columns:100%;grid-template-rows:minmax(0,1fr) 54px;grid-template-areas:"mid" "nav"}
 #rbEx,#rbOut{grid-area:mid;display:none;border:0}#rbMid{grid-area:mid;display:none}
 #rbx[data-v=ex] #rbEx,#rbx[data-v=out] #rbOut,#rbx[data-v=ed] #rbMid,#rbx[data-v=vp] #rbMid{display:flex}
 .rbs{bottom:calc(54px + env(safe-area-inset-bottom,0px))}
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
let root,R=null,raf=0,view='ex',mid='ed',dirty=true,outLines=[],menuEl=null,chkT=0;
const lum=()=>{const c=getComputedStyle(document.body).backgroundColor.match(/\d+/g)||[255,255,255];return (0.299*c[0]+0.587*c[1]+0.114*c[2])/255};
function build(){
 if(root)return;
 const st=document.createElement('style');st.id='rbxCss';st.textContent=CSS;document.head.appendChild(st);
 root=document.createElement('div');root.id='rbx';root.setAttribute('role','dialog');root.setAttribute('aria-label','Roblox');root.dataset.v='ex';
 root.innerHTML=`
<div class="rbh">
 <button class="rbb" id="rbBack" aria-label="Kembali ke Hka"><svg viewBox="0 0 20 20" width="16" height="16"><path d="M12 4l-6 6 6 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
 <h1>Roblox</h1>
 <button class="rbb run" id="rbRun"></button>
 <button class="rbb" id="rbTpl">Template lobi</button>
 <button class="rbb" id="rbExp">Ekspor</button>
 <button class="rbb" id="rbImp">Impor</button>
 <input type="file" id="rbFile" multiple accept=".rbxlx,.rbxmx,.xml,.lua,.luau,.txt,.json" hidden>
 <span class="rbsp"></span>
 <button class="rbb" id="rbNew">Proyek baru</button>
</div>
<div class="rbm">
 <aside id="rbEx" aria-label="Explorer"><div class="rbtool" id="rbTool"></div><div id="rbTree" role="tree"></div></aside>
 <section id="rbMid">
  <div class="rbtabs" id="rbTabs"></div>
  <div class="rbpane on" id="rbPed"><div class="rbe" id="rbE"><div class="gut" id="rbG"></div><div class="stk"><pre id="rbHl" aria-hidden="true"></pre><textarea id="rbTa" spellcheck="false" autocapitalize="off" autocomplete="off" wrap="off" aria-label="Kode Luau"></textarea></div></div><div class="rbst" id="rbSt"></div></div>
  <div class="rbpane" id="rbPvp"><canvas id="rbVp" tabindex="0" aria-label="Tampilan 3D simulasi"></canvas><div class="rbvh"><span id="rbVi"></span><button class="rbb" id="rbCam">Reset kamera</button></div></div>
 </section>
 <section id="rbOut" aria-label="Output"><div class="rbtool"><b style="padding:4px 6px">Output</b><span class="rbsp"></span><button class="rbb" id="rbClr">Bersihkan</button></div><div class="rbo" id="rbOo" role="log" aria-live="off"></div></section>
 <div class="rbs" id="rbStart" hidden></div>
 <nav class="rbn" id="rbNav"><button data-v="ex">Explorer</button><button data-v="ed">Editor</button><button data-v="vp">3D</button><button data-v="out">Output</button></nav>
</div>`;
 document.body.appendChild(root);
 bind();
}
function themeSet(){root.dataset.th=lum()<0.5?'dark':'light'}

/* ---------- explorer ---------- */
function rowsOf(list,d,out){for(const n of list){out.push([n,d]);if(n.x&&n.kids.length)rowsOf(n.kids,d+1,out)}return out}
function exRender(){
 const T=$('#rbTree'),rows=rowsOf(P.tree,0,[]);
 T.innerHTML=rows.map(([n,d])=>`<button class="rbr${n.dis?' off':''}" role="treeitem" data-id="${n.id}" aria-selected="${P.sel===n.id}" ${n.kids.length?`aria-expanded="${!!n.x}"`:''} style="padding-left:${6+d*16}px"><span class="ar${n.x?' o':''}" data-ar>${n.kids.length?'<svg viewBox="0 0 10 10"><path d="M3 1l4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>':''}</span>${ico(n.cls)}<span class="nm">${esc(n.name)}</span></button>`).join('');
 toolRender()}
function toolRender(){
 const s=P.sel&&find(P.sel),n=s&&s.n,fx=n&&FIXED.has(n.cls),isS=n&&SCR.has(n.cls);
 const b=(id,t,dis)=>`<button class="rbb" id="${id}"${dis?' disabled':''}>${t}</button>`;
 $('#rbTool').innerHTML=b('rbAdd','Tambah')+b('rbRn','Nama',!n||fx)+b('rbDup','Salin',!n||fx)+b('rbDis',n&&n.dis?'Aktifkan':'Matikan',!isS)+b('rbMv','Pindah',!n||fx)+b('rbDel','Hapus',!n||fx)}
function openAnc(id){(function f(list,acc){for(const n of list){if(n.id===id){acc.forEach(a=>a.x=true);return true}if(f(n.kids||[],[...acc,n]))return true}return false})(P.tree,[])}
function select(id,openEd){P.sel=id;const f=find(id);if(f&&SCR.has(f.n.cls)&&openEd!==false){if(!P.open.includes(id))P.open.push(id);P.cur=id;edShow()}exRender();tabsRender();save()}
function addNode(parent,cls){
 const n={id:nid(),cls,name:cls,kids:[]};if(SCR.has(cls)){n.src=DEF[cls];if(cls==='Script')n.rc='Legacy'}
 parent.kids.push(n);parent.x=true;P.started=true;showStart(false);return n}
function addMenu(btn){
 const f=P.sel&&find(P.sel);const par=f?f.n:null;
 const items=['Script','LocalScript','ModuleScript','Folder'].map(c=>({label:c,icon:ico(c),fn:()=>{const t=par||defHome(c);const n=addNode(t,c);select(n.id);setView('ed')}}));
 menu(btn,items,par?('Tambah di '+par.name):'Tambah di lokasi bawaan')}
function menu(anchor,items,title){
 closeMenu();const m=document.createElement('div');m.className='rbmenu';m.setAttribute('role','menu');
 m.innerHTML=(title?`<small style="display:block;padding:4px 10px">${esc(title)}</small>`:'')+items.map((it,i)=>`<button role="menuitem" data-i="${i}">${it.icon||''}<span>${esc(it.label)}</span>${it.sub?`<small>${esc(it.sub)}</small>`:''}</button>`).join('');
 document.body.appendChild(m);const r=anchor.getBoundingClientRect();const mw=m.offsetWidth,mh=m.offsetHeight;
 m.style.left=Math.max(6,Math.min(r.left,innerWidth-mw-6))+'px';m.style.top=Math.min(r.bottom+4,innerHeight-mh-6)+'px';
 m.onclick=e=>{const b=e.target.closest('button');if(!b)return;const it=items[+b.dataset.i];closeMenu();it.fn()};menuEl=m;
 setTimeout(()=>document.addEventListener('pointerdown',outside,true),0)}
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
 walk(P.tree,n=>{if(n.cls==='Script'||n.cls==='LocalScript'||n.cls==='ModuleScript'||n.cls==='Folder'||FIXED.has(n.cls)){if(!inside(f.n,n.id))items.push({label:n.name,sub:pathOf(n.id),icon:ico(n.cls),fn:()=>{const src=f.p?f.p.kids:P.tree;src.splice(src.indexOf(f.n),1);n.kids.push(f.n);n.x=true;exRender();save()}})}});
 menu(btn,items,'Pindahkan "'+f.n.name+'" ke')}
function delNode(){const f=find(P.sel);if(!f||FIXED.has(f.n.cls))return;
 const sub=[];walk([f.n],n=>{sub.push(n.id)});if(f.n.kids.length&&!confirm('Hapus "'+f.n.name+'" beserta '+(sub.length-1)+' isi di dalamnya?'))return;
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
function toTree(list){return list.map(n=>({cls:n.cls,name:n.name,src:n.src,dis:n.dis,rc:n.rc,kids:toTree(n.kids||[])}))}
function runBtn(){const b=$('#rbRun');b.classList.toggle('stop',!!R);b.innerHTML=R?'<svg viewBox="0 0 16 16" width="13" height="13"><rect x="2" y="2" width="12" height="12" rx="2" fill="currentColor"/></svg>Hentikan':'<svg viewBox="0 0 16 16" width="13" height="13"><path d="M3 2l11 6-11 6z" fill="currentColor"/></svg>Jalankan'}
function run(){
 if(R){stop();return}
 if(!window.HkaRbx){out('Mesin Roblox belum termuat. Muat ulang halaman.','e');return}
 P.started=true;showStart(false);
 R=HkaRbx.create({print:(t,k,T)=>out(t,k==='warn'?'w':'',T&&T.chunk&&T.line?T.chunk+':'+T.line:''),error:(e,th)=>out(HkaLuau.tostr(e),'e')});
 out('Simulasi dimulai','s');
 try{R.build(toTree(P.tree));R.start()}catch(e){out('Gagal memulai: '+(e.value||e.message),'e');R=null}
 runBtn();dirty=true;loop()}
function stop(){if(!R)return;try{R.stop()}catch(e){}R=null;out('Simulasi dihentikan','s');runBtn();dirty=true;vpDraw()}
function loop(){cancelAnimationFrame(raf);const f=()=>{if(!root.classList.contains('on'))return;if(R){try{R.frame()}catch(e){out('Error internal: '+e.message,'e')}}if(R||dirty){if(vpVisible())vpDraw();dirty=false}raf=requestAnimationFrame(f)};raf=requestAnimationFrame(f)}

/* ---------- viewport 3D (z-buffer perangkat lunak) ---------- */
const cam={yaw:0.78,pitch:0.42,d:70,t:[0,4,0]};const camDef=()=>{cam.yaw=0.78;cam.pitch=0.42;cam.d=70;cam.t=[0,4,0];dirty=true};
let W=0,H=0,ctx2=null,img=null,px32=null,zb=null,sky=null;
const vpVisible=()=>{const c=$('#rbVp');return c&&c.offsetParent!==null};
function vpResize(){const c=$('#rbVp');if(!c)return;const r=c.getBoundingClientRect();if(r.width<2)return;let s=Math.min(window.devicePixelRatio||1,1.25);if(r.width*r.height*s*s>1.3e6)s=Math.sqrt(1.3e6/(r.width*r.height));
 W=Math.max(2,Math.round(r.width*s));H=Math.max(2,Math.round(r.height*s));c.width=W;c.height=H;ctx2=c.getContext('2d');img=ctx2.createImageData(W,H);px32=new Uint32Array(img.data.buffer);zb=new Float32Array(W*H);
 sky=new Uint32Array(H);const dark=root.dataset.th==='dark';for(let y=0;y<H;y++){const t=y/H;const a=dark?[28,40,64]:[142,190,232],b=dark?[58,74,104]:[214,232,247];const r_=a[0]+(b[0]-a[0])*t,g=a[1]+(b[1]-a[1])*t,bb=a[2]+(b[2]-a[2])*t;sky[y]=(255<<24)|(bb<<16)|(g<<8)|r_}
 dirty=true}
const GEO={};
GEO.block={v:[[-1,-1,-1],[1,-1,-1],[1,1,-1],[-1,1,-1],[-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1]].map(a=>a.map(x=>x/2)),f:[[0,1,2,3],[4,5,6,7],[0,1,5,4],[3,2,6,7],[0,3,7,4],[1,2,6,5]]};
GEO.wedge={v:[[-.5,-.5,-.5],[.5,-.5,-.5],[.5,-.5,.5],[-.5,-.5,.5],[-.5,.5,.5],[.5,.5,.5]],f:[[0,1,2,3],[3,2,5,4],[0,1,5,4],[0,3,4],[1,2,5]]};
(function(){const N=20,v=[],f=[];for(let i=0;i<N;i++){const a=i/N*Math.PI*2,y=Math.cos(a)*.5,z=Math.sin(a)*.5;v.push([-.5,y,z],[.5,y,z])}
 for(let i=0;i<N;i++){const j=(i+1)%N;f.push([i*2,i*2+1,j*2+1,j*2])}f.push(Array.from({length:N},(_,i)=>i*2));f.push(Array.from({length:N},(_,i)=>i*2+1));GEO.cyl={v,f}})();
function camBasis(){
 const kc=window.HkaRbx&&R&&R.camera;
 if(kc&&kc.props.get('CameraType')&&kc.props.get('CameraType').n==='Scriptable'){const cf=kc.props.get('CFrame');return {p:cf.p,r:[cf.r[0],cf.r[3],cf.r[6]],u:[cf.r[1],cf.r[4],cf.r[7]],f:[-cf.r[2],-cf.r[5],-cf.r[8]],fov:(kc.props.get('FieldOfView')||70)*Math.PI/180}}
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
   const n=[B.r[0]*dx+B.u[0]*dy-B.f[0]*nz,B.r[1]*dx+B.u[1]*dy-B.f[1]*nz,B.r[2]*dx+B.u[2]*dy-B.f[2]*nz];const l=neon?1:0.42+0.58*Math.max(0,n[0]*LD[0]+n[1]*LD[1]+n[2]*LD[2]);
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
  const l=neon?1:0.42+0.58*Math.max(0,n[0]*LD[0]+n[1]*LD[1]+n[2]*LD[2]);
  poly(fi.map(i=>toV(wv[i])),pack(Math.min(255,base[0]*l),Math.min(255,base[1]*l),Math.min(255,base[2]*l)),al,B,f)}}
function vpDraw(){
 const c=$('#rbVp');if(!c||!vpVisible())return;if(!ctx2||c.width<2||W!==c.width)vpResize();if(!ctx2)return;
 for(let y=0;y<H;y++)px32.fill(sky[y],y*W,y*W+W);zb.fill(0);
 const B=camBasis(),f=(H/2)/Math.tan(B.fov/2);
 const parts=R?R.parts():[];let n=0;
 for(const pass of [false,true]){
  const list=pass?parts.slice().sort((a,b)=>{const da=a.props.get('CFrame').p,db=b.props.get('CFrame').p;return Math.hypot(db[0]-B.p[0],db[1]-B.p[1],db[2]-B.p[2])-Math.hypot(da[0]-B.p[0],da[1]-B.p[1],da[2]-B.p[2])}):parts;
  for(const p of list){if(!pass)n++;partDraw(p,B,f,pass)}}
 ctx2.putImageData(img,0,0);
 // sumbu asal (0,0,0): X merah, Y hijau, Z biru
 const pr=v=>{const q=[v[0]-B.p[0],v[1]-B.p[1],v[2]-B.p[2]],x=q[0]*B.r[0]+q[1]*B.r[1]+q[2]*B.r[2],y=q[0]*B.u[0]+q[1]*B.u[1]+q[2]*B.u[2],z=q[0]*B.f[0]+q[1]*B.f[1]+q[2]*B.f[2];return z>0.1?[W/2+x/z*f,H/2-y/z*f]:null};
 const o=pr([0,0,0]);if(o){ctx2.lineWidth=2;for(const [d,col] of [[[5,0,0],'#e5484d'],[[0,5,0],'#30a46c'],[[0,0,5],'#3e63dd']]){const e=pr(d);if(e){ctx2.strokeStyle=col;ctx2.beginPath();ctx2.moveTo(o[0],o[1]);ctx2.lineTo(e[0],e[1]);ctx2.stroke()}}}
 if(!n){ctx2.fillStyle=root.dataset.th==='dark'?'rgba(255,255,255,.75)':'rgba(20,30,50,.7)';ctx2.font='600 '+Math.round(14*(W/Math.max(300,c.clientWidth)))+'px system-ui,sans-serif';ctx2.textAlign='center';ctx2.fillText(R?'Belum ada Part. Script belum membuat apa pun.':'Belum ada Part. Jalankan, lalu script yang membuatnya.',W/2,H*0.52)}
 $('#rbVi').textContent=(R?'Berjalan · ':'Berhenti · ')+n+' Part'}
function vpBind(){
 const c=$('#rbVp'),ptr=new Map();let last=null;
 c.addEventListener('pointerdown',e=>{c.focus();c.setPointerCapture(e.pointerId);ptr.set(e.pointerId,{x:e.clientX,y:e.clientY,b:e.button,sh:e.shiftKey});c.style.cursor='grabbing';if(R)R.input('mouse','MouseButton'+(e.button===2?2:1),true)});
 c.addEventListener('pointermove',e=>{const r=c.getBoundingClientRect();if(R){R.mx=e.clientX-r.left;R.my=e.clientY-r.top}const p=ptr.get(e.pointerId);if(!p)return;
  if(ptr.size===2){const o=[...ptr.entries()].find(([k])=>k!==e.pointerId)[1];const d0=Math.hypot(p.x-o.x,p.y-o.y),nx=e.clientX,ny=e.clientY,d1=Math.hypot(nx-o.x,ny-o.y);cam.d=Math.min(1500,Math.max(2,cam.d*(d0/(d1||1))))}
  else{const dx=e.clientX-p.x,dy=e.clientY-p.y;if(p.b===2||p.sh||e.shiftKey){const B=camBasis(),s=cam.d*0.0016;for(let i=0;i<3;i++)cam.t[i]+=(-B.r[i]*dx+B.u[i]*dy)*s}else{cam.yaw-=dx*0.006;cam.pitch=Math.max(-1.5,Math.min(1.5,cam.pitch+dy*0.006))}}
  p.x=e.clientX;p.y=e.clientY;dirty=true});
 const up=e=>{ptr.delete(e.pointerId);if(!ptr.size)c.style.cursor='grab';if(R)R.input('mouse','MouseButton'+(e.button===2?2:1),false)};
 c.addEventListener('pointerup',up);c.addEventListener('pointercancel',up);c.addEventListener('contextmenu',e=>e.preventDefault());
 c.addEventListener('wheel',e=>{e.preventDefault();cam.d=Math.min(1500,Math.max(2,cam.d*Math.exp(e.deltaY*0.0012)));dirty=true},{passive:false});
 const kn=e=>{const m={ArrowUp:'Up',ArrowDown:'Down',ArrowLeft:'Left',ArrowRight:'Right',Space:'Space',Enter:'Return',Escape:'Escape',Tab:'Tab',Backspace:'Backspace',ShiftLeft:'LeftShift',ShiftRight:'RightShift',ControlLeft:'LeftControl',ControlRight:'RightControl',AltLeft:'LeftAlt',AltRight:'RightAlt'};
  if(m[e.code])return m[e.code];if(/^Key[A-Z]$/.test(e.code))return e.code[3];const d=e.code.match(/^Digit(\d)$/);return d?['Zero','One','Two','Three','Four','Five','Six','Seven','Eight','Nine'][+d[1]]:null};
 c.addEventListener('keydown',e=>{const k=kn(e);if(R&&k){e.preventDefault();if(!e.repeat)R.input('key',k,true)}});
 c.addEventListener('keyup',e=>{const k=kn(e);if(R&&k)R.input('key',k,false)});
 new ResizeObserver(()=>{if(root.classList.contains('on'))vpResize()}).observe(c.parentElement)}

/* ---------- ekspor / impor ---------- */
const xe=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
const cd=s=>'<![CDATA['+String(s).replace(/\]\]>/g,']]]]><![CDATA[>')+']]>';
let ref=0;const rf=()=>'RBX'+(++ref).toString(16).toUpperCase().padStart(8,'0');
function xItem(n,ind,svcAsFolder){
 const cls=svcAsFolder&&FIXED.has(n.cls)?'Folder':n.cls,t='\t'.repeat(ind);
 let pr='\t'.repeat(ind+2)+`<string name="Name">${xe(n.name)}</string>\n`;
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
<button class="rbcard" data-new="Script"><img src="${ICON.script}" alt=""><b>Script</b><small>Jalan di server. Masuk ke ServerScriptService.</small></button>
<button class="rbcard" data-new="LocalScript"><img src="${ICON.localscript}" alt=""><b>LocalScript</b><small>Jalan di klien pemain. Masuk ke StarterPlayerScripts.</small></button>
<button class="rbcard" data-new="ModuleScript"><img src="${ICON.modulescript}" alt=""><b>ModuleScript</b><small>Kode yang dipakai ulang lewat require. Masuk ke ReplicatedStorage.</small></button></div>
<h3>Lainnya</h3><div class="rbrow"><button class="rbb" data-a="tpl">Template lobi 3D (3 script)</button><button class="rbb" data-a="imp">Impor dari Roblox Studio</button></div>
<h3>Yang bisa dan tidak bisa dites di sini</h3>
<ul><li>Script dijalankan oleh interpreter Luau buatan Hka. Hasilnya meniru perilaku Roblox, tapi bukan mesin Roblox asli.</li><li>Part, Model, sinyal, TweenService, Raycast sederhana, RemoteEvent lokal, dan require bisa dites. Part hanya muncul bila script yang membuatnya.</li><li>Tidak ada fisika, karakter, jaringan, dan layar GUI. Part tidak jatuh dan Touched tidak terpicu.</li><li>Ekspor .rbxlx berisi struktur Explorer dan kode script. Buka di Roblox Studio untuk tes yang sebenarnya.</li></ul>`}

/* ---------- ikat event ---------- */
function bind(){
 $('#rbBack').onclick=()=>api.close();
 $('#rbRun').onclick=run;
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
  if(b.id==='rbAdd')addMenu(b);else if(b.id==='rbRn')renameInline(P.sel);
  else if(b.id==='rbDup'){const f=find(P.sel);if(f){const c=dupNode(f.n);c.name=f.n.name;(f.p?f.p.kids:P.tree).splice((f.p?f.p.kids:P.tree).indexOf(f.n)+1,0,c);exRender();save()}}
  else if(b.id==='rbDis'){const f=find(P.sel);if(f){f.n.dis=!f.n.dis;exRender();save()}}
  else if(b.id==='rbMv')ctxMove(b);else if(b.id==='rbDel')delNode()};
 $('#rbTree').onclick=e=>{const r=e.target.closest('.rbr');if(!r)return;const f=find(r.dataset.id);if(!f)return;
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
window.hkaRoblox=api;
addEventListener('popstate',()=>{if(/^\/roblox/.test(location.pathname)){if(!api.isOpen())api.open(false)}else if(api.isOpen()){stop();root.classList.remove('on');closeMenu()}});
if(/^\/roblox/.test(location.pathname))setTimeout(()=>api.open(false),0);
})();
