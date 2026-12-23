"""歷屆縣市長選舉數據分析：執政多久、多久換黨、得票差距。只做數據，不做政治評論。

輸出（data/processed/）：
  elections.csv        每位候選人一列（1994–2026）
  results.csv          每個縣市每屆一列：當選人、第二名、得票率差、得票數差
  tenure.csv           每個縣市一列：目前連續執政屆數／年數、換黨次數、平均幾屆換一次、近兩屆差距
  flips.csv            每次換黨一列
  streak_margin.csv    每個縣市每屆：當時該黨已連續當選幾屆 → 領先幅度
輸出（figures/）：tenure_timeline.png、tenure_years.png、margins.png、streak_vs_margin.png

口徑（寫文章時要照這個說）：
  * 「換黨」＝相鄰兩屆當選人登記的政黨欄不同；無黨籍視為同一類（兩位不同無黨籍人士相接不算換黨，另用「換人」欄看）
  * 邊界一致才相連：台中、台南、高雄 2010 年縣市合併後才起算；新北＝原台北縣、桃園＝原桃園縣（邊界相同，只改名）
  * 連續執政年數＝該段連續當選的第一次選舉日 → 2026-11-28（不含 2026 新任期）；屆數含 2026 這屆
"""
import json

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import charts
from datasets import FALLBACK_COLOR, PARTY_COLOR, PARTY_SHORT
from paths import FIGURES, PROCESSED, RAW
from registry import M_DATES, M_KEYS

charts.setup()

END = pd.Timestamp(M_DATES[M_KEYS[-1]])  # 最新一輪的投票日（registry.py）；連續執政年數算到這天
PREV, LAST = (int(k[:4]) for k in M_KEYS[-2:])  # 最近兩輪的年份
RENAME = {"台北縣": "新北市", "桃園縣": "桃園市"}  # 邊界相同，只是改名／改制
MERGED_FROM_2010 = {"台中市", "台南市", "高雄市"}  # 2010 縣市合併，邊界改變 → 2010 起算


def color(p: str) -> str:
    return PARTY_COLOR.get(p, FALLBACK_COLOR)


def short(p: str) -> str:
    return PARTY_SHORT.get(p, p)


def load_elections() -> pd.DataFrame:
    frames = []
    for f in sorted((RAW / "history").glob("C[12]_*.json")):
        rows = next(iter(json.loads(f.read_text(encoding="utf-8")).values()))
        df = pd.DataFrame(rows)
        df["date"] = pd.Timestamp(f.stem.split("_")[1])
        frames.append(df)
    redo = json.loads((RAW / "mayor_chiayi_redo_2022.json").read_text(encoding="utf-8"))  # 嘉義市 2022-12-18 重行選舉
    df = pd.DataFrame(next(iter(redo.values())))
    df["date"] = pd.Timestamp("2022-12-18")
    frames.append(df)
    old = pd.concat(frames).rename(columns={"ticket_num": "votes", "ticket_percent": "pct", "is_victor": "mark"})
    old["is_winner"] = old["mark"].str.strip() == "*"
    old["area"] = old["area_name"].str.replace("臺", "台")
    cols = ["date", "area", "cand_name", "party_name", "votes", "pct", "is_winner"]
    df = old[cols].copy()  # 2026 也在 history/ 裡（正式資料），不要再從 mayor_all.csv 併一次
    assert not df.duplicated(["date", "area", "cand_name"]).any(), "同一位候選人出現兩次：某一屆被重複讀進來"
    current = set(df[df.date == df.date.max()].area)
    df["area"] = df["area"].replace(RENAME)
    # 只留現行 22 縣市，且邊界一致的選舉
    df = df[df.area.isin(current)]
    df = df[~(df.area.isin(MERGED_FROM_2010) & (df.date < "2010-01-01"))]
    df["year"] = df.date.dt.year
    return df.sort_values(["area", "date", "votes"], ascending=[True, True, False]).reset_index(drop=True)


