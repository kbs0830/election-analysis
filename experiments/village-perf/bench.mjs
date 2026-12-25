// 用法：node experiments/village-perf/bench.mjs   （先跑 make_cells.py；用全域安裝的 puppeteer-core 開本機 Chrome，不下載東西）
// 390×844、像素比 3、CPU 降速 4 倍。只在這支程式自己開的 Chrome 裡跑，結束就關掉。
import http from "node:http";import fs from "node:fs";import path from "node:path";import {createRequire} from "node:module";import {execSync} from "node:child_process";
const root=path.resolve(import.meta.dirname,"../..");const puppeteer=createRequire(path.join(execSync("npm root -g").toString().trim(),"x.js"))("puppeteer-core");
const srv=http.createServer((q,s)=>{const u=q.url.split("?")[0],f=u=="/"?path.join(import.meta.dirname,"bench.html"):path.join(root,"dist/village-perf",path.basename(u));fs.existsSync(f)?s.end(fs.readFileSync(f)):(s.statusCode=404,s.end())}).listen(0,"127.0.0.1");
await new Promise(r=>srv.on("listening",r));
const b=await puppeteer.launch({executablePath:process.env.CHROME||"C:/Program Files/Google/Chrome/Application/chrome.exe",headless:true,args:process.argv.includes("--soft")?["--disable-gpu"]:[]});
try{const p=await b.newPage();p.on("pageerror",e=>console.log("頁面錯誤",e.message));await p.setViewport({width:390,height:844,deviceScaleFactor:3,isMobile:true,hasTouch:true});await p.goto(`http://127.0.0.1:${srv.address().port}/`);
 console.log("繪圖",await p.evaluate(()=>{const g=document.createElement("canvas").getContext("webgl"),e=g&&g.getExtension("WEBGL_debug_renderer_info");return e?g.getParameter(e.UNMASKED_RENDERER_WEBGL):"無"}));
 const c=await p.createCDPSession();await c.send("Emulation.setCPUThrottlingRate",{rate:4});const out=[];
 const ALL=[];for(const n of [20,45,90])for(const m of ["svg","redraw","blit"])for(const z of [1,8])ALL.push([m,n,z]);
 const LODS=[];for(const n of [45,90])for(const [ch,l] of [[1,0],[30,0],[1,1.5],[30,1.5],[200,1.5]])LODS.push(["blit",n,1,ch,l,600]);LODS.push(["redraw",90,1,30,1.5,1500],["redraw",90,8,30,1.5,1500]);
 const REAL=[];for(let i=0;i<3;i++)for(const [z,q] of [[1,3],[1,2],[8,2]])REAL.push(["blit",0,z,30,1.5,1500,q]);REAL.push(["svg",0,1]); // 真實村里界（cells0.json）
 const RES=[];for(let i=0;i<3;i++)for(const [l,q] of [[1.5,3],[6,3],[1.5,2],[1.5,1.5],[1.5,1]])RES.push(["blit",90,1,30,l,1500,q]); // 拖曳用的圖：省點程度 × 解析度
 for(const [m,n,...r] of process.argv.includes("--all")?ALL:process.argv.includes("--real")?REAL:process.argv.includes("--res")?RES:LODS)out.push(await p.evaluate((m,f,r)=>run(m,f,...r),m,`cells${n}.json`,r));
 console.table(out)}finally{await b.close();srv.close()}
