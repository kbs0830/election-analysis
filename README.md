# 選舉數據分析 · Election Data Analysis

自己無聊研究的個人專案（**不是學校專案**）：用 Python 分析台灣選舉，把每個分析寫成部落格文章。
今年（2026）是九合一地方選舉，先從上一屆（2022）縣市長選舉開始。

位置：`C:\Users\user\Desktop\election-analysis`（獨立專案，不在網站 repo 裡；寫好的文章再複製到網站的 `content/blog/`，frontmatter 用 `series: "選舉數據分析"`）。

## 資料夾

| 路徑 | 放什麼 |
|---|---|
| `data/raw/` | 從中選會抓下來的原始 JSON（不進 git，可由 `src/fetch_cec.py` 重抓） |
| `data/processed/` | 清理後的 CSV（不進 git，可由 `src/prepare.py` 重產生） |
| `src/` | 可重複執行的 Python 腳本 |
| `figures/` | 輸出圖表 |
| `notebooks/` | 探索用，定案後搬進 `src/` |
| `SOURCES.md` | 資料來源、下載日期、授權 |
| `CLAUDE.md` | 給 Claude Code 的專案規則 |

## 怎麼跑

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python src\fetch_cec.py      # 1. 抓 2022 縣市長／直轄市長得票
.venv\Scripts\python src\prepare.py        # 2. 合併清理 → data/processed/mayor_2022.csv
.venv\Scripts\python src\map_2022.py       # 3. 畫政治版圖 → figures/map_2022_mayor.png
```

## 系列文章計畫

| # | 主題 | 腳本 | 狀態 |
|---|---|---|---|
| 1 | 2022 縣市長政治版圖（台灣地圖） | `fetch_cec.py`、`prepare.py`、`map_2022.py` | 進行中 |
| 2 | 兩黨得票率：藍綠誰在哪裡贏、贏多少（得票差、搖擺縣市） | （待寫） | 規劃中 |
| 3 | 2018 → 2022 版圖變化 | （待寫） | 規劃中 |
| 4 | 2026 結果 vs 2022 | （待寫） | 等 2026 資料，見下方待辦 |

## 規則

- 數字只寫實測、能重跑出來的；來源附在文章底部
- 政治立場中立：只呈現資料，不評論候選人或政黨
- 不寫死使用者路徑，用 `src/paths.py`

## 待辦：2026 資料（2026-11-29 接手）

2026-11-28 是投票日，當天還沒有開票資料，2022 的部分已完成。隔天接著做：

1. **找 theme_id**：打開 `https://db.cec.gov.tw/static/elections/list/ELC_C2.json`（縣市長）和 `ELC_C1.json`（直轄市長），
   找 `115年縣市長選舉`、`115年直轄市長選舉`（vote_date `2026-11-28`）的 `theme_id`。若 `has_data` 還是 false，代表中選會還沒上資料，晚點再試
2. **抓資料**：在 `src/fetch_cec.py` 的 `THEMES` 加兩筆（輸出檔名 `mayor_county_2026.json`、`mayor_municipal_2026.json`），網址規則同 2022；
   若有縣市重行選舉要另外加。登記到 `SOURCES.md`
3. **清理**：`src/prepare.py` 加 `year` 欄位，輸出 `mayor_2026.csv`（或合併成 `mayor_all.csv`）；斷言 22 縣市各 1 位當選人
4. **畫圖**：`map_2022.py` 改成吃年份參數（或抽出共用函式），產出 `map_2026_mayor.png`
5. **對照**：做 2022 → 2026 變化圖（哪些縣市換黨、得票率變化），這就是系列第 4 篇的主圖

注意：2026 的縣市界與 2022 相同（22 縣市），`twCounty2010.geo.json` 可沿用；若中選會端點改版，先重新查 `menus.json` 與 JS 檔裡的路徑。
