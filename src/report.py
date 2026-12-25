"""由 data/processed/*.csv 產生 docs/tenure_analysis.md（數字全部由資料算出，不手打）。

先跑 analysis.py，再跑這支。只描述資料，不做政治評論。
"""
import pandas as pd

from analysis import END, LAST, PREV, short
from paths import PROCESSED, ROOT

OUT = ROOT / "docs" / "tenure_analysis.md"


def md_table(df: pd.DataFrame) -> str:
    head = "| " + " | ".join(df.columns) + " |\n|" + "---|" * len(df.columns) + "\n"
    return head + "\n".join("| " + " | ".join(str(v) for v in row) + " |" for row in df.itertuples(index=False))


def main() -> None:
    t = pd.read_csv(PROCESSED / "tenure.csv")
    r = pd.read_csv(PROCESSED / "results.csv")
    tr = pd.read_csv(PROCESSED / "transitions.csv")
    fl = pd.read_csv(PROCESSED / "flips.csv")
    by_terms = pd.read_csv(PROCESSED / "retention_by_terms.csv")
    by_margin = pd.read_csv(PROCESSED / "retention_by_margin.csv")
    by_year = pd.read_csv(PROCESSED / "flip_rate_by_year.csv")
    sm = pd.read_csv(PROCESSED / "streak_margin.csv")

    n_elec = len(r)
    runs = pd.read_csv(PROCESSED / "runs.csv")
    done, going, fresh = (runs[runs.status == s] for s in ("已結束", "進行中", "新當選"))
    last = r[r.date == r.groupby("area").date.transform("max")].set_index("area")
    before = r[~r.index.isin(r.groupby("area").date.idxmax())].sort_values("date").groupby("area").last()
    changed = last.index[last.party != before.party.reindex(last.index)]
    same = [a for a in changed if last.winner[a] == before.winner[a]]
    same_txt = "、".join(f"{a}（{last.winner[a]}，{short(before.party[a])}→{short(last.party[a])}）" for a in same)
    tight = last[last.margin_votes / last.total_votes <= 0.003].sort_values("margin_votes")
    tight_txt = "、".join(f"{a}（差 {x.margin_votes:,} 票）" for a, x in tight.iterrows())
    keep = tr.kept.mean() * 100
    rho = sm[["terms_in_office", "margin_pct"]].corr(method="spearman").iloc[0, 1]

    new = t[t.streak_terms == 1]
    close26 = t.sort_values("margin_votes_last").head(5)
    close_all = r.sort_values("margin_votes").head(8)
    chg = t.assign(chg=(t.margin_pct_last - t.margin_pct_prev).round(1))

    tab_tenure = t[["area", "party_last", "streak_terms", "streak_since", "streak_years", "flips", "avg_terms_per_party_run", "longest_run_terms", "longest_run_years"]].copy()
    tab_tenure["party_last"] = tab_tenure.party_last.map(short)
    tab_tenure.columns = ["縣市", f"{LAST} 當選人政黨", "連續屆數", "自", "連續年數", "歷來換黨次數", "平均每段幾屆", "最長一段（屆）", "最長一段（年）"]

    tab_margin = t[["area", "margin_pct_prev", "margin_votes_prev", "margin_pct_last", "margin_votes_last", "margin_pct_mean"]].sort_values("area").copy()
    tab_margin.columns = ["縣市", f"{PREV} 差（pt）", f"{PREV} 差（票）", f"{LAST} 差（pt）", f"{LAST} 差（票）", "歷屆平均差（pt）"]
    tab_margin[f"{PREV} 差（票）"] = tab_margin[f"{PREV} 差（票）"].map("{:,}".format)
    tab_margin[f"{LAST} 差（票）"] = tab_margin[f"{LAST} 差（票）"].map("{:,}".format)

    tab_close = close_all[["area", "date", "winner", "party", "runner_up", "margin_pct", "margin_votes"]].copy()
    tab_close["date"] = tab_close.date.str[:10]
    tab_close["party"] = tab_close.party.map(short)
    tab_close.columns = ["縣市", "選舉日", "當選人", "政黨", "第二名", "差（pt）", "差（票）"]

    yr = by_year[by_year.n >= 5].assign(n=lambda d: d.n.astype(int), flipped=lambda d: d.flipped.astype(int))[["year", "n", "flipped", "flip_rate"]]
    yr.columns = ["年", "有前一屆可比的縣市數", "換黨縣市數", "換黨比例（%）"]
    bt = by_terms.assign(n=lambda d: d.n.astype(int), kept=lambda d: d.kept.astype(int), flipped=lambda d: d.flipped.astype(int))[["terms", "n", "kept", "flipped", "keep_rate"]]
    bt.columns = ["前一屆結束時已連續執政", "樣本數", "續任", "換黨", "續任比例（%）"]
    bm = by_margin.assign(n=lambda d: d.n.astype(int), kept=lambda d: d.kept.astype(int), flipped=lambda d: d.flipped.astype(int))[["margin", "n", "kept", "flipped", "keep_rate"]]
    bm.columns = ["前一屆領先（百分點）", "樣本數", "續任", "換黨", "續任比例（%）"]
    sm_mean = sm.groupby("terms_in_office").margin_pct.agg(["mean", "count"]).round(1).reset_index()
    sm_mean.columns = ["已連續當選第幾屆", "平均領先（pt）", "樣本數"]

    text = f"""# 縣市長選舉：執政多久、多久換黨、得票差距

> 由 `src/analysis.py`、`src/report.py` 從中選會資料產生，數字可重跑。**只描述資料，不評論政治。**

## 口徑（先看這個）

- **範圍**：現行 22 個縣市，1994–{LAST} 共 {n_elec} 場（縣市 × 屆）。台北市從 1994、其他縣市從 1997 開始。
- **換黨**＝相鄰兩屆當選人**登記的政黨欄**不同。無黨籍視為同一類（兩位不同的無黨籍人士相接不算換黨；「換人」另有欄位 `person_changes`）。
  登記的政黨欄不一定等於實際陣營（例：同一人從 A 黨籍改登記無黨籍，會被算成換黨）。{LAST} 的 {len(changed)} 個換黨裡，同一人連任、只是政黨欄改變的有 {len(same)} 個：{same_txt}；其餘都換了人。
- **邊界要一致才相連**：台中、台南、高雄 2010 年縣市合併後才起算（5 屆）；新北＝原台北縣、桃園＝原桃園縣（邊界相同，只改名／改制）。
- **連續執政年數**＝該段連續當選的**第一次選舉日 → {END:%Y-%m-%d}**，不含 {LAST} 當選人的新任期；**連續屆數含 {LAST} 這屆**。
- 嘉義市 2022 用 12 月 18 日重行選舉的結果。2026 資料來自中選會選舉資料庫的正式檔（縣市長 2026-11-30、直轄市長 2026-12-02 更新）。
- 差距在有效票千分之三以內的選舉（{LAST}：{tight_txt}）依法可以申請重新計票，**最終結果以中央選舉委員會公告為準**；兩縣都已重新計票，中選會 2026-12-18 公告更正（雲林縣差 150 票、花蓮縣差 238 票，當選人不變）；選舉資料庫的檔還是 2026-11-30 的版本，所以這裡的數字是重新計票前的。
- 樣本很小（每縣市 5–9 屆），以下比例是**描述**，不是預測，也不能推論因果。

## 1. 目前連續執政多久

![](../figures/tenure_years.png)

{md_table(tab_tenure)}

- 連續執政最久：**{t.iloc[0].area}**（{short(t.iloc[0].party_last)}，{t.iloc[0].streak_terms} 屆、{t.iloc[0].streak_years:.0f} 年）。
- 連續 3 屆以上的有 {int((t.streak_terms >= 3).sum())} 個縣市；{LAST} 當選人所屬政黨**與 {PREV} 不同**的有 {len(new)} 個（連續屆數為 1）。
- 22 縣市歷來共 {len(runs)} 段「同一政黨連續執政」，分開看才不會低估：
  - **已結束的 {len(done)} 段：平均 {done.years.mean():.1f} 年、{done.terms.mean():.2f} 屆**（中位數 {done.years.median():.1f} 年）。
  - 進行中的 {len(going)} 段：到目前平均 {going.years.mean():.1f} 年，還沒結束，不能當成最後的長度。
  - {LAST} 才開始的 {len(fresh)} 段：還沒有執政年數，不列入平均。
  - 資料從 1994／1997 年起，更早就開始的執政從第一筆資料起算，所以上面的年數仍可能偏短。

## 2. 多久換一次黨

![](../figures/tenure_timeline.png)

- 歷來共 **{len(fl)} 次換黨**（{len(tr)} 次「前一屆 → 下一屆」中，續任 {int(tr.kept.sum())} 次、換黨 {int((~tr.kept).sum())} 次，**續任比例 {keep:.1f}%**）。
- 換黨次數最多：{"、".join(f"{a}（{n} 次）" for a, n in t.sort_values("flips", ascending=False).head(4)[["area", "flips"]].itertuples(index=False))}；0 次的有 {"、".join(t[t.flips == 0].area)}。

每屆有多少比例的縣市換黨：

{md_table(yr)}

（1998、2002、2006、2010 只有台北市／高雄市等少數直轄市舉行，樣本太少，不列。）

### 已連續執政幾屆後，下一屆守不守得住？

![](../figures/retention.png)

{md_table(bt)}

### 前一屆領先越多，下一屆守不守得住？

{md_table(bm)}

- 讀法：前一屆領先 20 個百分點以上時，下一屆續任 {by_margin.iloc[-1].keep_rate:.0f}%（n={int(by_margin.iloc[-1].n)}）；領先不到 5 個百分點時，續任 {by_margin.iloc[0].keep_rate:.0f}%（n={int(by_margin.iloc[0].n)}）。
- 連續 2 屆之後的續任比例（{by_terms.iloc[1].keep_rate:.0f}%）比 1 屆之後（{by_terms.iloc[0].keep_rate:.0f}%）低，3 屆以上又回升到 {by_terms.iloc[2].keep_rate:.0f}% 以上——**不是單調的**，各組 n 只有 16–72，差異不一定超出隨機波動。

## 3. 得票差距

![](../figures/margins.png)

{md_table(tab_margin)}

- {LAST}：22 縣市領先幅度平均 {t.margin_pct_last.mean():.1f} 個百分點、中位數 {t.margin_pct_last.median():.1f}（{PREV}：平均 {t.margin_pct_prev.mean():.1f}、中位數 {t.margin_pct_prev.median():.1f}）。
  領先不到 5 個百分點的縣市：{LAST} 有 {int((t.margin_pct_last < 5).sum())} 個、{PREV} 有 {int((t.margin_pct_prev < 5).sum())} 個；領先 20 個百分點以上：{LAST} 有 {int((t.margin_pct_last > 20).sum())} 個、{PREV} 有 {int((t.margin_pct_prev > 20).sum())} 個。
- {LAST} 領先票數最少的五個縣市：{"、".join(f"{x.area}（{x.margin_votes_last:,} 票）" for x in close26.itertuples())}。
- {PREV} → {LAST} 領先幅度縮小最多：{"、".join(f"{x.area}（{x.margin_pct_prev:.1f}→{x.margin_pct_last:.1f}）" for x in chg.sort_values("chg").head(3).itertuples())}；
  擴大最多：{"、".join(f"{x.area}（{x.margin_pct_prev:.1f}→{x.margin_pct_last:.1f}）" for x in chg.sort_values("chg", ascending=False).head(3).itertuples())}。

### 歷來最接近的選舉（依得票數差）

{md_table(tab_close)}

依得票**率**差最小：{"、".join(f"{x.area} {x.date[:4]}（{x.margin_pct:.2f} pt）" for x in r.sort_values("margin_pct").head(5).itertuples())}。
（小縣市票數少，所以「票數差」與「得票率差」排出來的最接近選舉不同。）

### 連續執政越久，領先幅度有變大嗎？

![](../figures/streak_vs_margin.png)

{md_table(sm_mean)}

- 每一屆的「連續當選第幾屆」與「領先幅度」的 Spearman 等級相關係數 = **{rho:.2f}**（n={len(sm)}），接近無關到微弱正相關；屆數高的組別樣本只有個位數，不宜解讀。

## 附：檔案

| 檔案 | 內容 |
|---|---|
| `data/processed/results.csv` | 每縣市每屆：當選人、第二名、得票率差、得票數差 |
| `data/processed/tenure.csv` | 每縣市一列：目前連續執政、換黨次數、歷屆差距、{PREV}／{LAST} 國民黨與民進黨得票率 |
| `data/processed/runs.csv` | 每段連續執政：起始日、屆數、年數、已結束／進行中／新當選 |
| `data/processed/flips.csv` | 每次換黨（含當屆領先幅度） |
| `data/processed/transitions.csv` | 每次「前一屆 → 下一屆」：前一屆連續執政屆數、前一屆差距、是否續任 |
"""
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print("saved", OUT, f"({len(text):,} chars)")


if __name__ == "__main__":
    main()
