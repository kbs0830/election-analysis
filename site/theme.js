/* 深淺色與色盲友善，四頁共用。放在 <head> 最前面，畫面出來前就決定顏色，不會閃一下白。make_public.py 會把這個檔和 theme.css 直接寫進頁面。
   預設跟著系統；按過按鈕就記住（localStorage）。改變時送出 prefs 事件，各頁重畫。色盲模式：換一組色盲模擬下分得開的顏色，另外加網紋。數值檢查在 tests/test_theme.py */
(()=>{
/* 線上版的安全規則（deploy/_headers 的 trusted-types）：頁面每次寫入 innerHTML 或載入程式檔都會先經過這裡，不合格就丟出錯誤、不寫進去。
   名字叫 default 是瀏覽器的規定，這樣各頁照平常寫就好，新的頁面也會自動檢查。直接開檔案時沒有安全規則，不會經過這裡 */
const BAD=/<\/?(?:script|iframe|object|embed|base|meta|link|form)\b|[\s"'/]on[a-z]+\s*=|(?:java|vb)script\s*:|data:\s*text\/html|\ssrcdoc\s*=/i,FILES=/^(?:\.\.\/)?(?:export|search|search-data|villages|bellwether-village|(?:data|station|village)(?:\/[\w-]+)+)\.js(?:\?[\w%=&.-]*)?$/;
const only=(ok,s)=>{if(!ok)throw new TypeError("blocked: "+s.slice(0,80));return s};
/** @type {any} */(window).trustedTypes?.createPolicy("default",{createHTML:s=>only(!BAD.test(s),s),createScriptURL:s=>only(FILES.test(s),s)});
const root=document.documentElement,sys=matchMedia("(prefers-color-scheme: dark)"),mem={};
const get=k=>{if(k in mem)return mem[k];try{return localStorage.getItem(k)}catch{return null}},put=(k,v)=>{try{localStorage.setItem(k,v)}catch{mem[k]=v}};
const nums=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16)),hex=a=>"#"+a.map(v=>Math.round(v).toString(16).padStart(2,"0")).join("");
const lum=h=>{const [r,g,b]=nums(h).map(v=>(v/=255)<=.04045?v/12.92:((v+.055)/1.055)**2.4);return .2126*r+.7152*g+.0722*b};
const contrast=(a,b)=>{const x=lum(a),y=lum(b);return(Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
const mix=(a,b,t)=>{const x=nums(a),y=nums(b);return hex(x.map((v,i)=>v+(y[i]-v)*t))};
const cbrt=Math.cbrt,lab=h=>{const [r,g,b]=nums(h).map(v=>(v/=255)<=.04045?v/12.92:((v+.055)/1.055)**2.4),p=cbrt(.4122214708*r+.5363325363*g+.0514459929*b),q=cbrt(.2119034982*r+.6806995451*g+.1073969566*b),s=cbrt(.0883024619*r+.2817188376*g+.6299787005*b);
  return[.2104542553*p+.793617785*q-.0040720468*s,1.9779984951*p-2.428592205*q+.4505937099*s,.0259040371*p+.7827717662*q-.808675766*s]};
const unlab=(/** @type {number[]} */[L,a,b])=>{const p=(L+.3963377774*a+.2158037573*b)**3,q=(L-.1055613458*a-.0638541728*b)**3,s=(L-.0894841775*a-1.291485548*b)**3;
  return hex([4.0767416621*p-3.3077115913*q+.2309699292*s,-1.2684380046*p+2.6097574011*q-.3413193965*s,-.0041960863*p-.7034186147*q+1.707614701*s].map(v=>Math.min(255,Math.max(0,255*(v<=.0031308?12.92*v:1.055*v**(1/2.4)-.055)))))};
const DARK="#201e1b";   // 深色模式的地圖底色，跟 theme.css 的 --surface 相同
const lift=h=>{let c=h;for(let t=.05;contrast(c,DARK)<4&&t<1;t+=.05)c=mix(h,"#ffffff",t);return c};   // 深色底上看不清楚的顏色調亮
const SAFE={"中國國民黨":"#1f4fa8","民主進步黨":"#d98200","台灣民眾黨":"#38b6c9","無黨籍及未經政黨推薦":"#6b6b6b","親民黨":"#c2448e","新黨":"#efcf3b"};
const KIND={"中國國民黨":"","民主進步黨":"","台灣民眾黨":"diag","無黨籍及未經政黨推薦":"dots","親民黨":"back","新黨":"line"};
const SETS={   // yes／no：公投同意／不同意；seq：弱到強；div：減少到增加；tie：同票；none：沒有資料
  light:{yes:"#2f7d6d",no:"#a5632b",seq:["#dde6ef","#aec5de","#6f96c0","#2d5a8e","#16365c"],div:["#a8560f","#cd8c50","#e8c7a5","#dcd9d2","#c9b8dd","#9673bd","#5f3596"],tie:"#e8d9b0",none:"#d8d5cf",nocmp:"#aaa69d",wait:"#e4e0d8",flat:"#f3f1ed"},
  dark:{yes:"#57b5a1",no:"#dc9a5e",seq:["#2b3747","#3f5a7d","#5681b4","#88b0e0","#d3e5fa"],div:["#f0a35c","#b97636","#6f4c2a","#3f3b36","#544570","#8468b5","#b79bee"],tie:"#6b5a2c","none":"#35322d",nocmp:"#807a70",wait:"#2a2724",flat:"#4a463f"}};
/* 導覽列帶著選好的地方走。here＝"縣市" 或 "縣市/鄉鎮鍵"，只放在網址裡，不存在瀏覽器。
   頁面一打開自己挑的預設地方（例如雙胞胎的大安區）不算選過，不帶走。 */
const from=(()=>{try{return decodeURIComponent(location.search+location.hash)}catch{return""}})();
let here=from.match(/[#&]at=([^&]+)/)?.[1]??"",preset;
const TO={index:(c,t)=>`c=${c}`+(t?`&u=${t}`:""),village:(c,t)=>`c=${c}`+(t?`&t=${t}`:""),redraw:(c,t)=>`c=${c}`+(t?`&at=${c}/${t}`:"")};
const BY_TOWN=new Set(["twins","bellwether","flow","history","model","referendum","profile","local-power","stations"]);   // 這幾頁選了鄉鎮用 t=；其他頁（包含新增的）都讀 at=
const link=(f,at)=>{const n=f.replace(".html",""),[c,t]=at.split("/");return f+(at?"#"+(TO[n]?.(c,t)??(t&&BY_TOWN.has(n)?"t=":"at=")+at):"")};
const carry=()=>document.querySelectorAll(".nav a").forEach(a=>{a.href=link(a.getAttribute("href").split("#")[0],here)});
/** @type {any} */
const P=window.PREF={dark:false,cvd:false,contrast,mix,link,
  party:(name,c)=>{const h=P.cvd&&SAFE[name]||c;return P.dark?lift(h):h},
  tint:(h,s)=>mix(P.dark?DARK:"#ffffff",h,s),   // s 越小越接近底色
  /* 三色混合（OKLab）：w＝三個權重、加起來是 1；三個一樣多時是中間的灰 */
  blend:w=>{const c=P.trio.map(lab),g=lab(P.div[3]),t=Math.min(1,Math.hypot(...w.map(v=>v-1/3))*2.4);return unlab(g.map((v,i)=>v+(c.reduce((s,x,j)=>s+x[i]*w[j],0)-v)*t))},
  kind:name=>!P.cvd||name==null?"":KIND[name]??"grid",
  /* 各頁換地方時呼叫；loose＝這一頁只分到縣市，原本帶著的鄉鎮還在同一個縣市就留著 */
  at(k,loose){if(preset===undefined&&!(k&&from.includes(k.split("/")[0])))preset=k;else if(k!==preset){preset=null;if(!loose||here.split("/")[0]!==k)here=k}carry()},
  /* 「看完整檔案」的連結：k＝縣市/鍵，沒有選鄉鎮就藏起來 */
  file(k,name){P.at(k);const a=/** @type {any} */(document.querySelector("#file"));a.hidden=!k;a.href="profile.html#t="+k;a.textContent=`看${name}的完整檔案 →`},
  ink:c=>lum(c)>.18?"#000000":"#ffffff",
  /* 色塊的 style：顏色加網紋 */
  swatch(name,c){const k=P.kind(name),i=k&&P.ink(c)+"99",l=(a,w)=>`repeating-linear-gradient(${a}deg,#0000 0 ${w}px,${i} ${w}px ${w+1.3}px)`;
    return`background:${{"":"",diag:l(135,2.7),back:l(45,2.7),line:l(0,2.7),grid:l(0,2.7)+","+l(90,2.7),dots:`radial-gradient(${i} 1.1px,#0000 1.4px) 0 0/4px 4px`}[k]}${k?",":""}linear-gradient(${c},${c})`.replace(/^background:linear-gradient\((#\w+),\1\)$/,"background:$1")+(k?`;--k:${k};--c:${c}`:"")},
  /* SVG 填色：每種「網紋＋顏色」一個 pattern；u＝畫面上 1px 等於幾個 viewBox 單位 */
  patterns(id,u=1){const all=new Map(),T=7*u,w=1.4*u;return{
    fill(name,c,k=P.kind(name)){if(!k)return c;const key=k+c;if(!all.has(key))all.set(key,[id+all.size,k,c]);return`url(#${all.get(key)[0]})`},
    defs:()=>all.size?"<defs>"+[...all.values()].map(([n,k,c])=>{const i=P.ink(c),L=(a,b,x,y)=>`<line x1="${a*T}" y1="${b*T}" x2="${x*T}" y2="${y*T}" stroke="${i}" stroke-opacity=".6" stroke-width="${w}"/>`;
      return`<pattern id="${n}" width="${T}" height="${T}" patternUnits="userSpaceOnUse"><rect width="${T}" height="${T}" fill="${c}"/>${{diag:L(-.5,.5,.5,-.5)+L(0,1,1,0)+L(.5,1.5,1.5,.5),back:L(-.5,.5,.5,1.5)+L(0,0,1,1)+L(.5,-.5,1.5,.5),line:L(0,.5,1,.5),grid:L(0,.5,1,.5)+L(.5,0,.5,1),dots:`<circle cx="${T/2}" cy="${T/2}" r="${1.5*u}" fill="${i}" fill-opacity=".6"/>`}[k]}</pattern>`}).join("")+"</defs>":""}},
  /* 畫布用的網紋（透明底），dpr＝畫布像素比 */
  canvas(g,k,ink,dpr){const T=Math.round(7*dpr),c=document.createElement("canvas");c.width=c.height=T;const x=c.getContext("2d");x.strokeStyle=x.fillStyle=ink;x.globalAlpha=.6;x.lineWidth=1.3*dpr;x.beginPath();
    const L=(a,b,p,q)=>{x.moveTo(a*T,b*T);x.lineTo(p*T,q*T)};
    if(k==="diag"){L(-.5,.5,.5,-.5);L(0,1,1,0);L(.5,1.5,1.5,.5)}else if(k==="back"){L(-.5,.5,.5,1.5);L(0,0,1,1);L(.5,-.5,1.5,.5)}else if(k==="dots")x.arc(T/2,T/2,1.4*dpr,0,7);else{L(0,.5,1,.5);if(k==="grid")L(.5,0,.5,1)}
    k==="dots"?x.fill():x.stroke();return g.createPattern(c,"repeat")}};
function apply(){const t=get("theme");P.dark=t==="dark"||t!=="light"&&sys.matches;P.cvd=get("cvd")==="1";
  Object.assign(P,SETS[P.dark?"dark":"light"]);if(P.cvd){P.yes=P.div[6];P.no=P.div[0]}
  P.trio=(P.cvd?[SAFE["民主進步黨"],SAFE["中國國民黨"],SAFE["台灣民眾黨"]]:["#1b8a3c","#1d4e9e","#e0a800"]).map(h=>P.dark?lift(h):h);   // 三元色圖：民進黨、國民黨、民眾黨。民眾黨的青色夾在藍綠中間分不出來，改用黃色
  root.dataset.theme=P.dark?"dark":"light";root.style.colorScheme=root.dataset.theme;
  for(const [k,v] of [["--yes",P.yes],["--no",P.no],["--s0",P.seq[0]],["--s1",P.seq[3]]])root.style.setProperty(k,v);
  buttons()}
const buttons=()=>document.querySelectorAll("[data-pref]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.pref==="cvd"?P.cvd:P.dark));
const change=()=>{apply();document.dispatchEvent(new Event("prefs"))};
apply();document.addEventListener("DOMContentLoaded",()=>{buttons();carry()});sys.addEventListener("change",change);
addEventListener("storage",e=>{if(e.key==="theme"||e.key==="cvd"||e.key===null)change()});   // 別的分頁改了
document.addEventListener("click",e=>{const k=e.target.closest?.("[data-pref]")?.dataset.pref;if(!k)return;if(k==="cvd")put(k,P.cvd?"0":"1");else put(k,P.dark?"light":"dark");change()});
})();
/* 導覽列：桌機四個下拉，窄螢幕一個「選單」。按外面、Esc 或換頁就收起來 */
(()=>{
const open=()=>document.querySelectorAll(".nav [aria-expanded=true]"),close=()=>open().forEach(b=>b.setAttribute("aria-expanded","false"));
document.addEventListener("click",e=>{const b=e.target.closest?.(".nav button"),on=b?.getAttribute("aria-expanded")==="true";if(!b&&e.target.closest?.("#nav-all")&&!e.target.closest("a"))return;close();if(b&&!on){b.setAttribute("aria-expanded","true");b.closest(".nav").style.setProperty("--top",b.getBoundingClientRect().bottom+8+"px")}});
document.addEventListener("keydown",e=>{const b=open()[0];if(e.key==="Escape"&&b){close();b.focus()}});
document.addEventListener("focusin",e=>{if(open().length&&!e.target.closest?.(".nav"))close()});
addEventListener("pageshow",close);
})();
/* 換語言：目前選的地方、年份都寫在網址裡，一起帶過去 */
document.addEventListener("click",e=>{const a=e.target.closest?.("a.lang");if(a){a.search=location.search;a.hash=location.hash}},true);
/* 「重新整理」按鈕：線上版的安全規則不准把程式寫在 onclick="…" 裡 */
addEventListener("click",e=>{if(e.target.closest?.("[data-reload]"))location.reload()});

(()=>{
/* 按了才載入的程式檔。LAZY 由 make_public.py 填：檔名 → [帶版本的網址, 雜湊]；直接開檔案時是空的 */
const LAZY={},loading={};
const load=name=>loading[name]??=new Promise((ok,bad)=>{const s=document.createElement("script"),[url,sum]=LAZY[name]??[name];s.async=false;s.src=url;if(sum)s.integrity=sum;s.onload=ok;s.onerror=()=>{delete loading[name];s.remove();bad(new Error(name))};document.head.append(s)});
window.PREF.load=load;
/* 全站搜尋：按鈕或 Ctrl+K（Mac 是 ⌘K） */
const tell=t=>{const b=document.querySelector("[data-find] .tx");if(b)b.textContent=t};
const open=()=>Promise.all([load("search-data.js"),load("search.js")]).then(()=>{tell("搜尋");window.FINDER.toggle()},x=>{console.warn(x);tell("再按一次")});
document.addEventListener("click",e=>{if(e.target.closest?.("[data-find]"))open()});
document.addEventListener("keydown",e=>{if((e.ctrlKey||e.metaKey)&&!e.shiftKey&&!e.altKey&&e.key.toLowerCase()==="k"){e.preventDefault();open()}});
document.addEventListener("DOMContentLoaded",()=>{const k=document.querySelector("[data-find] kbd");if(k&&/Mac|iP/.test(navigator.platform))k.textContent="⌘K"});
})();

/* 存圖、下載資料：<div class="save" data-save="png svg csv json">。按了才載入 export.js，內容由各頁的 exportSpec() 給；還沒準備好就回傳 null */
(()=>{
const TEXT={png:"存成圖片",svg:"SVG 向量圖",csv:"表格 CSV",json:"JSON"};
document.addEventListener("DOMContentLoaded",()=>{const el=document.querySelector("[data-save]");if(!el)return;
  el.innerHTML=el.dataset.save.split(" ").map(k=>`<button data-kind="${k}">${TEXT[k]}</button>`).join("")+'<span role="status"></span>';const say=el.lastChild;
  el.onclick=async e=>{const b=e.target.closest("button");if(!b||el.getAttribute("aria-busy")==="true")return;el.setAttribute("aria-busy","true");say.textContent="製作中…";
    try{await window.PREF.load("export.js");const s=window.exportSpec();if(s){await window.EXPORT.run(b.dataset.kind,s);say.textContent="已下載"}else say.textContent="資料還沒載入完，等一下再按"}catch(x){console.warn(x);say.textContent="沒有成功，再按一次試試"}
    el.removeAttribute("aria-busy")}});
})();
