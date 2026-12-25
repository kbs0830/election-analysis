# 整合進 kbs0830 的方案

> **沒有採用**：網站最後獨立放在 <https://election.kbs0830.com>，舊網址會轉過來。以下是當時的評估，留作紀錄。

> 2026-11-29 整理。依據：kbs0830_web-master 的 `CLAUDE.md`、`next.config.ts`（CSP）、`e2e/perf-budget.spec.ts`、`src/app/airports`、`public/` 現況。
> 目前這個獨立網站（`site/`）是純 HTML＋原生 JS，資料以 `<script src>` 載入，雙擊 `index.html` 就能開。

## 1. 結論（建議）

| 決定 | 建議 | 備註 |
|---|---|---|
| 放哪裡 | 新頁面 **`/election`**（頂層，不放 `/tools`） | `/tools` 是小工具清單；這個是作品＋系列文章的落地頁。要放 `/tools/election-map` 也可以，只差在 `site-map.ts` 的登記位置 |
| 怎麼放 | **改寫成 React 用戶端元件**（`components/election/`），資料放 `public/election/data/*.json`，頁面是 Server Component 包 `<PageShell>` | 不用 iframe（`X-Frame-Options: DENY` 會擋同源 iframe）；不直接丟 `public/election/index.html`（沒有 NavBar、深色模式、Footer，也不進 sitemap） |
| 資料誰產生 | **Python 專案照舊產生，產物複製進 kbs0830 並 commit** | CI runner 沒有原始資料也沒有 Python 環境，不能在部署時重算。產物約 3.3 MB／壓縮後約 0.77 MB，一年更新一兩次 |
| 文章 | 系列 `選舉數據分析`，frontmatter `series`／`seriesOrder`（網站 blog 已支援） | 圖片放 `public/image/election/` |
| 分兩階段 | 先 MVP（0.5 天）再正式版（約 2–3 天） | 見第 6 節 |

## 2. 為什麼不能「原封不動搬過去」

| 項目 | 現況（獨立網站） | kbs0830 的規則 | 要做的事 |
|---|---|---|---|
| **CSP** | 沒有 CSP | `script-src 'self' 'unsafe-inline'`、`connect-src 'self'`、`frame-ancestors 'none'`、`X-Frame-Options: DENY` | 自己網域的 script／fetch 都允許，**不用改 CSP**；iframe 不行（DENY 連同源也擋） |
| **設計系統** | 自己的米白＋藍色，`:root` 變數 | 唯一強調色 `#2d5a8e`、Tailwind v4（主題變數用**小括號**）、Noto Serif JP／Geist | 介面（按鈕、膠囊、卡片）改用站上現成元件與變數；**圖上的政黨色、同意／不同意色是「資料色」**，不算強調色，但要在 `colophon` 或頁面說明（這是對「色彩克制」的例外） |
| **深色模式** | 沒有 | `data-theme="dark"` | 地圖的底色、淡化混色（`mix` 目前混白色）、卡片背景、文字都要跟著變數；政黨色要檢查深色背景上的對比 |
| **渲染模式** | 純前端 | Cache Components：靜態外殼＋Suspense；不能寫 `export const dynamic` | 頁面全靜態（○）；元件 `"use client"`，資料用 `useJson`（`lib/client/`）或 `fetch`＋`AbortController`；不用 `Date.now()` |
| **路由／SEO** | — | `typedRoutes`、每頁 `alternates.canonical`、加進 `sitemap.ts`、OG 圖、`llms.txt`／Markdown 版（`lib/content/markdown.ts`） | 新增 `src/app/election/page.tsx`、`opengraph-image.tsx`（用 `map_2026_mayor.png` 縮圖）、sitemap 一行、Markdown 版放文字摘要＋資料說明（互動地圖沒有文字版） |
| **效能預算** | 第一次載入 geo＋data 約 1.1 MB（壓縮 0.29 MB） | `e2e/perf-budget.spec.ts`：頁面 JS／CSS／請求數有預算 | 資料要**拆開、按需載入**（第 4 節）；元件 JS 預估 25–35 KB（minified）；新頁面登記進 PAGES 預算並寫理由 |
| **無障礙（axe）** | `<path tabindex>` 沒有 role、鄰近色對比沒驗 | `a11y.spec.ts`、`a11y-sitemap.spec.ts` 會掃 sitemap 裡每一頁 | 地圖 path 加 `role="button"` 與 `aria-label`；地圖內白字在淺色上對比不足的，標籤改深色（目前已用 `dark` 判斷，要用 axe 驗）；加鍵盤操作與 `aria-live` 的側欄 |
| **隱私／名稱** | — | 可見內容只用 `PINGWEI LI`；`e2e/privacy.spec.ts` | 頁面沒有個資；不放本名；資料來源與非官方聲明照放 |
| **不評論政治** | 只呈現資料 | — | 頁面與文章維持「口徑＋來源＋限制」寫法（已有 `docs/tenure_analysis.md` 的格式） |

