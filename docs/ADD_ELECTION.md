# 新增一屆選舉（例：2028 總統＋立委）

目標：中選會公布資料後，**一個指令更新、一個指令同步到網站、跑測試、push**。不用改程式。

## 總統、立委、公投（2028 就是這種）

不用登記年份：`fetch_more`／`fetch_town`／`fetch_legislator`／`fetch_ref` 都是從中選會的 `list/*.json` 自動找出所有 `has_data` 的屆次，已抓過的檔案會跳過。

```powershell
# 1. 有沒有新資料？（有新的用代碼 3 結束，並列出來；沒有就說資料是最新的）
.venv\Scripts\python src\update.py --check

# 2. 一鍵更新：抓 → 清理 → build_site → export_json → validate（約幾分鐘，主要是抓鄉鎮檔）
.venv\Scripts\python src\update.py
```

GitHub 上的 `check-new` 每週一會自動跑第 1 步，有新的屆次就開一張 issue 提醒，不會自動更新資料。

最後 `validate` 會印「每個資料集最新一屆」的摘要（屆數、縣市數、有效票合計）。**拿新聞上的數字對一下**（總統三組得票、政黨票比例、立委區域席次是否 73），驗證沒有 0 錯誤才往下。

```powershell
# 2b. （選用）打包成 zip，內含 SHA256SUMS；要先 commit 再跑 export_json，不然會拒絕打包
.venv\Scripts\python src\export_json.py
.venv\Scripts\python src\bundle.py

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
| `validate` 說「縣市有效票 ≠ 鄉鎮加總」 | 中選會那個縣市的鄉鎮檔不完整（例：2005 新竹市議員）。先看是不是 `prepare_*` 把鄉鎮配錯，確定是官方資料就比照 `council_county_extra.csv` 的做法，縣市層級改用選區加總 |
| `validate` 說「地圖找不到這些鄉鎮」 | 行政區改名或新設。`geo.py` 用「去掉區鄉鎮市的名字」配對；真的是新區要更新邊界檔（`SOURCES.md` 的 g0v 來源是 2010 年版） |
| 總統當年有重新計票／補選 | 照 `fetch_cec.py` 的 `REDO` 做法補一筆 theme |
| 公投（不是每年有） | 同上自動；`config/notes.json` 的 `caveats` 若有舊的「快照」說明，官方數字到了就刪掉那一條 |
| 頁面「讀圖前要知道」的註記 | 改 `config/notes.json` 的 `caveats`（不是改網站程式），重跑 `update.py --skip-fetch` 再 sync |

## 縣市長、議員、村里長（2030 才輪到）

四年一輪，三個選舉同一天。2026 已全部改用中選會選舉資料庫，跟歷屆同一套資料夾與清理程式；抓取用 `src/fetch_official.py <投票日>`（一次一個、間隔 2 秒以上，被擋會停下來。資料庫會擋連續請求，不要用 8 條同時抓的舊腳本去抓新的一屆）。

1. `config/datasets.json` 的 `mayorCycles` 加一列 `("2030", "2030-11-28")`（投票日以中選會公告為準）。`update.py --check` 發現新的縣市長屆次但沒登記時會提醒。
2. 資料庫有資料之後：`python src\fetch_official.py 2030-11-xx --stage check` 看欄位，再不加 `--stage` 抓全部，然後 `python src\update.py --only president,local --skip-fetch` 重產（縣市長的鄉鎮資料在 `prepare_town`，屬 president 組）。以前的做法是 `python src\update.py --local`（會跑 `local` 組：縣市長、歷屆分析、議員、村里長）。2030 若又是先出現在計票網站，要複製 `fetch_cec2026.py`／`fetch_council2026.py` 的做法（改網址的年份與代碼），之後再換成資料庫版。村里長同票的官方檔只標「?」、不註記抽籤結果，`prepare_village.py` 記成 pending；計票網站沒辦選舉的村里會出現「方零二」這種測試名字，不要當真。
3. `analysis.py` 的 `END`（連續執政年數的終點）會自動取 `MAYOR_CYCLES` 最後一輪的投票日，不用改。
4. `config/notes.json` 的 `nominal`：先看新一屆「換黨」的縣市，有人只是登記的政黨欄改變（同一人改登記）才補一條，地圖會用虛線標出。

## 新增一種選舉（例：原住民立委、地方性公投）

**所有定義都在 `config/datasets.json`**（Python 與網站讀同一份；`export_json.py` 產生 `dist/election/datasets.json`，`sync-election.js` 複製到 kbs0830 的 `src/lib/election/`，`meta.json` 的 `configHash` 讓網站測試抓得到沒同步）：

| 區塊 | 內容 |
|---|---|
| `parties` | 政黨顏色、簡稱、備用色 |
| `datasets[]` | 每個資料集：`id／label／file／kind／builder／cycles／group／turnoutRange／exactSums／detect／metrics／ui` |
| `groups`、`defaultGroups` | `update.py` 每一組要跑哪些抓取、清理腳本 |
| `mayorCycles` | 縣市長／議員／村里長的輪次與投票日（2030 加一列） |
| `vocab` | 設定檔允許用的名字（指標類型、取值方式、面板區塊、列表欄位）；`validate.py` 與網站測試都會檢查 |

**新增一個資料集的步驟**

1. 寫抓取與清理腳本（資料來源不同，這部分一定是新程式），輸出到 `data/processed/*.csv`。
2. `config/datasets.json`：
   - `datasets` 加一筆。`kind` 是 `candidate`（有候選人）／`party`（只有政黨）／`referendum`。`builder` 選 `build_site.py` 的 `BUILDERS` 裡現成的，記錄形狀跟現有的一樣就能用。
   - `metrics[]` 每個指標要有 `kind`：`party`（第一名政黨上色）、`pv`（政黨票）、`turnout`、`share`（某個比例，要 `value`＋`hi`）。文字寫在 `tip`（提示範本，`{name}／{v}／{n}`）、`note`（地圖說明，`{unit}`）、`long`（圖例標題）。
   - `ui` 寫畫面細節：`panel`（明細面板區塊，照順序）、`table`（列表表頭與兩欄算法）、`runLabel`、`tipSuffix`、`nodataNote`、`historyNote`、`seatsLabel`、`relation`（人口關係圖可選的縱軸）、`nominal`（縣市層級要不要標名義換黨）。
   - `groups` 加一組（或把腳本加進現有的組），`defaultGroups` 決定預設跑哪些。
3. `python src/update.py`（`validate.py` 會先檢查設定檔本身：id／file 重複、名字不在 `vocab`、腳本不存在）。
4. 網站：`node scripts/sync-election.js`，跑 `vitest run src/lib/election`。**資料集用到的指標、面板、列表欄位都在 `vocab` 裡時，網站程式一行都不用改**——測試會對每個資料集每個指標畫一次地圖，確認沒有 `undefined`／`NaN`。

**什麼時候還是要寫程式**（因為是「記錄的形狀」，不是設定）

| 狀況 | 要做的事 |
|---|---|
| 新的記錄形狀（欄位跟現有的不同） | `build_site.py` 加一個 builder 登記到 `BUILDERS`（用 `assemble`／`share_rows`／`seat_list` 共用骨架，只寫 `pack`） |
| 新的取值方式（`share` 的 `value`） | 網站 `model.ts` 的 `VALUES` 加一個函式，名字加進 `vocab.value`（兩邊的清單測試會逼你一起改） |
| 新的明細面板區塊／列表欄位算法 | `ElectionPanel.tsx` 的 `BLOCKS`、`ElectionTable.tsx` 的 `LEAD`／`LAST` 加一個，名字加進 `vocab`，`model.ts` 的 `PANEL_BLOCKS／TABLE_LEADS／TABLE_LASTS` 也加 |
| 全新的 `kind`（例如不是政黨也不是同意／不同意） | 網站 `view.ts`／面板要新增那一類的畫法，這是唯一還要動畫面邏輯的情況 |

## 檔案分工（改哪裡）

| 要改的 | 在哪 |
|---|---|
| 資料集、政黨色、輪次、更新組別、畫面文字 | `config/datasets.json`（`src/datasets.py` 讀；輪次由 `src/registry.py` 轉成 `MAYOR_CYCLES`） |
| 人工註記（名義換黨、頁面註記） | `config/notes.json`（進 git；`data/` 不進 git） |
| 一鍵更新的流程 | `src/update.py`（組別在 `config/datasets.json` 的 `groups`） |
| 驗證規則（會跑在每一屆） | `src/validate.py` |
| 匯出給網站的格式 | `src/export_json.py` → `dist/election/*.json` |
| 網站怎麼讀 | kbs0830：`src/lib/election/`（純函式＋單元測試）、`src/components/election/` |

## 輸出格式與相容性

| 檔案 | 內容 |
|---|---|
| `<file>.json`、`geo-town.json` | 整包，格式不變 |
| `summary/<file>.json` | 整包去掉 `town`、`tname`；看全台縣市只要這個 |
| `by-county/<縣市代碼>/<file>.json` | `{town, tname}`；`geo-town.json` 是 `{vb, t}`。該縣市沒有這種選舉的鄉鎮資料就沒有檔案 |
| `meta.json` | 原有欄位不變，另有 `schemaVersion`、`sourceCommit`、`sourceDirty`、`sha256`（不含 meta.json 自己）、`counties`（縣市 → 代碼） |
| `SHA256SUMS` | 全部 JSON（含 meta.json），`sha256sum -c SHA256SUMS` 可核對 |

`schemaVersion` 只在既有欄位或記錄形狀改變、讀的人要改程式時才加 1。`validate.py` 每次都確認切片拼回去跟整包相同、雜湊一致。
