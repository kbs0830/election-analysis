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
| 4 | 2026 結果 vs 2022（開票資料出來後） | （待寫） | 規劃中 |

## 規則

- 數字只寫實測、能重跑出來的；來源附在文章底部
- 政治立場中立：只呈現資料，不評論候選人或政黨
- 不寫死使用者路徑，用 `src/paths.py`
