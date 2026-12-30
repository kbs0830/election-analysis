/* 全站搜尋（Ctrl+K）：頁面、縣市與鄉鎮、設定。theme.js 在第一次打開時才載入這個檔和 search-data.js。頁面清單直接讀導覽列，不另外寫一份 */
(()=>{
const F=window.FIND,PREF=window.PREF,esc=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const norm=s=>s.toLowerCase().replace(/臺/g,"台").replace(/[\s'’,.·()（）-]/g,"");
/* 一筆：{name 名稱, sub 說明, names 用來比開頭的寫法, all 全部可以找的字, go 選了要做什麼} */
const item=(name,sub,names,all,go)=>({name,sub,names:names.map(norm),all:norm(names.join(" ")+" "+sub+" "+all),go});
const jump=(f,at)=>()=>{const u=new URL(PREF.link(f,at),location.href);location.href=u.href};
const pages=[...document.querySelectorAll("#nav-all a")].map(a=>{const f=a.getAttribute("href").split(".html")[0],name=a.firstChild.textContent;return item(name,a.querySelector("small")?.textContent??"",[name],F.words[f]??"",()=>a.click())});
const acts=[...document.querySelectorAll("[data-pref],a.lang")].map(b=>{const name=b.querySelector(".tx")?.textContent??b.getAttribute("aria-label");return item(name,"切換",[name],F.words[b.dataset.pref??"lang"],()=>b.click())});
const towns=F.places.flatMap(([c,ce,L])=>[{...item(c,"",[c,ce],"",null),at:c,to:[["index.html","地圖"],["history.html","歷年走勢"],["village.html","村里地圖"]]},
  ...L.map(([k,n,e])=>({...item(n,c,[n,e],ce,null),at:c+"/"+k,to:[["profile.html","鄉鎮檔案"],["history.html","歷年走勢"],["village.html","村里地圖"]]}))]);
/* 0＝名稱開頭就是、1＝名稱裡有、2＝每個詞都找得到、9＝不符合 */
function rank(x,q,words){return x.names.some(n=>n.startsWith(q))?0:x.names.some(n=>n.includes(q))?1:words.every(w=>x.all.includes(w))?2:9}
function find(text){const q=norm(text),words=text.trim().split(/\s+/).map(norm).filter(Boolean);if(!q)return[...pages,...acts];
  const pick=L=>L.map(x=>({x,r:rank(x,q,words)})).filter(o=>o.r<9).sort((a,b)=>a.r-b.r),T=pick(towns),out=[];
  /* 最符合的地方列出三個去處，其他的只列第一個 */
  T.slice(0,8).forEach(({x,r},i)=>{for(const [f,label] of i?x.to.slice(0,1):x.to)out.push({r,x:{name:x.name,sub:x.sub,tail:label,go:jump(f,x.at)}})});
  return[...pick([...pages,...acts]),...out].sort((a,b)=>a.r-b.r).slice(0,14).map(o=>o.x)}
const box=document.createElement("dialog");box.className="seek";box.setAttribute("closedby","any");box.setAttribute("aria-label","搜尋全站");
box.innerHTML=`<div class="q"><input type="text" role="combobox" aria-expanded="true" aria-controls="find-list" aria-autocomplete="list" aria-label="找頁面、縣市或鄉鎮" placeholder="找頁面、縣市或鄉鎮" autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="go" autofocus><button type="button">關閉</button></div><ul role="listbox" id="find-list" aria-label="搜尋結果"></ul><p role="status"></p>`;
document.body.append(box);
const input=box.querySelector("input"),list=box.querySelector("ul"),say=box.querySelector("p");let now=[],at=0;
function mark(i){at=now.length?(i+now.length)%now.length:0;[...list.children].forEach((e,j)=>e.setAttribute("aria-selected",String(j===at)));const e=list.children[at];
  if(e){input.setAttribute("aria-activedescendant",e.id);e.scrollIntoView({block:"nearest"})}else input.removeAttribute("aria-activedescendant")}
function draw(){now=find(input.value);list.innerHTML=now.map((x,i)=>`<li role="option" id="find-${i}"><b>${esc(x.name)}</b>${x.sub?` <span>${esc(x.sub)}</span>`:""}${x.tail?` <em>${esc(x.tail)}</em>`:""}</li>`).join("");
  say.textContent=now.length?`${now.length} 個結果`:"找不到。可以找鄉鎮名或題目，例如左營、公投。";mark(0)}
function go(i){const x=now[i];if(!x)return;box.close();x.go()}
input.oninput=draw;
input.onkeydown=e=>{if(e.isComposing||e.keyCode===229)return;   // 還在選字，Enter 是給輸入法的
  const d={ArrowDown:1,ArrowUp:-1}[e.key];if(d){e.preventDefault();mark(at+d)}else if(e.key==="Enter"){e.preventDefault();go(at)}};
list.onclick=e=>{const li=e.target.closest("li");if(li)go([...list.children].indexOf(li))};
box.querySelector("button").onclick=()=>box.close();
box.onclick=e=>{if(e.target===box)box.close()};   // 按外面也關；還不認得 closedby 的瀏覽器用這個
window.FINDER={find,toggle(){if(box.open){box.close();return}input.value="";box.showModal();draw()}};
})();