## 3. 元件切法（React）

```
src/app/election/page.tsx            Server Component：PageShell、metadata、標題、資料說明、<ElectionApp />
src/app/election/opengraph-image.tsx 以靜態 PNG 當 OG 圖
src/components/election/
  ElectionApp.tsx        "use client"：狀態（S）、控制列、圖例、列表
  ElectionMap.tsx        SVG 地圖（path、label、選取、focus-visible）
  DetailPanel.tsx        側欄／手機底部抽屜（候選人、統計、歷屆時間軸）
  Timeline.tsx           歷屆時間軸（SVG／div）
  palette.ts             政黨色、同意／不同意色、色階函式（深色模式用 CSS 變數）
  datasets.ts            各資料集的 loader、記錄格式型別（r[0]…r[7]）、指標定義（metric → 取值／色階／圖例）
src/lib/election/format.ts  % 與票數格式（沿用 lib/format.ts 的 nf）
public/election/data/       geo-county.json、geo-town.json、m.json、p.json、l.json、c.json、v.json、ref.json
```

重構時順手做的事（現在的原型是 600 行混在一起）：
- 各資料集的差異（議員／村里長／立委用「政黨」當單位）收進 `datasets.ts` 的一張表，不要散成滿地 `S.ds==="C"`。
- 記錄格式用 TypeScript 型別寫清楚（目前靠註解），加單元測試：`format`、`shade`、`history` 的連續執政／換黨計算（跟 `analysis.py` 的結果對照）。
- 把 `site/template.html` 的 CSS 換成 Tailwind＋站上變數；手機版的底部抽屜做成可重用元件（站上已有 `<Modal>`，抽屜另做）。

## 4. 資料交付

| 檔案 | 原始大小 | gzip | 何時載入 |
|---|---|---|---|
| geo（縣市） | 40 KB | 11 KB | 進頁面就載（首屏需要） |
| geo（鄉鎮，全部縣市） | 469 KB | 103 KB | 按「看鄉鎮」才載；**可再拆成每縣市一個檔（約 20 KB）** |
| 縣市長 | 267 KB | 78 KB | 預設資料集，進頁面就載（縣市層級 17 KB 先載，鄉鎮層級 250 KB 按「看鄉鎮」） |
| 總統 | 295 KB | 79 KB | 切到才載 |
| 立委 | 741 KB | 155 KB | 切到才載 |
| 議員 | 392 KB | 78 KB | 切到才載 |
| 村里長 | 207 KB | 36 KB | 切到才載 |
| 公投 | 302 KB | 107 KB | 切到才載 |

- **首屏只載**：geo 縣市（11 KB）＋縣市長縣市層級（7 KB gzip）≈ 18 KB，比現在小很多。
- 做法：把 `window.X=…;` 改輸出純 JSON（`json.dump`），用 `useJson`／`fetch` 載入；檔名帶內容雜湊（`m.3f9a1c.json`）＋ `Cache-Control: immutable`（`next.config.ts` 的 headers 對 `/election/data/*` 加），更新資料就換檔名。
- **更新流程**：在 `election-analysis` 跑完 `build_site.py`（改成輸出到 `dist/`）→ `scripts/sync-election.js`（新增，kbs0830 端）複製到 `public/election/data/` → commit＋push → CI 部署。不要在部署流程跑 Python。
- Service worker（`public/sw.js`）：先**不要**把資料檔加進離線快取（共 3.3 MB），除非決定要離線可用。

## 5. 手機版（已在原型做好，整合時要保留的行為）

2026-11-29 專門設計過手機版（390×844、360 寬都量過）：

- 第一屏就要看到地圖：標題縮小、說明收掉、控制列壓成「選舉／顯示（橫向可滑）／年份（橫向可滑）／選項」四行；
- 明細放**底部抽屜**：收合約 92px（名稱＋一句話＋「看鄉鎮」），點標題列或 ▴ 展開到 80% 高度，內部可捲動且不連動頁面捲動（`overscroll-behavior:contain`）；
- 太小點不準的縣市（台北、基隆、新竹市、嘉義市、澎湖、金門、連江）放在地圖上方的「小區塊」快速選擇列；
- 鄉鎮地圖每個縣市自動放大；列表在手機改成可換行的緊湊表格；
- 整合時要注意：站上手機版有 NavBar 與 `FooterLive`，抽屜的 `z-index`、底部安全區（`env(safe-area-inset-bottom)`）、**不要和 Ctrl+K 快速跳轉、返回頂端按鈕重疊**；加進手機 E2E（390px 截圖＋抽屜展開／收合）。

