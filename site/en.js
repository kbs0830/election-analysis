/* 英文版：把資料裡的中文名稱（地名、政黨、候選人、公投題目）在畫面上換成英文。頁面自己的句子在產生線上版時就換好了（src/i18n.py）。
   資料、網址參數、程式裡的鍵都還是中文，所以兩種語言的連結與數字完全一樣。查不到官方英文的名字（多數候選人、小黨）保留原文，標 lang="zh-Hant"。
   window.NAMES 由 make_public.py 寫進來；里名另外一個檔，畫面上出現里名才載入。 */
(()=>{
const N=window.NAMES,W=new Map(Object.entries(N.word)),V=new Map(),memo=new Map(),HAN=/[\u3400-\u9fff\uf900-\ufaff]/,ANY=/[\u3000-\u303f\u3400-\u9fff\uf900-\ufaff\uff01-\uff5e]/;
const TOWN=new Map(Object.entries(N.town)),BASE=new Map(Object.entries(N.town).filter(([k])=>k.length>2).map(([k,v])=>[k.slice(0,-1),v.replace(/ \w+$/,"")]));
const KIND={"鄉":"Township","鎮":"Township","市":"City","區":"District"},COUNTY=Object.keys(N.county);
const town=s=>TOWN.get(s)??(BASE.has(s.slice(0,-1))&&KIND[s.at(-1)]?`${BASE.get(s.slice(0,-1))} ${KIND[s.at(-1)]}`:undefined);   // 升格前的「板橋市」用現在的拼法加當時的層級
const village=s=>{const v=V.get(s);if(v)return v+" Village";if(/.[村里]$/.test(s))want();return undefined};
/* 「高雄市左營區福山里」→ Fushan Village, Zuoying District, Kaohsiung City */
function place(s){
  const c=COUNTY.find(c=>s.startsWith(c)),tail=c?", "+N.county[c]:"",r=c?s.slice(c.length):s;if(c&&!r)return N.county[c];
  const one=town(r)??BASE.get(r)??village(r);if(one)return one+tail;
  for(let i=2;i<=4&&i<r.length-1;i++){const t=town(r.slice(0,i))??BASE.get(r.slice(0,i)),v=t&&village(r.slice(i));if(v)return`${v}, ${t}${tail}`}
  return undefined}
const MAX=Math.max(...[...W.keys()].filter(k=>k.length<20).map(k=>k.length));
function run(s){   // 一段連續的中文：整段查得到才換；拆開查時每一塊都要查得到，不然整段留原文（人名裡可能有地名的字）
  const one=W.get(s)??place(s);if(one)return one;
  const out=[];for(let i=0;i<s.length;){let n=Math.min(MAX,s.length-i),t;for(;n>1;n--){const x=s.slice(i,i+n);t=W.get(x)??place(x);if(t)break}if(!t)return s;out.push(t);i+=n}
  return out.join(" ")}
const MARK={"（":" (","）":") ","，":", ","、":", ","。":". ","：":": ","；":"; ","「":"“","」":"”","『":"‘","』":"’","｜":" | ","？":"? ","！":"! ","／":"/","＝":"=","　":" "};
function tr(s){
  if(typeof s!=="string"||!ANY.test(s))return s;let t=memo.get(s);if(t!==undefined)return t;
  const k=s.trim();t=W.get(k);
  if(t!==undefined)t=s.replace(k,()=>t);
  else{t=s.replace(/第 ?(\d+) ?選區/g,"District $1").replace(/公投第 ?(\d+) ?案/g,"Referendum No. $1");for(const [a,b] of LONG)if(t.includes(a))t=t.replaceAll(a,b);
    t=t.replace(/[\u3400-\u9fff\uf900-\ufaff\ue000-\uf8ff]+/g,(x,i,all)=>{const y=run(x);if(y===x)return x;return(/[A-Za-z0-9%)]/.test(all[i-1]??"")?" ":"")+y+(/[A-Za-z0-9(]/.test(all[i+x.length]??"")?" ":"")});
    if(/[\u3000-\u303f\uff01-\uff5e]/.test(t))t=t.replace(/[\u3000-\u303f\uff01-\uff5e]/g,c=>MARK[c]??c).replace(/ {2,}/g," ").replace(/ +([),.;:?!”])/g,"$1").replace(/([(“]) +/g,"$1").replace(/ $/,"")}
  if(memo.size>60000)memo.clear();memo.set(s,t);return t}
const LONG=Object.entries(N.word).filter(([k])=>/[^\u3400-\u9fff]/.test(k)||k.length>=20).sort((a,b)=>b[0].length-a[0].length);

const TWIN=/^(Hsinchu|Chiayi) (City|County)$/;   // 市跟縣同名，不能只留名字
const short=s=>{const t=tr(s);return t===s?t:TWIN.test(t)?t.replace("County","Co."):t.replace(/ (Village|District|Township|City|County|County \(Matsu\))$/,"")};   // 地圖上的字：地方小，只寫名字

/* ---- 畫面：內容一變就換，在瀏覽器畫出來之前完成 ---- */
const ATTR=["aria-label","title","placeholder","alt"],SKIP=new Set(["SCRIPT","STYLE","CODE"]);
function text(n){const p=n.parentElement,s=n.data;if(!p||SKIP.has(p.tagName)||!ANY.test(s))return;
  if(p.localName==="option"&&!p.hasAttribute("value"))p.setAttribute("value",p.value);   // 沒寫 value 的選項，值就是文字：換字之前先固定下來
  const t=p.localName==="text"?short(s):tr(s);if(t!==s)n.data=t;const own=HAN.test(t)&&!/[A-Za-z]{2}/.test(t);if(own&&!p.lang)p.lang="zh-Hant";else if(!own&&p.lang==="zh-Hant")p.removeAttribute("lang")}
function attrs(e){for(const a of ATTR){const s=e.getAttribute(a);if(s&&ANY.test(s)){const t=tr(s);if(t!==s)e.setAttribute(a,t)}}}
function walk(n){if(n.nodeType===3){text(n);return}if(n.nodeType!==1)return;attrs(n);const w=document.createTreeWalker(n,5);for(let x;x=w.nextNode();)x.nodeType===3?text(x):attrs(x)}
new MutationObserver(l=>{for(const m of l)if(m.type==="childList")m.addedNodes.forEach(walk);else if(m.type==="attributes")attrs(m.target);else text(m.target)}).observe(document.documentElement,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:ATTR});

/* ---- 里名：出現才載入，載入後把畫面重換一次 ---- */
let got;
function want(){if(got||!N.src)return;got=true;const s=document.createElement("script");s.src=N.src;s.integrity=N.sri;s.onerror=()=>{got=false;s.remove()};document.head.append(s)}
window.EN_VILLAGES=x=>{for(const [k,v] of Object.entries(x))V.set(k,v);memo.clear();document.querySelectorAll("[lang=zh-Hant]").forEach(e=>e.removeAttribute("lang"));walk(document.body);document.dispatchEvent(new Event("prefs"))};

const bare=s=>s.toLowerCase().replace(/[\s'’,.()-]/g,"");
window.EN={tr,short,
  at(s,q){const i=s.indexOf(q);return i>=0?i:bare(tr(s)).indexOf(bare(q)||"\0")},   // 搜尋：中文、羅馬拼音都找得到
  spec(x){   // 存圖與表格：同一套名稱；表格裡查不到英文的名字保留原文
    if(typeof x==="string")return tr(x);if(Array.isArray(x))return x.map(EN.spec);
    if(x&&Object.getPrototypeOf(x)===Object.prototype)return Object.fromEntries(Object.entries(x).map(([k,v])=>[k,k==="file"?tr(v).replace(/[\s,]+/g,"-"):EN.spec(v)]));return x}};
document.addEventListener("DOMContentLoaded",()=>{const f=window.exportSpec;if(f)window.exportSpec=()=>EN.spec(f())});
})();
