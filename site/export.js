/* 存圖與下載資料。按了才載入（theme.js 的 SAVE），首頁、村里、雙胞胎共用。各頁的 exportSpec() 給：
   {file, title, maps:[{title, svg, drop} 或 {title, svg, whole:true}（不是地圖，整張照樣複製）或 {title, w, h, draw(倍數)→畫布}], lines:[摘要], note, source, table:{cols:[[欄名, 說明]], rows:[[…]]}}
   圖卡是一張 SVG（地圖、圖例（key＝另外畫的圖例 {w, h, body}）、摘要、出處），PNG 是把它畫成 2 倍大。CSV：RFC 4180、UTF-8 BOM，每列欄位數相同 */
(()=>{
const SITE="election.kbs0830.com",FONT='"Noto Sans TC","Microsoft JhengHei","PingFang TC","Hiragino Sans TC","Heiti TC",sans-serif',WIDTH=1080,PAD=40;
const xml=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const name=s=>s.replace(/\s+/g,"").replace(/[\\/:*?"<>|]+/g,"-");

/* ---- 資料 ---- */
function cell(v){   // 文字開頭是 = + - @ 會被試算表當公式，前面加一個 '；真正的數字不動
  if(v===null||v===undefined)return"";
  if(typeof v==="number")return Number.isFinite(v)?String(v):"";
  const s=/^[=+\-@\t\r]/.test(v)?"'"+v:String(v);return/[",\r\n]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s}
const same=t=>{const bad=t.rows.find(r=>r.length!==t.cols.length);if(bad)throw new Error("欄位數不一致："+bad[0]);return t};
const csv=(t,source)=>"\ufeff"+[[...t.cols.map(c=>c[0]),"資料來源"],...same(t).rows.map(r=>[...r,`${source.split("。")[0]}；政府資料開放授權條款第 1 版；${SITE} 整理`])].map(r=>r.map(cell).join(",")).join("\r\n")+"\r\n";
const json=(s,url)=>JSON.stringify({title:s.title,note:s.note,source:s.source,license:"https://data.gov.tw/license",url,fields:s.table.cols.map(([name,description])=>({name,description})),rows:same(s.table).rows.map(r=>Object.fromEntries(r.map((v,i)=>[s.table.cols[i][0],v??null])))},null,1);

/* ---- 圖卡 ---- */
const css=()=>{const c=getComputedStyle(document.documentElement);return n=>c.getPropertyValue(n).trim()};
let pen;const wide=(t,size,bold)=>{pen??=document.createElement("canvas").getContext("2d");pen.font=`${bold?600:400} ${size}px ${FONT}`;return pen.measureText(t).width};
function wrap(text,size,max,bold){   // 中文逐字、英數整個詞換行；標點不放行首
  const out=[];let line="";for(const w of String(text).match(/[A-Za-z0-9.,%+−/:-]+[，。、；：）」]*|[^][，。、；：）」]*/gu)||[]){if(line&&wide(line+w,size,bold)>max){out.push(line);line=w.trimStart()}else line+=w}
  if(line)out.push(line);return out}
const rgb=s=>s.match(/rgba?\([^)]+\)|#[0-9a-f]{6}/gi)||[];

function mapSvg(m,x,y,w,h,col){   // 頁面樣式寫在 CSS，存成檔案要把每個形狀的樣式寫進去；線寬換成地圖單位，放大縮小都一樣
  const vb=m.svg.getAttribute("viewBox").split(/[ ,]+/).map(Number),u=vb[2]/w,picked=m.drop?[...m.svg.querySelectorAll("path."+m.drop)]:[];
  picked.forEach(p=>p.classList.remove(m.drop));
  let out="";
  const same=e=>{const a=e.cloneNode(false),c=getComputedStyle(e);if(e.localName==="defs"||e.localName==="title")return e.cloneNode(true);if(c.display==="none")return null;   // 樣式寫進屬性
    if(e.localName!=="g"){for(const k of ["fill","stroke","stroke-width","stroke-dasharray","font-size","font-weight","text-anchor"]){const v=c.getPropertyValue(k).replace(/"/g,"");if(v&&v!=="normal")a.setAttribute(k,v)}for(const k of ["style","class","role","tabindex","aria-pressed"])a.removeAttribute(k)}
    for(const x of e.childNodes){const y=x.nodeType===3?x.cloneNode():same(x);if(y)a.append(y)}return a};
  if(m.whole)out=[...m.svg.children].map(same).filter(Boolean).map(e=>new XMLSerializer().serializeToString(e).replace(/ xmlns="[^"]+"/g,"")).join("");
  else for(const e of m.svg.children){
    if(e.localName==="defs"){out+=new XMLSerializer().serializeToString(e).replace(/ xmlns="[^"]+"/g,"");continue}
    const c=getComputedStyle(e);
    if(e.localName==="path"){const own=e.style.fill||e.getAttribute("fill"),fill=e.classList.contains("nodata")?col("--line"):own&&!(e.classList.contains("me")&&!own.includes("url("))?own:c.fill,dash=c.strokeDasharray;
      out+=`<path d="${e.getAttribute("d")}" fill="${xml(fill.replace(/"/g,""))}" fill-rule="evenodd" stroke="${c.stroke}" stroke-width="${(parseFloat(c.strokeWidth)*u).toPrecision(3)}"${e.style.opacity?` opacity="${e.style.opacity}"`:""}${dash==="none"?"":` stroke-dasharray="${dash.match(/[\d.]+/g).map(v=>+v*u).join(" ")}"`}>${e.querySelector("title")?`<title>${xml(e.querySelector("title").textContent)}</title>`:""}</path>`}
    else if(e.localName==="text")out+=`<text x="${e.getAttribute("x")}" y="${e.getAttribute("y")}" dy=".35em" font-size="${e.getAttribute("font-size")}" font-weight="500" text-anchor="middle" fill="${c.fill}" stroke="${c.stroke}" stroke-width="${parseFloat(c.strokeWidth)||0}" stroke-linejoin="round" paint-order="stroke">${xml(e.textContent)}</text>`;
  }
  picked.forEach(p=>p.classList.add(m.drop));
  return`<svg x="${x}" y="${y}" width="${w}" height="${h}" viewBox="${vb.join(" ")}">${out}</svg>`}

function legend(el,y,col){   // 照頁面上的圖例畫：色塊、漸層、文字
  if(!el)return{svg:"",y};   // 這一頁沒有圖例（drift、turf）
  const S=20,pats=PREF.patterns("legend-p"),right=WIDTH-PAD;let x=PAD,out="",defs="";y+=20;
  for(const span of el.children){
    if(!span.getClientRects().length)continue;
    const i=span.querySelector("i"),grad=span.classList.contains("grad"),t=grad?"":span.textContent.trim(),w=grad?150:(i?24:0)+wide(t,S);
    if(!grad&&!t)continue;
    if(x>PAD&&x+w>right){x=PAD;y+=32}
    if(grad){const cs=rgb(getComputedStyle(span).backgroundImage);defs+=`<linearGradient id="legend-g">${cs.map((c,j)=>`<stop offset="${j/(cs.length-1)}" stop-color="${c}"/>`).join("")}</linearGradient>`;out+=`<rect x="${x}" y="${y-14}" width="150" height="14" rx="3" fill="url(#legend-g)"/>`}
    else{if(i){const c=getComputedStyle(i),kind=i.style.getPropertyValue("--k"),gold=i.classList.contains("gold");
        out+=gold?`<rect x="${x+1.5}" y="${y-14.5}" width="13" height="13" rx="2" fill="none" stroke="${col("--gold")}" stroke-width="3"/>`:`<rect x="${x}" y="${y-16}" width="16" height="16" rx="3" fill="${kind?pats.fill(null,i.style.getPropertyValue("--c"),kind):rgb(c.backgroundColor)[0]}"/>`}
      out+=`<text x="${x+(i?24:0)}" y="${y}" font-size="${S}" fill="${col("--text")}">${xml(t)}</text>`}
    x+=w+22}
  return{svg:(defs?`<defs>${defs}</defs>`:"")+pats.defs()+out,y:x>PAD?y+14:y-20}}

function card(s){   // → {svg, h, shots:[要另外貼上去的畫布]}
  const col=css(),text=col("--text"),muted=col("--muted"),shots=[];let y=PAD,out="";
  const say=(t,size,color,bold,gap=1.55)=>{for(const l of wrap(t,size,WIDTH-PAD*2,bold)){y+=size*gap;out+=`<text x="${PAD}" y="${y.toFixed(1)}" font-size="${size}" fill="${color}"${bold?' font-weight="600"':""}>${xml(l)}</text>`}};
  say(s.title,38,text,true,1.15);y+=22;
  const n=s.maps.length,w=(WIDTH-PAD*2-(n-1)*20)/n,ratio=m=>m.svg?(([,,a,b])=>b/a)(m.svg.getAttribute("viewBox").split(/[ ,]+/).map(Number)):m.h/m.w,h=n?Math.min(1000,Math.max(...s.maps.map(m=>w*ratio(m)))):0;   // 沒有圖的時候只放文字
  if(n>1){y+=22;s.maps.forEach((m,i)=>{out+=`<text x="${PAD+i*(w+20)}" y="${y}" font-size="22" font-weight="600" fill="${text}">${xml(m.title)}</text>`});y+=12}
  s.maps.forEach((m,i)=>{const x=PAD+i*(w+20);out+=`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="12" fill="${col("--surface")}"/>`;
    if(m.svg)out+=mapSvg(m,x+10,y+10,w-20,h-20,col);else{const k=Math.min(w/m.w,h/m.h);shots.push({m,x:x+(w-m.w*k)/2,y:y+(h-m.h*k)/2,w:m.w*k,h:m.h*k})}});
  y+=n?h+14:0;const L=legend(document.querySelector("#legend"),y,col);out+=L.svg;y=L.y;
  if(s.key){const k=s.key.h*1.5;out+=`<svg x="${PAD}" y="${y+16}" width="${s.key.w*1.5}" height="${k}" viewBox="0 0 ${s.key.w} ${s.key.h}">${s.key.body.replace(/var\((--\w+)\)/g,(_,v)=>col(v))}</svg>`;y+=k+24}
  if(s.lines.length){y+=6;for(const l of s.lines)say(l,20,text)}
  if(s.note){y+=6;say(s.note,16,muted)}
  y+=24;out+=`<line x1="${PAD}" x2="${WIDTH-PAD}" y1="${y}" y2="${y}" stroke="${col("--line")}" stroke-width="2"/>`;y+=6;
  say(SITE,24,text,true);say(`資料：${s.source}。非官方公告。`,15,muted);
  const end=Math.ceil(y+PAD-8);
  return{h:end,shots,svg:`<svg xmlns="http://www.w3.org/2000/svg" width="${WIDTH}" height="${end}" viewBox="0 0 ${WIDTH} ${end}" font-family='${FONT}'><title>${xml(s.title)}</title><rect width="${WIDTH}" height="${end}" fill="${col("--bg")}"/>${out}</svg>`}}

async function png(s,scale=2){
  const c=card(s),img=new Image(),out=document.createElement("canvas");out.width=WIDTH*scale;out.height=c.h*scale;
  img.src="data:image/svg+xml;charset=utf-8,"+encodeURIComponent(c.svg.replace(`width="${WIDTH}" height="${c.h}"`,`width="${WIDTH*scale}" height="${c.h*scale}"`));await img.decode();
  const g=out.getContext("2d");g.drawImage(img,0,0,out.width,out.height);
  for(const p of c.shots){g.save();g.beginPath();g.roundRect?.(p.x*scale,p.y*scale,p.w*scale,p.h*scale,12*scale);if(g.roundRect)g.clip();g.drawImage(p.m.draw(p.w*scale/p.m.w),p.x*scale,p.y*scale,p.w*scale,p.h*scale);g.restore()}
  return new Promise((ok,bad)=>out.toBlob(b=>b?ok(b):bad(new Error("畫布太大")),"image/png"))}

function download(blob,file){const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=file;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),60000)}   // 太早釋放，Safari、Firefox 會存成空檔
const MAKE={png,svg:s=>new Blob([card(s).svg],{type:"image/svg+xml"}),csv:s=>new Blob([csv(s.table,s.source)],{type:"text/csv;charset=utf-8"}),json:s=>new Blob([json(s,location.href)],{type:"application/json"})};
window.EXPORT={csv,json,cell,card,png,async run(kind,s){download(await MAKE[kind](s),`${name(s.file)}.${kind}`)}};
})();