def build_results(el: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (area, d), g in el.groupby(["area", "date"]):
        g = g.sort_values("votes", ascending=False)
        top = g.iloc[0]
        sec = g.iloc[1] if len(g) > 1 else pd.Series({"cand_name": "", "party_name": "", "pct": 0.0, "votes": 0})  # 同額競選：沒有第二名
        assert g.is_winner.sum() == 1 and top.is_winner, f"{area} {d.date()} 當選標記與最高票不一致"
        rows.append({
            "area": area, "date": d, "year": d.year, "winner": top.cand_name, "party": top.party_name, "pct": top.pct,
            "votes": int(top.votes), "runner_up": sec.cand_name, "runner_party": sec.party_name,
            "margin_pct": round(top.pct - sec.pct, 2), "margin_votes": int(top.votes - sec.votes),
            "total_votes": int(g.votes.sum()), "n_cands": len(g),
        })
    return pd.DataFrame(rows).sort_values(["area", "date"]).reset_index(drop=True)


def runs(parties: list[str]) -> list[tuple[int, int]]:
    """連續相同政黨的區段 (起點索引, 長度)。"""
    out, start = [], 0
    for i in range(1, len(parties) + 1):
        if i == len(parties) or parties[i] != parties[start]:
            out.append((start, i - start))
            start = i
    return out


def run_table(res: pd.DataFrame) -> pd.DataFrame:
    """每段「同一政黨連續執政」一列。status：已結束（後來換黨）／進行中（還沒結束，年數只算到最新一屆投票日）／新當選（最新一屆才開始，年數是 0）。
    進行中與新當選的段不知道最後會多長，跟已結束的混著平均會低估。"""
    rows = []
    for area, g in res.groupby("area"):
        g = g.reset_index(drop=True)
        for s, n in runs(g.party.tolist()):
            done = s + n < len(g)
            end = g.date[s + n] if done else END
            rows.append({"area": area, "party": g.party[s], "since": g.date[s].date(), "terms": n, "years": round((end - g.date[s]).days / 365.25, 2),
                         "status": "已結束" if done else "進行中" if n > 1 else "新當選"})
    return pd.DataFrame(rows)


def party_pct(e: pd.DataFrame, year: int, party: str) -> float:
    s = e[(e.year == year) & (e.party_name == party)].pct
    return s.max() if len(s) else np.nan


def build_tenure(res: pd.DataFrame, el: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, flips = [], []
    for area, g in res.groupby("area"):
        g = g.reset_index(drop=True)
        rs = runs(g.party.tolist())
        s, n = rs[-1]
        for k in range(1, len(g)):
            if g.party[k] != g.party[k - 1]:
                flips.append({"area": area, "date": g.date[k], "from": g.party[k - 1], "to": g.party[k], "margin_pct": g.margin_pct[k]})
        ls, ln = max(rs, key=lambda r: r[1])
        l_end = g.date[ls + ln] if ls + ln < len(g) else END
        cur, prev = g.iloc[-1], g.iloc[-2]
        e = el[el.area == area]
        ps, pn = rs[-2] if len(rs) > 1 else (None, 0)
        rows.append({
            "area": area, "first_election": g.date[0].date(), "elections": len(g),
            "party_last": cur.party, "winner_last": cur.winner,
            "streak_terms": n, "streak_since": g.date[s].date(), "streak_years": round((END - g.date[s]).days / 365.25, 1),
            "prev_party": g.party[ps] if pn else "", "prev_run_terms": pn,
            "prev_run_years": round((g.date[s] - g.date[ps]).days / 365.25, 1) if pn else 0.0,
            "flips": len(rs) - 1, "avg_terms_per_party_run": round(len(g) / len(rs), 2),
            "longest_run_party": g.party[ls], "longest_run_terms": ln, "longest_run_years": round((l_end - g.date[ls]).days / 365.25, 1),
            "person_changes": int((g.winner != g.winner.shift()).sum() - 1),
            "margin_pct_last": cur.margin_pct, "margin_votes_last": cur.margin_votes,
            "margin_pct_prev": prev.margin_pct, "margin_votes_prev": prev.margin_votes,
            "margin_pct_mean": round(g.margin_pct.mean(), 1), "margin_pct_min": g.margin_pct.min(), "margin_pct_max": g.margin_pct.max(),
            "kmt_pct_prev": party_pct(e, PREV, "中國國民黨"), "kmt_pct_last": party_pct(e, LAST, "中國國民黨"),
            "dpp_pct_prev": party_pct(e, PREV, "民主進步黨"), "dpp_pct_last": party_pct(e, LAST, "民主進步黨"),
        })
    ten = pd.DataFrame(rows).sort_values(["streak_years", "area"], ascending=[False, True]).reset_index(drop=True)
    return ten, pd.DataFrame(flips)


# ---------- 圖 ----------
def style(ax, left=False) -> None:
    for s in ("top", "right") + (("left",) if left else ()):
        ax.spines[s].set_visible(False)


def fig_timeline(res: pd.DataFrame, ten: pd.DataFrame) -> None:
    order = list(ten.sort_values(["streak_years", "area"], ascending=[True, False]).area)
    fig, ax = plt.subplots(figsize=(11, 8.6), dpi=200)
    fig.patch.set_facecolor("#fafaf8")
    for yi, area in enumerate(order):
        g = res[res.area == area].reset_index(drop=True)
        for k, r in g.iterrows():
            pending = k + 1 == len(g)  # 最新一屆新當選、尚未就任：用四年後的就任日當示意終點
            end = END + pd.DateOffset(years=4, days=27) if pending else g.date[k + 1]
            ax.barh(yi, (end - r.date).days / 365.25, left=r.date.year + r.date.day_of_year / 365.25, height=0.72, color=color(r.party),
                    alpha=0.5 if pending else 1, edgecolor="#fafaf8", linewidth=1.2, hatch="////" if pending else None)
    ax.axvline(END.year + 0.9, color="#1a1a1a", lw=0.8, ls="--")
    ax.text(END.year + 0.9, len(order) - 0.3, f" {LAST} 選舉", fontsize=8, va="bottom")
    ax.set_yticks(range(len(order)), order, fontsize=9)
    ax.set_xlim(1994, END.year + 5)
    ax.set_ylim(-0.7, len(order) + 0.4)
    ax.grid(axis="x", color="#e2dfd9", lw=0.6)
    ax.set_axisbelow(True)
    style(ax, left=True)
    parties = list(res.party.value_counts().index)
    ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=color(p)) for p in parties], labels=[short(p) for p in parties],
              loc="upper left", bbox_to_anchor=(0, -0.04), frameon=False, fontsize=9, ncol=len(parties))
    ax.set_title(f"各縣市歷屆縣市長所屬政黨（每段＝一屆任期；斜線＝{LAST} 新當選、尚未就任）", fontsize=13, loc="left", pad=12)
    fig.text(0.01, -0.03, "台中、台南、高雄 2010 年縣市合併後起算；新北＝原台北縣" + "\n" + charts.SOURCE, va="top", fontsize=8, color="#6b6b6b")
    fig.savefig(FIGURES / "tenure_timeline.png", facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close(fig)


def fig_years(ten: pd.DataFrame) -> None:
    t = ten.sort_values(["streak_years", "prev_run_years"]).reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(8, 7.2), dpi=200)
    fig.patch.set_facecolor("#fafaf8")
    for i, r in enumerate(t.itertuples()):
        if r.streak_terms == 1:  # 最新一屆才換黨：本屆還沒有執政年數，用淺色斜線畫出前任政黨的連續執政年數當對照
            ax.barh(i, r.prev_run_years, color=color(r.prev_party), alpha=0.3, hatch="////", edgecolor="#fafaf8", height=0.7)
            ax.text(r.prev_run_years + 0.3, i, f"{short(r.party_last)} 新當選（{short(r.prev_party)} 前任連續 {r.prev_run_terms} 屆 · {r.prev_run_years:.0f} 年）", va="center", fontsize=8, color="#555555")
        else:
            ax.barh(i, r.streak_years, color=color(r.party_last), height=0.7)
            ax.text(r.streak_years + 0.3, i, f"{r.streak_terms} 屆 · {r.streak_years:.0f} 年", va="center", fontsize=8.5, color="#333333")
    ax.set_yticks(range(len(t)), t.area, fontsize=9)
    ax.set_xlim(0, 42)
    style(ax, left=True)
    ax.tick_params(axis="y", length=0)
    ax.set_title(f"目前這個政黨在該縣市連續執政多久（到 {END:%Y-%m-%d}）", fontsize=13, loc="left", pad=10)
    fig.text(0.01, 0.0, f"實心＝{LAST} 當選人所屬政黨的連續執政；斜線淺色＝{LAST} 換黨的縣市，改畫前任政黨的連續執政年數。屆數含 {LAST}，年數不含 {LAST} 新任期" + "\n" + charts.SOURCE, va="top", fontsize=7.5, color="#6b6b6b")
    fig.savefig(FIGURES / "tenure_years.png", facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close(fig)


def fig_margins(ten: pd.DataFrame) -> None:
    t = ten.sort_values("margin_pct_last")
    y = np.arange(len(t))
    fig, ax = plt.subplots(figsize=(8, 7.2), dpi=200)
    fig.patch.set_facecolor("#fafaf8")
    ax.barh(y + 0.19, t.margin_pct_last, height=0.36, color=[color(p) for p in t.party_last], label=f"{LAST}（顏色＝當選人政黨）")
    ax.barh(y - 0.19, t.margin_pct_prev, height=0.36, color="#c9c5bd", label=f"{PREV}")
    ax.set_yticks(y, t.area, fontsize=9)
    for i, r in enumerate(t.itertuples()):
        ax.text(max(r.margin_pct_last, r.margin_pct_prev) + 0.6, i, f"{r.margin_votes_last:,} 票", va="center", fontsize=7.5, color="#555555")
    style(ax, left=True)
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel("第一名領先第二名的得票率差（百分點）")
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=2)
    ax.set_title(f"各縣市當選人領先幅度：{LAST} vs {PREV}", fontsize=13, loc="left", pad=10)
    fig.text(0.01, 0.0, f"右側數字＝{LAST} 領先票數" + "\n" + charts.SOURCE, va="top", fontsize=8, color="#6b6b6b")
    fig.savefig(FIGURES / "margins.png", facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close(fig)


def streak_margin(res: pd.DataFrame) -> pd.DataFrame:
    """每一屆：當時該黨已連續當選幾屆（含這屆）→ 這屆領先幅度。"""
    rows = []
    for area, g in res.groupby("area"):
        g = g.reset_index(drop=True)
        run = 0
        for k in range(len(g)):
            run = run + 1 if k and g.party[k] == g.party[k - 1] else 1
            rows.append({"area": area, "date": g.date[k], "party": g.party[k], "terms_in_office": run, "margin_pct": g.margin_pct[k]})
    return pd.DataFrame(rows)


def fig_streak_margin(d: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 5), dpi=200)
    fig.patch.set_facecolor("#fafaf8")
    jitter = np.random.default_rng(0).uniform(-0.12, 0.12, len(d))
    ax.scatter(d.terms_in_office + jitter, d.margin_pct, c=[color(p) for p in d.party], s=26, alpha=0.75, edgecolors="none")
    means = d.groupby("terms_in_office").margin_pct.mean()
    ax.plot(means.index, means.values, color="#1a1a1a", lw=1.4, marker="o", ms=4)
    for k, m in means.items():
        ax.text(k, m + 2.5, f"{m:.0f}", ha="center", fontsize=8)
    style(ax)
    ax.set_xlabel("該黨在這個縣市已連續當選第幾屆（含這屆）")
    ax.set_ylabel("領先第二名的得票率差（百分點）")
    ax.set_xticks(range(1, int(d.terms_in_office.max()) + 1))
    ax.set_title("連續執政越久，領先幅度有變大嗎？", fontsize=13, loc="left", pad=10)
    fig.text(0.01, -0.01, "每點＝一個縣市的一屆選舉；黑線＝各屆數的平均值" + "\n" + charts.SOURCE, va="top", fontsize=8, color="#6b6b6b")
    fig.savefig(FIGURES / "streak_vs_margin.png", facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close(fig)


def transitions(res: pd.DataFrame) -> pd.DataFrame:
    """每個縣市每兩屆之間一列：前一屆該黨已連續執政幾屆、前一屆領先幅度 → 下一屆守住了嗎。"""
    rows = []
    for area, g in res.groupby("area"):
        g = g.reset_index(drop=True)
        run = 1
        for i in range(1, len(g)):
            kept = g.party[i] == g.party[i - 1]
            rows.append({"area": area, "date": g.date[i], "year": g.date[i].year, "prior_terms": run, "prior_margin_pct": g.margin_pct[i - 1], "kept": kept})
            run = run + 1 if kept else 1
    return pd.DataFrame(rows)


def retention_tables(tr: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    agg = lambda g: pd.Series({"n": len(g), "kept": int(g.kept.sum()), "flipped": int((~g.kept).sum()), "keep_rate": round(g.kept.mean() * 100, 1)})
    by_terms = tr.assign(terms=tr.prior_terms.clip(upper=4).map(lambda k: "4 屆以上" if k >= 4 else f"{k} 屆")).groupby("terms").apply(agg, include_groups=False).reset_index()
    bins = pd.cut(tr.prior_margin_pct, [-0.01, 5, 10, 20, 100], labels=["< 5", "5–10", "10–20", "> 20"])
    by_margin = tr.assign(margin=bins).groupby("margin", observed=True).apply(agg, include_groups=False).reset_index()
    by_year = tr.groupby("year").apply(agg, include_groups=False).reset_index()
    by_year["flip_rate"] = round(100 - by_year.keep_rate, 1)
    return by_terms, by_margin, by_year


def fig_retention(by_terms: pd.DataFrame, by_margin: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.4), dpi=200, sharey=True)
    fig.patch.set_facecolor("#fafaf8")
    for ax, d, key, title, xl in [
        (axes[0], by_terms, "terms", "已連續執政幾屆後，下一屆守住的比例", "前一屆結束時已連續執政"),
        (axes[1], by_margin, "margin", "前一屆領先越多，下一屆越守得住？", "前一屆領先第二名的得票率差（百分點）"),
    ]:
        ax.bar(d[key].astype(str), d.keep_rate, color="#2d5a8e", width=0.6)
        for i, r in enumerate(d.itertuples()):
            ax.text(i, r.keep_rate + 1.5, f"{r.keep_rate:.0f}%\n(n={int(r.n)})", ha="center", fontsize=8.5)
        ax.set_ylim(0, 100)
        ax.set_xlabel(xl)
        ax.set_title(title, fontsize=11.5, loc="left")
        style(ax)
    axes[0].set_ylabel("下一屆同一政黨續任的比例（%）")
    fig.text(0.01, -0.02, f"每個樣本＝一個縣市的一次「前一屆→下一屆」；1997–{LAST}，現行 22 縣市，邊界一致才相連" + "\n" + charts.SOURCE, va="top", fontsize=8, color="#6b6b6b")
    fig.tight_layout()
    fig.savefig(FIGURES / "retention.png", facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    FIGURES.mkdir(exist_ok=True)
    el = load_elections()
    res = build_results(el)
    ten, flips = build_tenure(res, el)
    sm = streak_margin(res)
    for name, df in [("elections", el), ("results", res), ("tenure", ten), ("flips", flips), ("streak_margin", sm), ("runs", run_table(res))]:
        df.to_csv(PROCESSED / f"{name}.csv", index=False, encoding="utf-8-sig")
    fig_timeline(res, ten)
    fig_years(ten)
    fig_margins(ten)
    fig_streak_margin(sm)
    tr = transitions(res)
    by_terms, by_margin, by_year = retention_tables(tr)
    for name, df in [("transitions", tr), ("retention_by_terms", by_terms), ("retention_by_margin", by_margin), ("flip_rate_by_year", by_year)]:
        df.to_csv(PROCESSED / f"{name}.csv", index=False, encoding="utf-8-sig")
    fig_retention(by_terms, by_margin)
    print(by_terms.to_string(), by_margin.to_string(), by_year.to_string(), sep="\n")
    print(f"{len(el)} 位候選人、{len(res)} 場（縣市×屆）、{len(flips)} 次換黨")


if __name__ == "__main__":
    main()
