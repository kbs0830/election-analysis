// 村里地圖頁的實測：node experiments/village-perf/page.mjs <func|speed> [截圖資料夾]   （先跑 src/make_public.py）
// 手機 390×844、像素比 3、CPU 降速 4 倍、1.6 Mbps、延遲 150 ms、gzip。用本機 Chrome，跟全域安裝的 puppeteer-core。
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import { pathToFileURL } from "node:url";

const root = path.resolve(import.meta.dirname, "../.."), pub = path.join(root, "deploy/public"), part = process.argv[2], shots = process.argv[3];
const npm = execFileSync("npm", ["root", "-g"], { shell: true }).toString().trim();
const pp = createRequire(path.join(npm, "x.js"))("puppeteer-core");
const srv = http.createServer((q, r) => {
  const f = path.join(pub, decodeURIComponent(q.url.split("?")[0]));
  if (!f.startsWith(pub) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { r.statusCode = 404; return r.end(); }
  r.setHeader("Content-Encoding", "gzip"); r.setHeader("Content-Type", f.endsWith("html") ? "text/html" : "text/javascript"); r.end(zlib.gzipSync(fs.readFileSync(f)));
}).listen(0, "127.0.0.1");
await new Promise(r => srv.on("listening", r));
const base = `http://127.0.0.1:${srv.address().port}/`;
const b = await pp.launch({ executablePath: process.env.CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true });
let bad = 0;
const check = (name, ok, more = "") => { if (!ok) bad++; console.log(ok ? "過  " : "沒過", name, more); };
const ready = p => p.waitForFunction(() => document.querySelector("#msg").hidden && cells.length, { timeout: 15000 });
const full = p => p.waitForFunction(() => (S.c === "*" ? Object.keys(CODE) : [S.c]).every(c => DATA[c]?.full), { timeout: 15000 });
const med = a => a.sort((x, y) => x - y)[a.length >> 1];
async function tab(mobile = true, slow = false) {
  const ctx = await b.createBrowserContext(), p = await ctx.newPage(), c = await p.createCDPSession();
  p.on("pageerror", e => check("沒有程式錯誤", false, e.message));
  await p.setViewport(mobile ? { width: 390, height: 844, deviceScaleFactor: 3, isMobile: true, hasTouch: true } : { width: 1280, height: 900 });
  if (slow) { await c.send("Network.enable"); await c.send("Network.emulateNetworkConditions", { offline: false, latency: 150, downloadThroughput: 2e5, uploadThroughput: 1e5 }); await c.send("Emulation.setCPUThrottlingRate", { rate: 4 }); }
  return { p, c, close: () => ctx.close() };
}
const shot = async (p, n) => { if (shots) await p.screenshot({ path: path.join(shots, n + ".png") }); };

try {
  let t, p;
  if (part !== "speed") {
  // 1. 從首頁的鄉鎮面板點進來
  t = await tab(); p = t.p;
  await p.goto(base + "index.html#ds=P&y=2024&c=高雄市&u=美濃"); await p.waitForSelector("#panel a.go");
  const href = await p.$eval("#panel a.go", e => e.getAttribute("href"));
  await p.goto(base + href); await ready(p); await full(p);
  check("首頁鄉鎮連到村里", await p.evaluate(() => S.c === "高雄市" && S.t === "美濃" && S.m === "lead"), decodeURIComponent(href)); await shot(p, "village-town");
  // 2. 點選、拖曳、雙指
  const hitAt = await p.evaluate(() => { const c = cells.find(c => c.k === "美濃" && inside(c, ...c.at)), r = box.getBoundingClientRect(); return [c.n, r.left + (c.at[0] - V.x) * V.s + W() / 2, r.top + (c.at[1] - V.y) * V.s + H() / 2]; });
  await p.touchscreen.tap(hitAt[1], hitAt[2]); check("點村里", await p.evaluate(() => S.v) === hitAt[0], hitAt[0]); await shot(p, "village-pick");
  const v0 = await p.evaluate(() => ({ ...V })), m = await p.evaluate(() => { const r = box.getBoundingClientRect(); return [r.left + 190, r.top + 200]; });
  await p.touchscreen.touchStart(...m); for (let i = 1; i < 12; i++) await p.touchscreen.touchMove(m[0] - i * 8, m[1] + i * 5); await p.touchscreen.touchEnd();
  const v1 = await p.evaluate(() => ({ ...V })); check("拖曳會跟著手指", Math.abs((v1.x - v0.x) * v0.s - 88) < 9 && Math.abs((v1.y - v0.y) * v0.s + 55) < 7);
  check("拖曳不會誤選", await p.evaluate(() => S.v) === hitAt[0]);
  const pinch = async (a, z) => t.c.send("Input.dispatchTouchEvent", { type: a, touchPoints: z.map(([x, y], id) => ({ x, y, id })) });
  await pinch("touchStart", [[m[0] - 30, m[1]], [m[0] + 30, m[1]]]); for (let d = 35; d <= 90; d += 5) await pinch("touchMove", [[m[0] - d, m[1]], [m[0] + d, m[1]]]); await pinch("touchEnd", []);
  const z = await p.evaluate(() => V.s) / v1.s; check("雙指放大", z > 2 && z < 3.6, z.toFixed(2) + " 倍（手指張開 3 倍）");
  // 3. 每個縣市 × 每種顯示 × 每一屆都畫得出來
  const all = await p.evaluate(async () => { let n = 0; for (const c of Object.keys(CODE)) { Object.assign(S, { c, t: "", v: "" }); await open(); await rest(turn); for (const [, m] of MODES) for (const y of ["2009/10", "2014", "2018", "2022", "2026"]) { S.m = m; S.y = y; render(false); if (cells.some(c => !/^#[0-9a-f]{6}$/.test(c.fill)) || document.body.innerText.match(/undefined|NaN|載入中|讀不到/)) throw new Error(c + m + y); n++; } } return n; });
  check("每個縣市、顯示、年份", all === 550, all + " 種");
  check("手機沒有左右溢出", await p.evaluate(() => document.documentElement.scrollWidth === innerWidth));
  // 4. 亂寫的網址
  for (const h of ["#c=toString&t=x", "#c=台北市&t=constructor&v=x&m=zz&y=1", "#%E0%A4%A", "#c=*&t=大安&v=x"]) { await p.goto("about:blank"); await p.goto(base + "village.html" + h); await ready(p).catch(async e => { check("亂寫的網址", false, h + " " + await p.evaluate(() => JSON.stringify([S, cells.length, $("#msg").innerText, Object.keys(DATA).length]))); throw e; }); }
  check("亂寫的網址", true); check("全台", await p.evaluate(() => cells.length) === 7781); await shot(p, "village-all"); await t.close();

  // 5. 讀不到檔案：有退路，再試一次會好
  t = await tab(); p = t.p; let block = true; await p.setRequestInterception(true); p.on("request", r => block && r.url().includes("/village/") ? r.abort() : r.continue());
  await p.goto(base + "village.html#c=台東縣&t=池上"); await p.waitForSelector("#again");
  check("讀不到時可以改看鄉鎮", (await p.$eval("#msg a", e => decodeURIComponent(e.getAttribute("href")))).includes("c=台東縣&u=池上")); await shot(p, "village-fail");
  block = false; await p.click("#again"); await ready(p); check("再試一次", await p.evaluate(() => S.t) === "池上"); await t.close();
  // 5b. 只有第二個檔讀不到：地圖照樣能看，再試一次會補上
  t = await tab(); p = t.p; block = true; await p.setRequestInterception(true); p.on("request", r => block && r.url().includes("-r.js") ? r.abort() : r.continue());
  await p.goto(base + "village.html#c=台東縣&t=池上&v=福原村"); await p.waitForSelector("#more");
  check("第二個檔讀不到時地圖還在", await p.evaluate(() => cells.length > 100 && $("#msg").hidden && $("#panel").innerText.includes("讀不到"))); await shot(p, "village-half");
  block = false; await p.click("#more"); await full(p); await new Promise(r => setTimeout(r, 200)); check("補上之後", await p.evaluate(() => !document.body.innerText.includes("讀不到") && $("#panel").innerText.includes("投票率"))); await t.close();
  // 6. 檔案被改過：雜湊不符就不用
  t = await tab(); p = t.p; await p.setRequestInterception(true); p.on("request", r => r.url().includes("/village/") ? r.respond({ contentType: "text/javascript", body: 'VILLAGES("63000",{n:"台北市",arcs:"",rings:"",towns:{}})' }) : r.continue());
  await p.goto(base + "village.html"); await p.waitForSelector("#again"); check("雜湊不符就不用", true); await t.close();
  // 7. 雙擊開（file://）
  t = await tab(false); p = t.p; await p.goto(pathToFileURL(path.join(root, "site/village.html")).href + "#c=嘉義市"); await ready(p); check("雙擊也能開", await p.evaluate(() => cells.length) > 80); await shot(p, "village-desktop"); await t.close();

  }
  if (part !== "func") {
  // 8. 速度
  const time = {}, both = {}; for (const c of ["新北市", "高雄市", "台東縣", "*"]) { const a = [], a2 = []; for (let i = 0; i < (c === "*" ? 3 : 5); i++) { t = await tab(true, true); await t.p.goto(base + "village.html#c=連江縣"); await ready(t.p); a.push(await t.p.evaluate(async c => { const t0 = performance.now(); Object.assign(S, { c, t: "", v: "" }); await open(); await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); const t1 = performance.now() - t0; while (!(c === "*" ? Object.keys(CODE) : [c]).every(c => DATA[c]?.full)) await new Promise(r => setTimeout(r, 10)); return [t1, performance.now() - t0]; }, c)); await t.close(); } time[c] = Math.round(med(a.map(x => x[0]))); both[c] = Math.round(med(a.map(x => x[1]))); }
  check("點縣市到看到村里 600 ms 內", ["新北市", "高雄市", "台東縣"].every(c => time[c] <= 600), JSON.stringify(time) + " 全部補齊 " + JSON.stringify(both));
  t = await tab(true, true); p = t.p; await p.goto(base + "village.html#c=*"); await ready(p); await full(p);
  const drag = z => p.evaluate(async z => { fit(cells.filter(c => !["金門縣", "連江縣", "澎湖縣"].includes(c.x.n))); zoom(z); paint(); const x = V.x, y = V.y, gaps = []; let last; const t0 = performance.now(); await new Promise(r => { const f = t => { if (last) gaps.push(t - last); last = t; const k = performance.now() - t0; V.x = x + 150 * Math.sin(k / 400) / V.s; V.y = y + 150 * Math.sin(k / 550) / V.s; shift(); k < 2500 ? requestAnimationFrame(f) : r(); }; requestAnimationFrame(f); }); gaps.sort((a, b) => a - b); return [Math.round(gaps.length * 1000 / gaps.reduce((a, b) => a + b)), Math.round(1000 / gaps[Math.floor(gaps.length * .95)]), Math.round(gaps.at(-1))]; }, z);
  for (const z of [1, 8]) { const r = await drag(z); check(`全台拖曳（放大 ${z} 倍）平均 50 格、最慢 5% 30 格以上`, r[0] >= 50 && r[1] >= 30, `平均 ${r[0]}、最慢5% ${r[1]}、最久一格 ${r[2]} ms`); }
  await t.close();
  }
} finally { await b.close(); srv.close(); }
console.log(bad ? `${bad} 項沒過` : "全部通過"); process.exitCode = bad ? 1 : 0;