## 6. 分階段與工時（估）

| 階段 | 內容 | 估時 | 完成標準 |
|---|---|---|---|
| **0. MVP** | 資料與頁面原封複製到 `public/election/`，在 `/projects`、blog 文章放連結（新分頁開） | 0.5 天 | 網站上點得到；不進 sitemap，不算正式功能 |
| **1. 正式版** | React 改寫（第 3 節）、資料拆檔與按需載入、深色模式、PageShell、metadata／sitemap／OG／Markdown 版、axe 修正 | 2–3 天 | `tsc`、eslint、vitest、E2E（見下）全過；`perf-budget` 新增預算；手機 390px 截圖確認 |
| **2. 內容** | 專案條目（`lib/content/projects.ts`，含 caseStudy）、部落格系列 5–6 篇、更新技能檔 `kbs-site`（新增頁面＋文章 slug） | 1–2 天 | 文章與頁面互相連結；系列頁顯示 |
| **3. 之後** | 2028 立委、2030 地方選舉的更新；資料重算腳本與驗證表 | 每次約 0.5 天 | `analysis.py` 的驗證數字（2022 議員 910 席等）寫成測試 |

建議的 E2E（`e2e/election.spec.ts`，用 `gotoReady`）：
1. 進頁面、無 console error、預設縣市長 2026、有 22 個 path；
2. 切「投票率」→ 點縣市 → **地圖仍然可見**（防止這次的 focus ring 大圓回歸）→ 側欄出現；
3. 點新北後，點台北位置會選到台北（防止洞被蓋住的回歸）；
4. 「看鄉鎮」→ 麵包屑 → 回全台；
5. 切總統、公投（案件列）、議員、村里長、立委都能載入；
6. 390px：抽屜收合高度、展開、點小區塊快速選擇；
7. axe：整頁沒有嚴重違規。

## 7. 部落格（依 CLAUDE.md「特色功能要寫成文章」）

建議系列「選舉數據分析」：

1. 把中選會的靜態 JSON 挖出來：資料來源與抓法（含 2026 計票網站的樹狀定義）
2. 畫一張會動的台灣地圖：SVG、離島小圖、簡化邊界（0.5 MB→0.1 MB）
3. 縣市長執政多久？多久換一次黨？（`docs/tenure_analysis.md` 的內容）
4. 資料清理的坑：舊縣市代碼、2004 年資料缺口、同票待抽籤、合併前的縣市
5. 手機版地圖：焦點外框畫成大圓（`:focus-visible` 與 SVG）、底部抽屜
6. （等 2028）立委：兩票制與政黨票

文章只寫實測過的數字；每篇附資料來源與口徑。

## 8. 風險與待決定

| 事項 | 說明 | 我的建議 |
|---|---|---|
| **授權** | 中選會資料屬政府資料開放授權；縣市／鄉鎮界來自 g0v/twgeojson（原始為內政部資料）。**我還沒有逐一確認授權條款** | 整合前查清楚並在頁面與 `colophon` 註明出處與授權；不確定就先只放自己轉換出的統計值，不放原始邊界 |
| **政治敏感度** | 個人作品集放選舉頁面，使用者已要求「只做數據分析、不說政治」 | 維持中性用語；頁面頂端放「非官方、僅呈現資料」說明；避免用「翻盤」「藍綠」這類評論詞（現在的程式只用政黨名） |
| ~~2026 資料是暫時的~~（2026-12-23 已換成正式資料） | 來自計票網站快照（11/29 00:21），有 11 個村里未決、雲林縣長差 173 票 | 頁面標明資料時間；中選會公告後重跑一次；在 `sync` 流程加「版本／抓取日期」欄位顯示在頁尾 |
| **鄉鎮界是 2010 年版** | 之後的行政區微調沒反映 | 頁尾已寫；若要更新改用內政部最新 TOWN 界線（需重做配對，約 0.5 天） |
| **圖資大小** | 立委 740 KB（壓縮 155 KB）最大 | 立委資料可再瘦身：政黨票與區域票分檔、鄉鎮數字用整數陣列 |
| **維護成本** | 兩個專案、兩套工具鏈（Python＋Next） | 資料管線留在 `election-analysis`，網站只吃 JSON；用 `README` 的重跑步驟＋驗證數字當驗收 |

## 9. 需要你決定的三件事

1. 路徑用 **`/election`**（建議）還是 `/tools/election-map`？
2. 要不要先做**階段 0（MVP，半天）**讓網站上先有連結，再慢慢改寫？
3. 授權部分，要我先去查中選會與 g0v 的授權條款再開始嗎？
