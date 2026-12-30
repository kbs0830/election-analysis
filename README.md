# 台灣選舉數據分析 · Taiwan Election Data

**[打開網站](https://election.kbs0830.com)** · **[English site](https://election.kbs0830.com/en/)** · [下載資料](https://election.kbs0830.com/catalog) · [怎麼引用](CITATION.cff) · [回報錯誤](CONTRIBUTING.md)

用公開資料看 1994–2026 年的台灣選舉：368 個鄉鎮市區、7,781 個村里、17,795 個投開票所，27 個中英文互動頁。只回顧已經公布的結果，不做民調，也不預測選舉。

| 選舉地圖 Election map | 政治斷崖 Political cliffs | 開票之夜重播 Election night replay |
|---|---|---|
| <a href="https://election.kbs0830.com"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/map-dark.jpg"><img src="docs/assets/map-light.jpg" alt="2024 總統選舉各鄉鎮市區領先政黨地圖" width="300"></picture></a> | <a href="https://election.kbs0830.com/cliffs"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/cliffs-dark.jpg"><img src="docs/assets/cliffs-light.jpg" alt="相鄰村里得票差最多的 200 條界線" width="300"></picture></a> | <a href="https://election.kbs0830.com/needle"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/needle-dark.jpg"><img src="docs/assets/needle-light.jpg" alt="用 2024 年真實結果重播開票，修正開票順序的影響" width="300"></picture></a> |

## 幾個發現 · Highlights

| 發現 | Finding | |
|---|---|---|
| 2021 年四案公投，各地同意率的高低有 98–99% 能從藍綠版圖看出來；2018 年五案同性婚姻與性平教育公投只有 10–19%。 | The party map accounts for 98–99% of the variation in Yes shares across townships in the four 2021 referendums, but only 10–19% in the five 2018 votes on same-sex marriage and gender education. | [公投](https://election.kbs0830.com/referendum) · [EN](https://election.kbs0830.com/en/referendum) |
| 五次軌道通車，車站 1 公里內的村里跟條件相近的村里比，20 項檢定都看不出選票因此改變。看不出影響，不等於證明沒有影響。 | Across five rail openings, none of 20 tests shows a vote change within 1 km of the new stations. That is not proof of no effect. | [軌道通車](https://election.kbs0830.com/causal) · [EN](https://election.kbs0830.com/en/causal) |
| 相鄰兩個村里的差距，中位數只有 3.9 點；最陡的 200 條界線至少差 48.7 點，其中 129 條兩邊的原住民比例差很多。 | Neighbouring villages differ by a median of 3.9 points. The 200 steepest borders differ by at least 48.7, and 129 of them separate places with very different Indigenous shares. | [政治斷崖](https://election.kbs0830.com/cliffs) · [EN](https://election.kbs0830.com/en/cliffs) |
| 把各地原本的高低算進去後，17,795 個投開票所裡，無效票率異常的在總統票剩 1 個、政黨票剩 16 個。 | After allowing for ordinary local differences, 1 of 17,795 polling stations has an unusual share of invalid ballots in the presidential vote, and 16 in the party-list vote. | [投開票所](https://election.kbs0830.com/stations) · [EN](https://election.kbs0830.com/en/stations) |

## English overview

An independent project that analyses Taiwan’s elections and referendums from 1994 to 2026 using open data from the Central Election Commission, the Ministry of the Interior and the Ministry of Finance. Every page is available in [English](https://election.kbs0830.com/en/).

- **Static and offline.** Download the repository and open `site/index.html`; no server or installation is needed (Chinese version).
- **Checked against official totals.** `src/validate.py` compares the processed data with the figures published by the Central Election Commission.
- **Open data.** 16 CSV files with field descriptions and SHA-256 in the [catalogue](https://election.kbs0830.com/en/catalog), also described in [Croissant](https://election.kbs0830.com/croissant.json) and [Frictionless](https://election.kbs0830.com/datapackage.json) formats.
- **Limits.** Patterns across townships or villages do not show how individuals voted. Nothing here is a poll or a forecast.
- **Reproduce.** Python 3.14; the steps are in 「怎麼跑」 below (in Chinese). Code: MIT. Data: Open Government Data License, version 1.0.

---

## 關於這個專案

自己無聊研究的個人專案（**不是學校專案**）：用 Python 分析台灣選舉，把每個分析寫成部落格文章。
今年（2026）是九合一地方選舉，先從上一屆（2022）縣市長選舉開始。

獨立專案（不在網站 repo 裡）：寫好的文章再放到 [kbs0830.com 部落格](https://kbs0830.com/blog)，系列名稱「選舉數據分析」。

## 看成果（互動網站）

最快：雙擊專案根目錄的 **`啟動.bat`**→ 用預設瀏覽器直接開 `site/index.html`，**不需要伺服器、不需要 Python**。
（真正的啟動邏輯在 ASCII 檔名的 `start-site.bat`：`.bat` 內容不能放中文，cmd 用系統 ANSI 碼頁讀檔，UTF-8 中文會變亂碼而找不到檔案。）
手動：直接雙擊 `site/index.html`。要用本機伺服器預覽：`cd site; python -m http.server 8765`。

功能：
- **縣市長**（1997/98–2026，8 輪）、**總統**（1996–2024，8 屆）、**立委**（區域立委 1995–2024 共 9 屆＋不分區政黨票 2008–2024 共 5 屆，縣市含區域席次）、**議員**（直轄市＋縣市議員 1998–2026，最大政黨、無黨籍占比、各縣市當選席次）、**村里長**（2010 五都、2014–2026：政黨、女性占比、無競爭占比、投票率，彙總到鄉鎮）、**公投**（全國性 22 案＋2022 修憲複決，2004–2026）；政黨版圖／同意率／投票率等顏色
- 全台縣市地圖 → 點縣市按「看鄉鎮」→ **368 個鄉鎮市區**的地圖（每個縣市自動放大）
- 點任何縣市／鄉鎮：前三名得票、領先票數、投票率、**歷屆時間軸**（連續執政屆數、換黨次數、每屆當選人）
- 「標出與上一屆不同黨的地方」；跳到下拉選單；底下有列表
- 另外二十六頁：提名賽局（`sntv-game.html`，議員選區兩黨各派幾人會拿幾席、過去派太多還是太少、少拿的席次到誰手上、M+1）、小黨與門檻（`third-party.html`，八個小黨五屆的興衰、沒過 5% 門檻的票在哪裡、派人參選能不能拉高政黨票、換一個門檻席次差多少）、政治職涯（`careers.html`，把每次參選串成同一個人：換跑道、換黨、議會連任與新人）、女性參政（`gender.html`，里長到縣市長四個層級的提名與當選、議員扣掉婦女保障名額剩幾席、政黨有沒有把女性派到難選的選區）、投票率（`turnout.html`，投票率多升的地方哪個黨的得票率跟著升，每一屆分開算；任兩次投票的投票率差；同一天兩張票差多少）、兩輪決選（`runoff.html`，第一名沒過半的 158 場選舉，其他人的票要有幾成流向第二名才會換人；是算術，不是預測）、人口與立委席次（`drift.html`，73 席照人口重算，哪些縣市該多一席、少一席）、得票集中度（`turf.html`，議員和立委候選人的票是不是都來自一個地方）、候選人個人票（`personal-vote.html`，立委候選人比自己政黨的政黨票多拿或少拿幾點）、軌道通車（`causal.html`，新車站開了以後附近的選票有沒有變；結果是看不出來）、政治斷崖（`cliffs.html`，只隔一條村里界卻差很多的地方；忘掉縣市界重新分區）、開票之夜重播（`needle.html`，用 2024 年結果重播、修正開票順序，不是即時開票）、情境沙盤（`scenario.html`，自己調支持度看誰會過半，不是預測）、投開票所（`stations.html`，17,795 個所的里內差異、無效票、末位數與負荷）、地方政治（`local-power.html`，議員配票、婦女保障名額、沒有對手的里長）、鄉鎮選舉檔案（`profile.html`，可列印）、開放資料目錄（`catalog.html`）、村里地圖、23 案公投專題（`referendum.html`）、選舉章魚哥（`bellwether.html`）、票去哪了（`flow.html`）、三十年走勢（`history.html`）、社經模型（`model.html`）、六都選區重畫（`redraw.html`）、投票雙胞胎（`twins.html`）、國會席次模擬與選區畫法（`seats.html`）
- **手機版**：地圖全寬、年份橫向滑動、底部抽屜顯示明細（點右側 ▴ 展開）、觸控友善

資料更新後重產：`python src\build_site.py`（會把資料與簡化後的地圖重新內嵌進 `site/index.html`）。

**跟 kbs0830.com 的關係**：最後沒有整合進去，獨立放在 <https://election.kbs0830.com>，舊網址 `kbs0830.com/tools/election-map` 會轉過來。當時的評估留在 [docs/INTEGRATION_PLAN.md](docs/INTEGRATION_PLAN.md)。

## 資料夾

| 路徑 | 放什麼 |
|---|---|
| `data/raw/` | 從中選會抓下來的原始 JSON（不進 git，可由 `src/fetch_cec.py` 重抓） |
| `data/processed/` | 清理後的 CSV（不進 git，可由 `src/prepare.py` 重產生） |
| `src/` | 可重複執行的 Python 腳本 |
| `figures/` | 輸出圖表 |
| `site/` | 互動網站：`template.html`＋`src/build_site.py` 產生單檔 `index.html`（可直接雙擊開，資料與簡化地圖都內嵌） |
| `notebooks/` | 探索用，定案後搬進 `src/` |
| `SOURCES.md` | 資料來源、下載日期、授權 |
| `CLAUDE.md` | 給 Claude Code 的專案規則 |

## 怎麼跑

**日常更新（例：2028 總統＋立委公布後）只要一個指令**，細節與檢查表見 [docs/ADD_ELECTION.md](docs/ADD_ELECTION.md)：

```powershell
.venv\Scripts\python src\update.py --check   # 中選會有沒有我們還沒有的屆次
.venv\Scripts\python src\update.py           # 抓 → 清理 → 產生網站與 JSON → 驗證（總統、立委、公投；產生資料時最多同時跑 4 支，`--jobs 1` 改成一支一支來）
```

資料集、政黨色、輪次、更新組別、畫面文字集中在 `config/datasets.json`，人工註記在 `config/notes.json`，驗證規則在 `src/validate.py`。下面是各步驟個別怎麼跑。


```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python src\fetch_geo.py       # 0. 縣市界、鄉鎮界（約 13 MB，核對 SHA-256）
.venv\Scripts\python src\fetch_cec.py       # 1a. 抓 2022 縣市長／直轄市長得票（舊資料庫 JSON）
.venv\Scripts\python src\fetch_official.py 2026-11-28   # 1b. 抓 2026 縣市長、議員、村里長的正式檔（約 9 分鐘）
.venv\Scripts\python src\prepare.py         # 2. 合併清理 → data/processed/mayor_all.csv（含當選人檢查）
.venv\Scripts\python src\map_mayor.py 2022  # 3. 畫版圖：2022／2026／diff（換黨對照）
# 4. 歷屆分析（先 fetch_history.py 抓 1994–2018）→ docs/tenure_analysis.md
.venv\Scripts\python src\fetch_history.py
.venv\Scripts\python src\analysis.py
.venv\Scripts\python src\report.py
# 4b. 鄉鎮層級（總統、縣市長；約 700 個檔案，抓一次要 3 分鐘）
.venv\Scripts\python src\fetch_more.py
.venv\Scripts\python src\fetch_town.py
.venv\Scripts\python src\prepare_town.py
# 4c. 公投（23 案，約 1000 個檔案）
.venv\Scripts\python src\fetch_ref.py
.venv\Scripts\python src\prepare_ref.py
# 4d. 議員（每屆用自己的縣市代碼；一次一個、間隔 2.5 秒）
.venv\Scripts\python src\fetch_council.py
.venv\Scripts\python src\prepare_council.py
# 4d-2. 國會席次模擬（site/seats.html；資料來自 fetch_legislator.py）
.venv\Scripts\python src\build_seats.py
# 4d-3. 章魚哥排行（site/bellwether.html；要先有村里地圖與 cartogram.py 的輸出）
.venv\Scripts\python src\build_bellwether.py
# 4d-4. 票數變化拆解與選民流向（site/flow.html；要先有村里地圖與 cartogram.py 的輸出，約 1 分鐘）
.venv\Scripts\python src\build_flow.py
# 4d-5. 行政區沿革對照表 → site/history/*.csv，再算三十年走勢（site/history.html；約 1 分鐘）
.venv\Scripts\python src\admin_history.py
.venv\Scripts\python src\trajectory.py
# 4e. 村里長
.venv\Scripts\python src\fetch_village.py
.venv\Scripts\python src\prepare_village.py
.venv\Scripts\python src\fetch_village_map.py         # 村里界、2012–2024 總統、2024 政黨票與六都區域立委村里得票（約 200 MB；要先跑過總統與 4f）
.venv\Scripts\python src\prepare_village_detail.py   # 每個村里一列，村里地圖用（docs/VILLAGE_MAP.md）
.venv\Scripts\python src\build_village_geo.py         # 村里界切片與對名報告
.venv\Scripts\python src\build_village_lisa.py        # 村里群聚檢定（10 萬次置換＋多重比較校正，單核心約 3 分鐘）
.venv\Scripts\python src\build_village_site.py        # 村里地圖頁的資料 → site/village/*.js（要在 cartogram.py 之後）
.venv\Scripts\python src\build_local.py             # 地方政治頁的資料 → site/local-power-data.js（要先跑過 fetch_council.py、prepare_village_detail.py、cartogram.py；約 10 秒）
.venv\Scripts\python src\fetch_station.py           # 2024 每個投開票所的總統票與政黨票（88 個檔、約 194 MB，已有就跳過）
.venv\Scripts\python src\build_station.py           # 投開票所頁的資料 → site/stations-data.js、site/station/*.js（約 15 秒）
.venv\Scripts\python src\build_scenario.py          # 情境沙盤的模型與回測 → site/scenario-data.js（要在 build_seats.py、cartogram.py 之後；約 5 秒）
.venv\Scripts\python src\build_needle.py            # 開票之夜重播的資料與 500 種順序的檢查 → site/needle-data.js（要在 fetch_station.py、fetch_village_map.py 之後，要有 node；約 1 分鐘；--fit 重估變異）
.venv\Scripts\python src\build_cliffs.py            # 政治斷崖與自然分區 → site/cliffs-data.js（要在 build_village_geo.py、fetch_demographics.py、cartogram.py 之後；約 30 秒）
.venv\Scripts\python src\build_causal.py            # 軌道通車與選票 → site/causal-data.js（要在 fetch_village_map.py、fetch_demographics.py 之後；約 1 分鐘）
.venv\Scripts\python src\build_personal.py          # 候選人個人票 → site/personal-vote-data.js、data/processed/leg_cands.csv（之後要跑 build_profile.py 更新下載檔）
.venv\Scripts\python src\build_turf.py              # 得票集中度 → site/turf-data.js、data/processed/turf_cands.csv（之後要跑 build_profile.py 更新下載檔）
.venv\Scripts\python src\build_drift.py             # 人口與立委席次 → site/drift-data.js、data/processed/seat_apportionment.csv（在 build_personal.py 之後、build_profile.py 之前）
.venv\Scripts\python src\build_runoff.py            # 兩輪決選 → site/runoff-data.js、data/processed/runoff.csv（在 build_site.py 與 build_personal.py 之後、build_profile.py 之前）
.venv\Scripts\python src\build_turnout.py           # 投票率 → site/turnout-data.js、data/processed/turnout_effect.csv（在 build_village_site.py、build_station.py、build_referendum.py 之後、build_profile.py 之前）
.venv\Scripts\python src\build_gender.py            # 女性參政 → site/gender-data.js、data/processed/gender_level.csv（在 cartogram.py 之後、build_profile.py 之前）
.venv\Scripts\python src\build_careers.py           # 政治職涯 → site/careers-data.js、data/processed/council_turnover.csv（build_profile.py 之前）
.venv\Scripts\python src\build_third.py             # 小黨與門檻 → site/third-party-data.js、data/processed/threshold_waste.csv（cartogram.py、build_seats.py 之後，build_profile.py 之前）
.venv\Scripts\python src\build_sntv.py              # 提名賽局 → site/sntv-game-data.js、data/processed/council_nomination.csv（build_profile.py 之前）
.venv\Scripts\python src\fetch_rail.py              # 車站座標 → config/rail_stations.json（只有改車站清單時才要跑）
.venv\Scripts\python src\build_redistrict.py          # 六都選區抽樣 → site/redraw-data.js（席次頁用；6 個核心約 20 分鐘，`--jobs` 改核心數，結果一樣；資料固定是 2024，不用每次跑；中斷了再跑會接著做）
# 4f. 立委（約 660 個檔案）
.venv\Scripts\python src\fetch_legislator.py
.venv\Scripts\python src\prepare_legislator.py
# 4f. 社群分享圖 → site/og.png（圖有進 git，不用每次跑；要 node 與 Chrome）
node src\og_image.mjs

# 5. 產生互動網站 → site/index.html（預覽：cd site; python -m http.server 8765）
.venv\Scripts\python src\build_site.py
# 6. 地圖的進階功能（都要先有 build_site.py 的輸出；src\update.py 會自動依序跑）
.venv\Scripts\python src\fetch_demographics.py     # 所得、教育、年齡（約 6.5 MB，已有就跳過）
.venv\Scripts\python src\prepare_demographics.py
.venv\Scripts\python src\bym2.py                   # 社經條件加鄰近效應的模型 → site/model-data.js（約 20 秒；要先有 cartogram.py 的輸出）
.venv\Scripts\python src\build_referendum.py       # 23 案公投跟藍綠版圖的關係 → site/referendum-data.js（約 5 秒；同上）
.venv\Scripts\python src\build_profile.py          # 一鄉鎮一份檔案、可下載的 CSV 與目錄（約 5 秒；最後跑）
.venv\Scripts\python src\swing.py                  # 得票消長、波動指數、同日分裂投票
.venv\Scripts\python src\cartogram.py              # 六角格、人口圓、全台鄉鎮底圖
.venv\Scripts\python src\spatial_econ.py           # Moran's I、LISA（10 萬次置換＋多重比較校正，約 40 秒）、加權迴歸與殘差
.venv\Scripts\python src\build_twins.py            # 投票雙胞胎（site/twins.html 的資料）
```

獨立版網頁放在 <https://election.kbs0830.com>（Cloudflare 靜態網頁）。改了網頁不會自動更新：先跑 `python src/make_public.py`，再到 `deploy/` 跑 `npx wrangler@4 deploy`。
部署的版本把資料切小：進頁面只載縣市摘要，點了縣市才載那個縣市的鄉鎮資料，瀏覽器會核對每個檔的 SHA-256（清單也在 `data/meta.json`）。`site/` 仍是整包，雙擊就能開。

獨立版網頁的網址會記住畫面（`#ds=P&y=2024&m=swing&c=*&view=pop&cmp=M|2026|party`），可以直接分享；`[`、`]` 換屆，空白鍵播放。

測試（合成資料，不需要下載任何東西；GitHub Actions 也跑同一組）：

```powershell
.venv\Scripts\pip install --require-hashes -r requirements-dev.lock   # 跟 CI 同一批版本；改了 requirements*.txt 要跑 src\lock.py 重新產生
.venv\Scripts\python -m ruff check src tests
.venv\Scripts\python src/check_js.py         # 網頁程式的型別檢查（TypeScript，要有 Node；約 8 秒）
.venv\Scripts\python -m pytest -q
```

## 系列文章計畫

| # | 主題 | 腳本 | 狀態 |
|---|---|---|---|
| 1 | 2022 縣市長政治版圖（台灣地圖） | `fetch_cec.py`、`prepare.py`、`map_mayor.py` | 圖已完成，文章待寫 |
| 2 | 執政多久、多久換黨、得票差距（歷屆 1994–2026） | `analysis.py`、`report.py` → [docs/tenure_analysis.md](docs/tenure_analysis.md) | 數據分析完成，文章待寫 |
| 3 | 2018 → 2022 版圖變化 | （待寫） | 規劃中 |
| 4 | 2026 結果 vs 2022 | （待寫） | 圖已完成（`map_2026_mayor.png`、`map_2026_vs_2022_flips.png`），文章待寫 |

## 資料來源與授權

中央選舉委員會 2024 選舉資料庫(含選舉區資料)。此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出，使用者於遵守本條款各項規定之前提下，得利用之。政府資料開放授權條款：https://data.gov.tw/license

程式碼採 [MIT 授權](LICENSE)；MIT 只涵蓋程式碼，資料與地圖界線依各自的授權。

地圖界線：內政部「鄉鎮市區界線(TWD97經緯度)」（2025-03-18 版，已簡化）。此開放資料依政府資料開放授權條款進行公眾釋出，使用者於遵守本條款各項規定之前提下，得利用之。完整清單見 [SOURCES.md](SOURCES.md)。本專案非官方，結果以中選會公告為準。

## 規則

- 數字只寫實測、能重跑出來的；來源附在文章底部
- 政治立場中立：只呈現資料，不評論候選人或政黨
- 不寫死使用者路徑，用 `src/paths.py`

## 2026 資料（2026-12-23 換成正式資料）

- 來源是中選會「選舉資料庫」，跟歷屆同一套檔案與清理程式；抓取用 `src/fetch_official.py 2026-11-28`（176 檔、10.9 MB，一次一個、間隔 2 秒以上）
- 跟 11-29 開票夜快照（計票網站 HTML，原始檔還留在 `data/raw/`）比：只有台北市中山區兩位候選人差 353 票，議員完全相同；村里長 7,770 → 7,767（快照裡有 3 個村里看起來是計票網站的測試資料，候選人叫「方零二」這類名字，正式檔沒有這幾個村里）
- `prepare.py` 會檢查：22 縣市各 1 位當選人、當選標記 = 該縣市最高票
- 雲林縣長、花蓮縣長選後重新計票，中選會 2026-12-18 公告更正：雲林差 173 → 150 票、花蓮差 357 → 238 票，當選人不變；台中市議員第 4 選舉區的得票數也有更正。水上鄉水上村、新園鄉田洋村的村長驗票後同票，抽籤換人。2026-12-26 查過，資料庫的檔還是 11-30 的版本，所以網站用重新計票前的數字並加註；資料庫更新後重抓
- 結果：2026 國民黨 11、民進黨 10、無黨籍 1（新竹市）；對 2022 有 10 個縣市當選人所屬政黨不同

**解讀注意（寫文章時要交代）**：「換黨」是看當選人登記的政黨欄，有些不等於政治陣營真的變了
——新竹市高虹安（2022 民眾黨 → 2026 登記為無黨籍）、苗栗鍾東錦（2022 無黨籍 → 2026 登記為國民黨），這兩位是同一人連任。
金門縣則是換人：2022 陳福海（無黨籍）→ 2026 陳玉珍（國民黨），不屬於名義換黨。
文章要另外標出「名義換黨」與「實質換邊」，不要直接寫成 10 個縣市翻盤。

## 深淺色與色盲友善

六頁共用 `site/theme.js`、`site/theme.css`，`make_public.py` 發布時處理：樣式寫進頁面，所有程式（含各頁自己的）搬到 `js/` 裡的獨立檔。線上版的安全規則不准網頁裡有任何程式，所以不要用 `onclick="…"` 這種寫法，要用 `addEventListener`；寫了打包會失敗。預設跟系統，右上角可以切換並記住。頁面裡不要寫死顏色：樣式用 CSS 變數，政黨色過 `PREF.party()`、色塊用 `PREF.swatch()`、色階用 `PREF.seq`／`PREF.div`，改變時會送出 `prefs` 事件。

全站搜尋（Ctrl+K）：`site/search.js` 按了才載入，頁面清單直接讀導覽列；縣市、鄉鎮與每頁的關鍵詞在 `site/search-data.js`，由 `src/build_search.py` 產生。新增頁面要在那支程式的 `WORDS` 加一行，`tests/test_search.py` 會檢查。導覽列帶著地方走時，新頁面預設讀 `at=`。

安全規則也開了 Trusted Types（`deploy/_headers`）：寫入 `innerHTML`、載入程式檔都會先經過 `theme.js` 開頭的檢查，不合格就丟錯誤。用的是瀏覽器規定的 `default` 政策，各頁照平常寫，新頁面自動受檢查；新增別的動態程式檔時，要把路徑加進 `FILES`。列印（`beforeprint`）時頁面被暫停，不能寫 `innerHTML`，只能改樣式。
色盲模式換成藍、橘等色盲模擬下分得開的顏色，國民黨、民進黨以外的黨另外加網紋（民眾黨斜線、無黨籍圓點）。對比與色盲距離由 `tests/test_theme.py` 檢查。

## 三黨比例與兩個指標

首頁「總統」多兩種畫法（`src/spatial_econ.py` 的 `for_maps()` 產生數字，放在 `spatial.js`；「立委」有政黨票的三黨比例）：

- 三黨比例：每黨得票率除以全國得票率、三次方後正規化，再用 OKLab 混三個顏色；三黨都跟全國一樣就是灰色。看的是跟全國差多少，不是誰領先。民眾黨在一般模式改用黃色，因為青色夾在藍、綠中間分不出來。
- 兩個指標：兩大黨差距（−10、+10 點）× 投票率、所得中位數、大專以上學歷或 65 歲以上人口（三等份）。看單一縣市時用全台 368 個鄉鎮的切點。所得沒有縣市的中位數，只有鄉鎮圖。

## 票去哪了

`src/build_flow.py` → `site/flow.html`，分兩部分，不要混在一起講：

- 票數變化拆解是算術：得票＝選舉人數 × 有效票比例 × 得票率，用 Shapley 值分攤，加起來剛好等於票數變化。
- 選民流向是推論：只有村里總數，所以列範圍。範圍＝三種受限最小平方（全國村里、全國鄉鎮、各縣市分開）與「同溫層」強度 0–2 的聯集，加上鄉鎮抽樣，再放寬一點，最後用 Duncan–Davis 上下界截斷。
- 放寬幅度用一組已知答案的假資料決定，成績用另一組不同答案的假資料算，頁面照實列出抓到幾格。

## 三十年走勢與行政區沿革

`src/trajectory.py` → `site/history.html`，看 368 個鄉鎮 1996–2024 八屆總統選舉（民進黨得票率的對數勝算，減掉全國）：

- 把「沒變、慢慢漂移、逐屆晃動、在某一屆換水準」所有可能的說法列出來算機率，幅度與雜訊由 368 個鄉鎮一起估。機率 90% 以上才說有轉向。
- 結果：52 個有轉向，只用 2000 年以後重算仍是同一屆的剩 14 個，頁面分開列。換成百分點，名單幾乎全換（只剩 2 個一致），所以只講這 14 個，也不要講太滿。
- 假資料：說有轉向的 91–96% 真的有，完全沒有轉向時誤報最多 0.3%；代價是真的有轉向的只抓到 24–35%。
- 分不出典型類型：除了 31 個以山地、離島為主的鄉鎮，其餘分成 2–6 群的輪廓係數只有 0.20–0.25，沒有分群的假資料是 0.17–0.26。
- 限制：每地只有 8 個點；頭尾兩屆的變化不算；鄰近鄉鎮不獨立；不說明原因，也不代表以後不會再變。

英文版（`https://election.kbs0830.com/en/`，只在線上版有，`site/` 直接開沒有）：

- `src/i18n.py` 從網頁裡抽出中文句子，照 `i18n/en.json` 換成英文；`make_public.py` 產生 `en/`，**有一句沒翻就停下來**。改了網頁的中文之後跑 `python src/i18n.py` 看缺哪幾句，`python src/check_en.py` 檢查 `{0}` 與標籤。用語規則在 `i18n/GLOSSARY.md`。
- 地名、政黨、公投題目同時是資料的鍵，資料檔不動，由 `site/en.js` 在畫面上換。對照表 `i18n/names.json` 由 `src/build_names.py` 產生：鄉鎮與村里用內政部界圖裡的官方英文，其他寫在 `i18n/terms.json`。
- 多數候選人與小黨沒有官方英文，保留原文；2024 年前裁併的里用漢語拼音。

`src/build_station.py` → `site/stations.html`，2024 年 17,795 個投開票所（總統與不分區政黨票）：

- 核對：得票、有效、無效、投票數、選舉人數加總回 7,738 個計票村里全部 0 票差，得票加總回 368 個鄉鎮也是 0 票差；不符就停止產生。
- 得票率的加權變異拆成四層（縣市、鄉鎮、村里、同里的投開票所），最後一層占 9–17%；其中 2–5 個百分點是偶然就會有的。
- 里內差異用「每 100 票要換幾票」，只比有效票 300 以上的所，卡方檢定加 BH 校正。
- 無效票用 beta-binomial，預期值來自同鄉鎮其他所（不含自己）。政黨票 17,795 個所校正後剩 16 個，只用一般二項分布會標出 2,216 個。
- 資料沒有投票所地點與鄰的對應，看得到差異，看不到原因。

`src/build_scenario.py` → `site/scenario.html`，情境沙盤（**不是預測，沒有用民調**）：

- 選區兩邊的差距 = 2024 的差距 + 使用者設定的變化 + 地區一起動的部分 + 候選人的部分。前者從 1996–2024 八次總統選舉的 7 次擺盪估（Ledoit–Wolf 縮到「鄰近＋人口組成」的結構，壓成 73×6 的係數），後者從 2008–2024 立委選舉的 4 次擺盪估（自由度 4 的 t 分布）。
- 回測：每一屆只用以前的資料、給定當年實際的全國變化。2012、2016、2024 的席次落在 90% 範圍，**2020 超出**（實際 51 區，範圍 41–49）；四屆都不在 50% 範圍，所以席次範圍可能偏窄。單看選區，91% 落在 90% 範圍。
- 年齡層投給誰沒有資料，頁面要使用者自己假設，不從鄉鎮資料反推。
- 瀏覽器先抽好 5,000 次偏離（約 50 毫秒，只做一次），之後調滑桿每次約 25 毫秒。

`src/build_drift.py` → `site/drift.html`，人口與立委席次：

- 算法照中選會「第七屆立法委員應選名額分配方式」：不到基數的縣市先各 1 席，剩下的重算基數，再依餘數大小補；扣除原住民人口。選罷法第 35 條沒有寫算法，只寫扣除原住民人口與每 10 年重新檢討。
- **回測**：2017 年 11 月底（第 37 條的基準日）的人口算出現行 73 席，0 席差；中選會公布的 2017 年 8 月試算表，兩次基數與 22 縣市席次也都一樣。對不上的話程式會停。
- 2026 年 11 月底的人口：台中市、桃園市 +1，台北市、南投縣 −1。台北市只差 6,895 人就不會少。
- 推估 2029 年 11 月底（照條文推，2032 年選舉用的基準日）：再加上新竹市 +1（63%）、嘉義縣 −1（87%）。過去試四次，兩次全對、兩次錯 1 席。
- 推估用每年 11 月底的縣市人口趨勢，沒有做單一年齡的世代推移：只推 3 年，而且法定人口就是縣市總數。73 個選區的票值沒有比，只比到縣市。

`src/build_sntv.py` → `site/sntv-game.html`，提名賽局：

- 國民黨、民進黨都有提名、應選 2 席以上的 1,088 個議員選區，每一個都有純策略均衡；多數不只一種人數組合，但同一個選區每一種的席次都一樣。把整張表算完，不是用迭代找的。
- 照過去黨內不平均的分法：國民黨 123 個選區派太多、27 個太少；民進黨 118 個太多、16 個太少。票完全平均的話，太多的是 260 與 266 個。
- 少拿的席次：國民黨 852 席，民進黨 576 席，一半以上到了無黨籍或其他政黨手上。一次只改一個黨，不能相加。
- 限制：各黨總票數固定、不管婦女保障名額、用選完才知道的票數。候選人的票不是都能轉給同黨，所以不能說成當時該這樣提名。

`src/build_third.py` → `site/third-party.html`，小黨與 5% 門檻：

- 投給沒過 5% 政黨的票：2008 年 11.86%、2012 年 6.39%、2016 年 16.40%、2020 年 13.69%、2024 年 7.18%。五屆的不分區席次都先驗算到跟公告相同，不然程式會停。
- 補助款門檻用當時的規定：2008、2012 年 5%，2016 年 3.5%，2020 年起 3%。
- 派人選區域立委：同一個黨前後兩屆的變化，跟同縣市其他鄉鎮比，9 組合起來政黨票多 0.16 個百分點（0.07 到 0.24）。最多的是民眾黨 2020→2024，0.46（0.19 到 0.73）。
- 安慰劑檢查 −0.11（−0.23 到 0.01），勉強包含 0，而且只有 3 組能算，所以不當成派人的效果。
- 改門檻的試算假設每個人投一樣的票，不是預測。

`src/build_careers.py` → `site/careers.html`，政治職涯：

- 82,758 次參選串成 43,092 人。同名、同出生年、同性別才算同一人；出生年只在比對時用，產出檔不含出生年或年齡（`tests/test_careers.py`）。
- 同一天在兩地參選的不跨縣市串（1 組）；村里長只跟同縣市的其他職位串（5 組分不清楚的不串）。中選會標「現任」卻沒串到的，每一屆都沒有上屆同縣市的同名當選人，所以漏的是補選、遞補與改名。
- 議員任期中途選立委 247 次，29.1% 當選；沒有在任的 208 次，11.5%。立委任期中途選縣市長 73 次，46.6%；沒有在任的 107 次，14.0%。不是因果。
- 議員換黨後的得票（100 點＝一席），比同屆、同原黨、上次同樣結果而沒換黨的人：國民黨到無黨籍 −15.7（−19.3 到 −11.3）、民進黨到無黨籍 −27.3（−33.2 到 −21.0）、無黨籍到國民黨 +8.6（5.6 到 11.6）、無黨籍到民進黨 +10.8（5.7 到 15.4）。
- 2026 年議員 65.5% 是上屆連任，24.2% 第一次選就上。不含不分區立委、補選與遞補。

`src/build_gender.py` → `site/gender.html`，女性參政：

- 性別欄四個層級每一筆都有值（1994–2026）。最近一屆女性占當選人：村里長 23.0%、縣市議員 40.4%、區域與原住民立委 36.7%、縣市長 45.5%。
- 議員保障名額沿用 `build_local.py`，八屆 123 席，1997/98 年 30 席，2026 年 1 席。只換掉那幾席，不是「沒有這個制度會怎樣」。
- 選區難易（同黨政黨票得票率減該屆平均）：女性減男性，國民黨 −1.0（−3.0 到 0.9）、民進黨 +2.2（−0.1 到 4.5），看不出把女性派到難選的選區。
- 控制政黨票、現任、對手現任、屆別×政黨後，女性得票率：民進黨 +2.1（0.6 到 3.7），國民黨 +0.3（−1.3 到 2.0）。沒有控制知名度與經費，不能說成選民偏愛。

`src/build_turnout.py` → `site/turnout.html`，投票率：

- 斜率：兩屆的變化減掉同縣市（村里是同鄉鎮）的平均，用有效票加權；95% 區間是整個縣市一起重抽 4,000 次。用假資料試過，沒有關係時區間大多包含 0。
- 國民黨在總統選舉 7 次換屆裡，2 次投票率多升的地方得票率也多升（2012→2016、2016→2020），1 次相反（2004→2008），4 次分不出來。各屆合起來，總統 +0.37（0.01 到 0.65），縣市長 −0.24（−0.44 到 −0.06）。這是地方跟地方比，不能推到個人，也不是因果。
- 選舉人口徑：總統與政黨票每個鄉鎮的選舉人數相差不到 0.3%；2018 年起的公投 18 歲能投，比縣市長多 2–3%，頁面有標。2022 年嘉義市延期，沒有跟修憲複決同一天。
- 17,795 個投開票所加總後跟鄉鎮檔一票不差；61.8% 的投開票所總統票與政黨票投票數完全相同。

`src/build_runoff.py` → `site/runoff.html`，兩輪決選：

- 560 場選舉（總統 8、縣市長 187、區域立委 365）裡，158 場第一名沒過半：總統 2、縣市長 53、區域立委 103。縣市長含 2010 年合併前的台中、台南、高雄縣市 9 場，這些不在 `mayor_town.csv` 裡。
- 門檻 = 50% +（第一名 − 第二名）÷（2 × 其他人來投的票）。假設投給前兩名的人第二輪不變。其他人都來投時，16 場不到 55%，67 場 55–70%，75 場 70% 以上。
- 排序複選制：147 場的最後兩人一定是第一輪的前兩名，門檻可以直接用；另外 11 場第三名有機會追上第二名，沒有算。
- 每一場都套用使用者選的同一個比例，不推估選民真的會怎麼投。

`src/build_turf.py` → `site/turf.html`，得票集中度（區域議員與區域立委各五屆，3 個以上鄉鎮市區的選區，得票率 3% 以上的 2,962 位候選人）：

- 集中度＝要搬走幾成的票，分布才會跟全部選票一樣。同樣 4 個鄉鎮市區，選好幾席的議員中位數 24.5%，只選一席的立委 4.0%、只選一席的議員 4.4%。只比得票率 10–25% 的候選人，差距還在（19.7% 對 6.9%）。
- 同選區裡，同黨兩人的重疊比不同黨少 2.7 點（95% 區間 1.5–3.8）：有，但很小。
- 議員當選跟落選、連任跟沒連任，集中度都分不出來。
- 2024 六都立委（40 區 80 人）：最強的里 1 公里內平均多 1.0 點，3–5 公里剩 0.3 點，再遠沒有。國民黨跟民進黨候選人互減，才不會把小黨票多的里算成個人票。
- 沒有候選人的戶籍資料，所以不說是「故鄉」；縣市長沒有做；1998–2005 年議員有縣市缺鄉鎮得票，沒有做。
- **兩張票相減前要先過 `src/electorate.py`**：有效票差超過一成的地方直接停下來（政黨票含原住民選民，區域立委不含）。`tests/test_turf.py` 會檢查每一支同時讀兩張票的程式有沒有用它。

`src/build_personal.py` → `site/personal-vote.html`，候選人個人票（2008–2024 五屆 × 73 區，1,623 位候選人）：

- 兩黨候選人差距的高低，有 64%（2016）到 75%（2012）能從同一天的政黨票看出來；各屆區間都有重疊，看不出趨勢。
- 政黨票差距一樣時，現任那一方平均多 5.9 點（95% 區間 4.6–7.2）；現任本來就是贏家，不能當成因果。
- 同一人連選兩屆的相關 0.49，同黨換人也有 0.42，差距 0.07，區間包含 0，分不出是人還是地方。
- 板橋區分成第 6、第 7 兩個選區，跨屆對照要加區號，不然會配錯人；2008 年苗栗縣第 2 選區國民黨兩人參選，不進統計。
- 選情接近時小黨有沒有被棄保：74 位候選人，等級相關 0.03（p 0.83），**看不出來**。
- 每屆 12 個鄉鎮市區被切成兩區。2024 年用村里政黨票分開（竹北市除外），其他屆是估計；兩種算法在 2024 年平均差 0.4 點、最多 1.1 點。
- 政黨票的有效票比區域立委多出一成以上的 13 區次（台東、花蓮每一屆等）不進統計：政黨票含原住民選民，區域立委不含。硬算進去會變成 47–68%、現任 7.2 點；門檻改成 5% 或 20%，結論不變。
- 沒有標「禮讓」，也沒有把政黨合併成陣營：資料裡看不出來，只標哪些選區有大黨沒提名。總統、縣市長三腳督沒有同一天的政黨票可以對照，沒有做。

`src/build_causal.py` → `site/causal.html`，軌道通車與選票：

- 結論：**看不出影響**。5 次通車 × 4 個數字（民進黨、國民黨、其他、投票率）、車站 1 公里內，20 個檢定校正後 0 個過關（單看也是 0 個 p ≤ 0.05）。五次合計民進黨 +0.1、國民黨 −0.1、投票率 +0.3 點；得票率平均不到 0.7 點的影響本來就看不到。
- 換成跟假車站的平均比，高雄鐵路地下化與五次合計的投票率 p 約 0.03，校正後仍不過關。高雄地下化、環狀線、五次合計的藍綠得票率，以及台中綠線的投票率，通車前就落在假車站範圍外，比較不可靠。
- 對照：同縣市、離新車站超過 3 公里、通車前條件最像的 5 個村里。單一事件時等於雙向固定效應的事件研究；合併時每一批只跟沒有新車站的比（Callaway–Sant'Anna）。
- 判斷用搬站檢定（整組車站旋轉、搬到全台別處，200–400 組），不用鄉鎮群聚標準誤，因為鄉鎮只有 2–7 個。原本只搬到同縣市，但高雄市區幾乎都在新車站 3 公里內，搬不開，看過樣本數後改成全台。
- 合成控制用同縣市鄉鎮；環狀線通車前就湊不像（平均差 1.4 點），標成不能用。高鐵新站（苗栗、彰化、雲林）附近村里太少、通車前只有一次選舉，沒有算。
- `tests/test_causal.py` 用合成資料確認：加 3 點量得回來，不加時假陽性接近 5%。

`src/build_cliffs.py` → `site/cliffs.html`，政治斷崖與重新分區：

- 相鄰：村里界圖原始座標裡真的共用的線段，加起來 50 公尺以上，21,245 條（只碰到一點的不算）；本島 7,594 個村里連成一塊。
- 斷崖強度：2016、2020、2024 總統的民進黨減國民黨，每次都同一邊高，取差最少的一次。村里資料最早 2012 年，公投沒有村里資料。
- 檢定：兩側縣市固定，村里在縣市裡任意重排，把所有配對算完得到精確 p 值，再做 BH 校正。**校正後 0 條顯著**；p ≤ 0.05 的只有 1.5%，比隨便排的 5% 還少，也就是相鄰的里本來就比較像。
- 分區：348 個本島鄉鎮，REDCAP full-order Ward，不輸入縣市名。八次總統分 22 區解釋 93%，現行 19 個縣市 50%；分區是照同一份資料切的，本來就會比較高。
- 沿縣市界從北到南試切一刀，總統票差異最大的在南投、雲林之間（大致是濁水溪）；2018 同婚公投（第 10、14 案）在新北市以南。

`src/build_needle.py` → `site/needle.html`，開票之夜重播（**不是即時開票**，開票順序是假設的）：

- 得票率 = 2020 同村里 + 人口條件與所大小 + 縣市 + 鄉鎮 + 村里 + 這個所自己的偶然；投票率另外用同樣結構推。每一項都是常態，逐層消去就有精確答案（`tests/test_needle.py` 跟直接解整個矩陣核對），一次約 10 毫秒。
- 17,795 個所有 17,690 個（99.4%）對得到 2020 同村里。沒有用 2020 的投開票所資料，所號能不能對上沒有量。
- 500 種順序（小所先、隨機各半），95% 範圍在開到 5／10／20／50% 時，總統票包住 98／98／97／95%，政黨票 96／96／93／90%。單看小所先，政黨票開到 50% 只有 82%，範圍偏窄。
- 變異用 2016、2020 總統的村里資料估，兩次取較大。2024 總統票第一次檢查沒過（小所先開到 50% 只包住 66%），加了「所大小」與「同里差異現場估」才過，所以不算完全沒看過的考題；政黨票沒有拿來調過。所有順序都是同一場選舉，換一場不保證一樣準。
- 開票資料的 JSON 格式 `needle-1`：`{format, race: "P"|"L", boxes: [[縣市, 鄉鎮, 村里, 所號, 民進黨, 國民黨, 民眾黨, 其他, 無效], …]}`，照開出來的順序。

`src/build_local.py` → `site/local-power.html`，縣市議員 1998–2026 與村里長 2010–2026：

- 婦女保障名額：得票排在應選名額之外、靠女性名額當選的人，八屆 123 位（1998 30、2002 33、2005/06 26、2009/10 16、2014 9、2018 4、2022 4、2026 1）。2009 年起推算結果必須跟中選會的 `!` 註記逐人相同，不同就停止產生；1998–2006 沒標，用選區概況的當選人數與女性當選人數推回去。只比「票數低於最高票落選男性」會多算（花蓮縣 2009 年第 1 選區）。
- 配票：同黨在選區的票平均分配最多能當選幾人，跟實際席次比。別人的票固定不變，是事後的上限。
- 村里長：連續 4 屆以上只有一人參選的 515 個，跟老年人口比例的相關係數只有 0.09。

`src/admin_history.py` → `site/history/towns.csv`、`villages.csv`，從歷屆名冊推出來的沿革：

- 鄉鎮 368 個全部對得上，124 個改過名稱或升格，合併的只有台南市中區＋西區 → 中西區。
- 村里比對 2010（只有五都）、2012、2016、2020、2024、2026 的名冊，2014、2018、2022 用來看改變最早出現在哪一次。只有總統選舉有各里選舉人數，所以只有 2012–2024 能推定改名、併入、拆出（人數差 5% 以內、而且只有一種解釋）；一個鄉鎮動到超過 4 個里就不推，標「不可直接比」。
- 名稱沒變、只調整界線的看不出來；沒有面積加權，因為沒有歷年的村里界圖。村里地圖另外用選舉人數突增突減標「界線可能調整過」。

## 社經模型（BYM2）

`src/bym2.py` → `site/model.html`：2024 總統得票率對六個條件（年齡中位數、大專以上、所得、原住民占比、20–39 歲占比、淨遷入率），加上鄰近效應，跟一般迴歸並列。

- 得票率是連續數字，係數與空間效應能直接積分，只剩兩個參數，用格子算後驗再獨立抽樣。不用 MCMC、不用顯示卡，也沒有 R-hat／ESS。
- 民進黨：殘差 Moran's I 0.70 → 0.00，蓋住一個鄉鎮再猜的誤差 8.6 → 4.1 點。群聚是移到鄰近效應那一項，不是被六個條件解釋掉（φ 約 0.96）。
- 假資料 100 次：95% 區間蓋到答案的，BYM2 95.7%、一般迴歸 59.7%。
- 鄉鎮的平均關係，不能推到個人，也不是因果。

`site/redraw.html` 是六都 48 席的選區專題頁，跟席次頁共用 `redraw-data.js`，沒有另外計算。

## 公投專題

`src/build_referendum.py` → `site/referendum.html`：2004–2026 年 23 案全國性公投，368 個鄉鎮的同意率有多少能從時間最近的總統選舉看出來（加權 R²，區間是整個縣市重抽）。

- 2021 年四案 98%、18 歲公民權 93%；2018 年同性婚姻與性平教育五案 10–19%，改用不分區政黨票是 9–46%。
- 2004、2008 年六案的同意率只有 0–33%，但投票率有 83–94%：差別在有沒有去領票。
- 23 案的主成分取兩個（占 74%）再轉軸：第一軸是藍綠（跟民進黨得票率相關 0.98），第二軸主要是同性婚姻與性平教育。只用 2018 年以後、或每個投票日一樣重，結果幾乎不變。
- 鄉鎮的關係，不能推到個人，也看不出誰影響誰；題目每次不同，投票率的差別不全是有沒有綁大選造成的。

## 導覽列

每頁右上角同一段 `<nav class="nav">`（分成地圖、地方、選制、議題與資料；1080px 以下收成「選單」）。加新頁時 12 頁都要改，`tests/test_nav.py` 會檢查是不是一樣、有沒有漏。

- 選好的縣市或鄉鎮會跟著連結走，只放在網址裡，不存在瀏覽器。頁面換地方時要呼叫 `PREF.at("縣市/鍵")`；`PREF.file()` 已經包含。
- 頁面自己挑的例子（例如雙胞胎的大安區）不算選過。席次、開放資料沒有地方可選，用 `#at=` 帶到下一頁；在那兩頁重新整理後就不記得了。

## 鄉鎮檔案與開放資料目錄

`src/build_profile.py` 把各頁算好的結果整理成一鄉鎮一份 → `site/profile.html#t=高雄市/鳳山`，可以印成 2 頁 A4，附 QR Code（在頁面裡產生，沒有用外部服務）。

- 沒有另外做研究；百分位、章魚哥名次、外縣市雙胞胎在這裡算，算法同原本那一頁。
- 縣市長、議員、區域立委：那個黨在當地沒有候選人時線會斷開，不是 0%。
- `site/catalog.html`、線上的 `data/catalog.json`：22 個 CSV 的年份、欄位、SHA-256 與引用格式。檔案在 `site/download/`、`site/history/`；`.gitattributes` 讓換行不被改掉，不然 SHA-256 會對不上。

## 存圖與下載資料

首頁、村里、雙胞胎的地圖下面可以存圖卡（2160px 寬的 PNG、SVG；村里地圖是畫布，只有 PNG）與下載目前畫面的表格（CSV、JSON）。程式在 `site/export.js`，按了才載入；內容由各頁的 `exportSpec()` 給。CSV 是 UTF-8 BOM、RFC 4180，文字開頭是 `=`、`+`、`-`、`@` 會加 `'`，避免試算表當成公式；欄位說明在 JSON 的 `fields`。

## 測試

```powershell
.venv\Scripts\pip install --require-hashes -r requirements-e2e.lock
.venv\Scripts\python -m pytest --ignore=tests/e2e   # 資料與發布檔
$env:E2E_CHANNEL="chrome"; .venv\Scripts\python -m pytest tests/e2e   # 十四個頁面在瀏覽器裡跑，用本機的 Chrome（約 3 分鐘）
```

推上 GitHub 時 CI 會自動跑這兩組。瀏覽器測試包含每個資料集 × 指標 × 地圖形式、每個縣市的村里地圖、亂寫的網址、320／375px 寬度與 WCAG 2.2 AA 掃描（axe-core）。

## 待辦

1. 寫第 1 篇文章（2022 版圖：怎麼抓資料、怎麼畫台灣地圖、離島小圖、顏色深淺代表領先幅度）
2. 第 2 篇：各縣市得票差、搖擺縣市（2022 vs 2026 得票率變化）
3. 地圖解析度：內政部界線檔解壓後約 18 MB，`geo.py` 簡化後才輸出

## 資料範圍（2026-11-29 評估，都做完了）

使用者要求「包含公投、議員、村里長、總統，並細到每個鄉鎮」。**已完成：縣市長、總統、立委、議員、村里長、公投（縣市＋鄉鎮）、投票率。**立委：`fetch_legislator.py`（路徑 `tickets|profiles/ELC/L0/<L1 區域｜L4 不分區政黨>/<theme>/<A|C|D>/…`；各屆縣市代碼不同〔1995–2001 是 01／02／03_xxx，2004 起 09／10／63／64〕，所以用該屆自己的 C 層級檔取得代碼與名稱）、`prepare_legislator.py`（驗證：2008 政黨票國民黨 51.23%、民進黨 36.91%，2024 民進黨 36.16%、國民黨 34.58%、民眾黨 22.07%，與官方一致；區域席次 1998／2001／2004 各 168、2008 起 73；2004 雲林縣、台東縣的 D 檔各漏一個鄉鎮〔台西鄉、台東市〕，從 A 檔還原，見 `src/cec_rows.py`；原住民立委不收）。村里長：`fetch_village.py`（歷屆 `tickets/ELC/V0/00/<theme>/L/<prv>_<city>_00_000_0000.json` 一個縣市一個檔含全部村里）、`prepare_village.py`；2010 縣市村長（6 月）tickets 沒有資料，只有五都里長；2026 有 9 個村里同票、官方檔沒有註記誰當選，另有 5 個村里官方檔沒有資料，都不計入；各鄉鎮的村里數 2014 年 7,848、2018 年 7,744、2022 年 7,740、2026 年 7,767（同票的不計入：2018 年 10 個、2022 年 8 個、2026 年 9 個，官方檔沒有註記抽籤結果）。議員：`fetch_council.py`（1998–2026，選舉資料庫 T1／T2）、`prepare_council.py`；鄉鎮得票只計區域議員（原住民議員另一張選票，只算席次）；2005 雲林、台東的 D 檔各漏一個鄉鎮，從 A 檔還原；議員有 9 處中選會的鄉鎮檔漏掉部分候選人（1997/98 桃園；2001/02 嘉義市；2005/06 桃園、宜蘭縣、新竹縣、新竹市、嘉義市、屏東縣、澎湖縣），只有縣市層級，用選區得票加總；註記 * 當選／! 婦女保障當選，2022 全國 910 席、2026 全國 919 席。公投：`fetch_ref.py`、`prepare_ref.py`（路徑 `/static/referendums/data/tickets|profiles/<case_type>/<theme_id>/<C|D>/<prv>_<city>_00_000_0000.json`；23 案、縣市加總與官方 C 層級完全一致）；地方性公投（`list/L.json`，目前只有 2021 新竹市 1 案）未收錄。 其餘還沒做，評估如下：
