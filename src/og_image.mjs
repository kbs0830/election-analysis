// 社群分享圖 site/og.png、英文版 site/og-en.png（1200×630）：2024 總統選舉各鄉鎮投票率。只用一種藍色的深淺，不用政黨色。
// 用法：node src/og_image.mjs   （用本機 Chrome 與全域安裝的 puppeteer-core；CHROME 可以指定瀏覽器）。圖有進 git，資料沒變不用重跑。
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { execSync } from "node:child_process";

const site = path.resolve(import.meta.dirname, "../site");
const read = f => { const t = fs.readFileSync(path.join(site, "data", f + ".js"), "utf8"); return JSON.parse(t.slice(t.indexOf("=") + 1).trim().replace(/;$/, "")); };   // 檔案是 window.X={…};
const towns = read("data").P.town, shapes = read("geo-cartogram").nation, COLORS = ["#dde6ef", "#aec5de", "#6f96c0", "#2d5a8e", "#16365c"], EDGES = [60, 65, 70, 75];
const names = Object.keys(shapes), rate = k => { const [c, t] = k.split("/"); return towns[c]["2024"][t][2]; };
if (names.length !== 368 || names.some(k => !(rate(k) > 0))) throw new Error("鄉鎮不是 368 個，或有投票率是空的");
const paths = names.map(k => `<path d="${shapes[k].d}" fill="${COLORS[EDGES.filter(e => rate(k) >= e).length]}"/>`).join("");
const card = en => {
const legend = (en ? ["<60%", "60–65%", "65–70%", "70–75%", "≥75%"] : ["60% 以下", "60–65%", "65–70%", "70–75%", "75% 以上"]).map((t, i) => `<span><i style="background:${COLORS[i]}"></i>${t.replace("<", "&lt;")}</span>`).join("");
return `<!doctype html><meta charset="utf-8"><style>
*{box-sizing:border-box}body{margin:0;width:1200px;height:630px;background:#fafaf8;color:#1a1a1a;font-family:"Noto Sans TC","Microsoft JhengHei",sans-serif;display:grid;grid-template-columns:690px 1fr;overflow:hidden}
main{padding:84px 0 0 72px}h1{font:600 78px/1.2 "Noto Serif TC","Microsoft JhengHei",serif;margin:0 0 22px}p{margin:0;font-size:31px;line-height:1.6}.k{margin-top:46px;font-size:22px;color:#555}
div{display:flex;gap:18px;font-size:20px;color:#555;margin-top:8px;white-space:nowrap}i{display:inline-block;width:18px;height:18px;border-radius:4px;margin-right:7px;vertical-align:-2px}b{display:block;margin-top:40px;font-size:27px;color:#2d5a8e}
svg{width:100%;height:630px;background:#f0ede8}</style>
<main>${en ? '<h1 style="font-size:62px">Taiwan<br>Election Map</h1><p style="font-size:27px">Presidential, legislative, mayoral,<br>council and village elections and<br>referendums, 1995–2026</p><p class="k">Map: turnout, 2024 presidential election</p>' : '<h1>台灣選舉地圖</h1><p>縣市長、總統、立委、議員、村里長、公投<br>1995–2026，細到鄉鎮與村里</p><p class="k">圖：2024 總統選舉投票率</p>'}<div>${legend}</div><b>election.kbs0830.com</b></main>
<svg viewBox="109.95 -25.36 1.95 3.52" stroke="#fff" stroke-width=".004" stroke-linejoin="round">${paths}</svg>`;
};
const pp = createRequire(path.join(execSync("npm root -g").toString().trim(), "x.js"))("puppeteer-core");
const b = await pp.launch({ ...(process.env.CHROME ? { executablePath: process.env.CHROME } : { channel: "chrome" }), headless: true });
try {
  const p = await b.newPage(); await p.setViewport({ width: 1200, height: 630 }); 
  for (const [f, en] of [["og.png", false], ["og-en.png", true]]) { await p.setContent(card(en)); await p.screenshot({ path: path.join(site, f) }); }
} finally { await b.close(); }
console.log("site/og.png、og-en.png");
