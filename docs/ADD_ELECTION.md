# 新增一屆選舉（例：2028 總統＋立委）

目標：中選會公布資料後，**一個指令更新、一個指令同步到網站、跑測試、push**。不用改程式。

## 總統、立委、公投（2028 就是這種）

不用登記年份：`fetch_more`／`fetch_town`／`fetch_legislator`／`fetch_ref` 都是從中選會的 `list/*.json` 自動找出所有 `has_data` 的屆次，已抓過的檔案會跳過。

```powershell
# 1. 有沒有新資料？（有新的用代碼 1 結束，並列出來；沒有就說資料是最新的）
.venv\Scripts\python src\update.py --check

# 2. 一鍵更新：抓 → 清理 → build_site → export_json → validate（約幾分鐘，主要是抓鄉鎮檔）
.venv\Scripts\python src\update.py
```

最後 `validate` 會印「每個資料集最新一屆」的摘要（屆數、縣市數、有效票合計）。**拿新聞上的數字對一下**（總統三組得票、政黨票比例、立委區域席次是否 73），驗證沒有 0 錯誤才往下。

```powershell
# 3. 同步到網站（在 kbs0830 的 worktree 裡；會列出「＋總統新增：2028（2028-01-xx）」）
node scripts/sync-election.js
node node_modules/vitest/vitest.mjs run src/lib/election     # 資料契約測試（Git Bash 跑；格式不對會在這裡擋下）
node scripts/test-server.js start; node scripts/test-server.js e2e --port <port> e2e/election-map.spec.ts
# 4. 看一眼地圖（總統、立委切到 2028、點台北市、看鄉鎮），commit、push
```

網站端**不用改**的東西（都從資料讀）：輪次按鈕、上一屆比較、換黨標記、歷屆時間軸、頁面上的年份範圍（`meta.json`）、小區塊快速選擇、政黨顏色（未知的政黨用備用色）。

### 可能要手動的地方

| 狀況 | 做法 |
|---|---|
| 出現新政黨，顏色是備用的米色 | 在 `config/datasets.json` 的 `parties` 加色（Python 與網站讀同一份，重跑 `update.py --skip-fetch` 再 sync） |
| `validate` 說「縣市有效票 ≠ 鄉鎮加總」 | 中選會那個縣市的鄉鎮檔不完整（2004 雲林、台東是這樣）。先看是不是 `prepare_*` 把鄉鎮配錯，確定是官方資料就比照 `leg_county_extra.csv` 的做法，縣市層級改用選區加總 |
| `validate` 說「地圖找不到這些鄉鎮」 | 行政區改名或新設。`geo.py` 用「去掉區鄉鎮市的名字」配對；真的是新區要更新邊界檔（`SOURCES.md` 的 g0v 來源是 2010 年版） |
| 總統當年有重新計票／補選 | 照 `fetch_cec.py` 的 `REDO` 做法補一筆 theme |
| 公投（不是每年有） | 同上自動；`config/notes.json` 的 `caveats` 若有舊的「快照」說明，官方數字到了就刪掉那一條 |
| 頁面「讀圖前要知道」的註記 | 改 `config/notes.json` 的 `caveats`（不是改網站程式），重跑 `update.py --skip-fetch` 再 sync |

## 縣市長、議員、村里長（2030 才輪到）

四年一輪，三個選舉同一天。目前 2026 一部分來自計票網站（`fetch_*2026.py`，HTML），中選會資料庫上線後就能改成跟 2022 以前同一條自動流程（`fetch_town`、`fetch_council`、`fetch_village` 都是列表驅動）。

1. `src/registry.py` 的 `MAYOR_CYCLES` 加一列 `("2030", "2030-11-28")`（投票日以中選會公告為準）。`update.py --check` 發現新的縣市長屆次但沒登記時會提醒。
2. `python src\update.py --local`（會跑 `local` 組：縣市長、歷屆分析、議員、村里長）。2030 若又是先出現在計票網站，要複製 `fetch_cec2026.py`／`fetch_council2026.py` 的做法（改網址的年份與代碼），之後再換成資料庫版。
3. `analysis.py` 的 `END`（連續執政年數的終點）會自動取 `MAYOR_CYCLES` 最後一輪的投票日，不用改。
4. `config/notes.json` 的 `nominal`：先看新一屆「換黨」的縣市，有人只是登記的政黨欄改變（同一人改登記）才補一條，地圖會用虛線標出。

## 新增一種選舉（例：原住民立委、地方性公投）

資料集的定義集中在 `config/datasets.json`（Python 與網站讀同一份；`export_json.py` 產生網站用的 `dist/election/datasets.json`，`sync-election.js` 複製到 kbs0830 的 `src/lib/election/`）。

| 這種選舉像… | 要做的事 |
|---|---|
| 已有的一類（有候選人 candidate／只有政黨 party／公投 referendum），資料表欄位也相同 | 1. `config/datasets.json` 的 `datasets` 加一筆（id、label、file、kind、builder、cycles、group、turnoutRange、metrics、detect）<br>2. 抓取與清理腳本寫好、掛進 `update.py` 的 `GROUPS`<br>3. 跑 `update.py`、sync、測試。網站程式與 build_site 都不用改 |
| 記錄形狀不同（多了欄位、要新的面板） | 上面的步驟＋在 `build_site.py` 加一個 builder（用 `assemble`／`share_rows`／`seat_list` 共用骨架，只寫 `pack`）並登記到 `BUILDERS`；網站加對應的 kind 與 view／面板 |
| 新政黨顏色 | 只改 `config/datasets.json` 的 `parties`（網站讀同一份） |

`validate.py` 會先檢查設定檔本身（id／file 重複、kind／cycles 寫錯、缺欄位）。

## 檔案分工（改哪裡）

| 要改的 | 在哪 |
|---|---|
| 資料集定義、政黨色 | `config/datasets.json`（`src/datasets.py` 讀） |
| 縣市長／議員／村里長有哪幾輪 | `src/registry.py` |
| 人工註記（名義換黨、頁面註記） | `config/notes.json`（進 git；`data/` 不進 git） |
| 一鍵更新與有哪幾組 | `src/update.py` |
| 驗證規則（會跑在每一屆） | `src/validate.py` |
| 匯出給網站的格式 | `src/export_json.py` → `dist/election/*.json` |
| 網站怎麼讀 | kbs0830：`src/lib/election/`（純函式＋單元測試）、`src/components/election/` |
