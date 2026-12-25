# English edition: glossary and rules

Readers: political scientists, journalists, students abroad. Plain, short, neutral English. No hype, no predictions, no causal claims the Chinese does not make.

| 中文 | English |
|--|--|
| 民進黨／民主進步黨 | DPP |
| 國民黨／中國國民黨 | KMT |
| 民眾黨／台灣民眾黨 | TPP |
| 無黨籍 | Independent(s) |
| 藍／綠／白 | KMT side / DPP side / TPP (first use: "Pan-Blue (KMT side)", "Pan-Green (DPP side)") |
| 縣市 | county/city (plural: counties and cities; short label: County) |
| 六都 | the six special municipalities |
| 鄉鎮市區、鄉鎮 | township or district; short: township (plural townships). Always note once per page if space allows that this includes districts |
| 村里、里、村 | village (always "village", never "borough") |
| 投開票所、投票所 | polling station |
| 縣市長 | mayor/magistrate; short label: Mayor |
| 立委、立法委員 | legislator; the elections: Legislative Yuan / legislative election |
| 區域立委 | district legislators; 區域 (選票) district vote |
| 不分區立委、政黨票 | party-list; party-list vote |
| 議員 | councillor; 縣市議會 council |
| 村里長、里長 | village chief |
| 總統 | president / presidential |
| 公投 | referendum; 第 N 案 No. N; 主文 question; 同意／不同意 Yes / No; 通過／不通過 passed / not passed |
| 得票率 | vote share; 得票、票數 votes; 投票率 turnout; 投票數、投票人數 ballots cast; 選舉人(數) eligible voters; 有效票 valid votes; 無效票 invalid ballots |
| 百分點、點、pt | percentage point(s), points, pt |
| 領先差距 | margin; 消長 swing; 分裂投票 split-ticket voting; 換黨 party change |
| 屆、輪次 | election (never "session") |
| 選區 | constituency for legislators; "council district" for councillors; 應選 seats |
| 席次 | seats; 過半 majority |
| 現行並立制 | current parallel system (MMM); 聯立制 mixed-member proportional (MMP); 純比例 pure PR |
| 婦女保障名額 | reserved seats for women |
| 配票 | vote allocation (under SNTV) |
| 無競爭、同額、一人參選 | uncontested |
| 群聚 | spatial clustering (Moran's I, LISA) |
| 章魚哥 | bellwether |
| 投票雙胞胎 | voting twins |
| 選民流向 | voter flows; 沒投 did not vote |
| 走勢、軌跡 | trend; 轉向 turning point |
| 社經模型 | socio-economic model; 鄰近效應 spatial (neighbour) effect |
| 席次模擬 | seat simulator; 六都重畫 redistricting the six cities; 地方政治 local politics; 鄉鎮檔案 township profile; 開放資料 open data; 村里地圖 village map; 全台地圖/選舉地圖 election map |
| 中選會／中央選舉委員會 | Central Election Commission (CEC) |
| 內政部／戶政司／國土測繪中心 | Ministry of the Interior / Dept. of Household Registration / National Land Surveying and Mapping Center |
| 財政部財政資訊中心 | Fiscal Information Agency, Ministry of Finance |
| 政府資料開放授權條款第 1 版 | Open Government Data License, Version 1.0 |
| 民國 112 年 | 2023 (always convert ROC years) |
| 大專以上占比 | share with college education |
| 所得中位數 | median income |
| 深色模式／色盲友善 | Dark mode / Colour-blind friendly |
| 個人興趣專案 | personal hobby project |
| 萬、億 | convert the wording so the number stays right; if the number is in a placeholder and the unit is outside, tell the lead |

Rules
- British spelling is fine but be consistent: "neighbour", "colour", "councillor".
- Placeholders `{0}`, `{1}` … stand for values. Keep every one exactly once per occurrence in the Chinese (order may change). A place name put in a placeholder is already English at display time ("Zuoying District, Kaohsiung City"), so write sentences that work with that ("In {0}, …").
- Numbers may be singular or plural: prefer wording like "Villages: {0}" for short labels; for sentences the plural is fine.
- Keep HTML tags, attributes, class names, entities, `\n`, `\"` and other backslash escapes exactly as they are. Translate only human text, including text inside aria-label / title. Never add a straight double quote `"` inside an attribute; use ’ “ ” for apostrophes and quotes in text.
- Chinese punctuation （）、，。：；「」｜＝ becomes English punctuation with normal spacing. No Han characters or full-width punctuation may be left.
- Keep leading/trailing spaces when they separate a number from a word. Chinese has no spaces between words: if a fragment is glued to other text at run time (e.g. `" 個里"`, `"的"`, `"跟"`), check the page source and add the spaces English needs.
- Keep labels short: buttons, table headers and legends have to fit a 320px phone. Aim for no more than about 2.2 Latin letters per Chinese character in labels.
- `pages` lists the pages that use the key. If one key needs different English on different pages, add an extra entry `"village.html|<key>"`.
- If a string is compared with data, used as an object key, a regular expression or a file name (not shown to people), do not translate it: put it in the `code` list instead.
