"""情境沙盤（site/scenario.html）的資料與回測 → site/scenario-data.js。這不是預測，也不用任何民調。

問題：全國支持度變幾個百分點，113 席會怎麼分？「每個選區都變一樣多」太簡單，各選區會偏離全國多少，用過去量出來。
  選區兩邊的差距 = 上一屆的差距 + 全國變化 + 地區一起動的部分 + 候選人的部分
  地區一起動  8 次總統選舉（1996–2024）民進黨得票率的相鄰擺盪，換算到選區。只有 7 次擺盪，直接算共變異會很不準，所以往一個有結構的
              目標縮（Ledoit–Wolf）：目標＝a·鄰近（ICAR，同 bym2.py）+ b·人口組成 + c·各自獨立，a、b、c 用最大概似估
  候選人      立委選舉的擺盪扣掉地區一起動的部分。尾巴比常態厚，用自由度 4 的 t 分布，比例用中位數估（不被少數極端選區帶走）
兩邊＝國民黨與民進黨；某一黨沒有提名的選區，用另一方以外得票最高的人代表那一邊。
回測：2012、2016、2020、2024 每一屆，只用那一屆以前的資料，給定當年實際的全國變化，看席次與各選區落在 50%／90% 範圍裡的比例。
      規則在看到回測結果之前就定好，沒有照結果調整。2012 以前沒有單一選區的擺盪可用，候選人的部分改用 2008 立委跟總統的落差。

SCENARIO = {party:[[名稱, 簡稱, 顏色]], d:[[選區名, 縣市, 北部都會 0/1, 有效票, 青年, 高齡, [[黨, 得票率]…], [x, y, r]]], who:[[藍, 綠, 民眾黨候選人的序號，沒有是 -1]],
            B:[[K 個係數]], s:[獨立的標準差], c:候選人比例, pv, ab, list, ages:[青年, 高齡], info, back:[每屆回測], vb}
青年、高齡＝20–39 歲、65 歲以上的人口占 2024 投票數的比例（投票率多 1 點，票會多幾 %）。位置是等大圓的示意圖，同一個行政區分成幾區的只是排在附近。
用法：python src/build_scenario.py（要先有 fetch_legislator.py、prepare_town.py、prepare_demographics.py、build_seats.py 的檔案）；約 20 秒，用 CPU
"""
import json
from collections import Counter

import numpy as np
import pandas as pd

import bym2
import geo
import shp
from build_seats import OUT as SEATS
from cartogram import bounds, circles
from cec_rows import missing_town, rows_of
from datasets import DIST, PARTY_SHORT
from paths import PROCESSED, RAW, ROOT
from prepare_ref import to_current
from prepare_town import town_key
from spatial_econ import weights

OUT = ROOT / "site" / "scenario-data.js"
L = RAW / "legislator"
KMT, DPP, TPP = "中國國民黨", "民主進步黨", "台灣民眾黨"
DATES = ["2008-01-12", "2012-01-14", "2016-01-16", "2020-01-11", "2024-01-13"]
FACTORS = ["young", "age65", "college", "income_median"]
NORTH = {"台北市", "新北市", "基隆市", "桃園市", "新竹市", "新竹縣"}
DF, RANK, DRAWS = 4, 6, 40_000
T_MEDIAN = 0.7407  # 自由度 4 的 t 分布，絕對值的中位數


def results(date: str) -> pd.DataFrame:
    """區域立委每位候選人在每個選區 × 鄉鎮的得票。"""
    names = json.loads((L / "county_names.json").read_text(encoding="utf-8"))[f"L1_{date}"]
    out = []
    for f in sorted((L / f"L1_{date}").glob("tickets_D_*.json")):
        code = f.stem[len("tickets_D_"):]
        county = to_current(names[code])
        rd = rows_of(f)
        for r in rd + missing_town(rows_of(f.with_name(f"tickets_A_{code}.json")), rd):
            out.append((county, f"{code}_{r['area_code']}", int(r["area_code"]), f"{county}/{town_key(county, r['area_name'])}", r["cand_id"], r["party_name"], r["ticket_num"]))
    return pd.DataFrame(out, columns=["county", "d", "no", "town", "cand", "party", "v"])


def sides(df: pd.DataFrame) -> dict[str, tuple]:
    """選區 → (代表國民黨那邊的候選人, 代表民進黨那邊的候選人)。"""
    out = {}
    for d, g in df.groupby(["d", "cand", "party"], as_index=False).v.sum().sort_values("v", ascending=False).groupby("d"):
        k, p = g[g.party == KMT].head(1), g[g.party == DPP].head(1)
        if k.empty:
            k = g[g.party != DPP].head(1)
        if p.empty:
            p = g[(g.party != KMT) & ~g.cand.isin(k.cand)].head(1)
        out[d] = (k.cand.iloc[0], p.cand.iloc[0])
    return out


class Election:
    def __init__(self, date: str, at: dict[str, int]):
        self.date, self.df = date, results(date)
        two = sides(self.df)
        self.ds = sorted(two)
        side = np.array([1 if c == two[d][0] else 2 if c == two[d][1] else 0 for c, d in zip(self.df.cand, self.df.d)])
        self.votes = np.zeros((len(self.ds), len(at), 3))  # 選區 × 鄉鎮 × (其他, 藍, 綠)
        np.add.at(self.votes, (self.df.d.map({d: i for i, d in enumerate(self.ds)}), self.df.town.map(at), side), self.df.v)
        self.w = self.votes.sum(2)
        self.margin = margin(self.votes.sum(1))
        self.size = self.w.sum(1) / self.w.sum()

    def moved_to(self, new: "Election") -> np.ndarray:
        """這一屆的票放進另一屆的選區。一個鄉鎮分屬幾區的：區數一樣就照編號順序對，不一樣就照新選區的票數比例分。"""
        out = np.zeros((len(new.ds), 3))
        for t in range(self.w.shape[1]):
            a, b = np.flatnonzero(self.w[:, t]), np.flatnonzero(new.w[:, t])
            if len(a) == len(b):
                out[b] += self.votes[a, t]
            else:
                out[b] += np.outer(new.w[b, t] / new.w[b, t].sum(), self.votes[a, t].sum(0))
        return margin(out)


def margin(v: np.ndarray) -> np.ndarray:
    return (v[:, 2] - v[:, 1]) / v.sum(1) * 100


def center(x: np.ndarray, size: np.ndarray) -> np.ndarray:
    return x - (x @ size)[..., None]


def loglik(s: np.ndarray, cov: np.ndarray) -> float:
    c = np.linalg.cholesky(cov)
    z = np.linalg.solve(c, s.T)
    return float(-.5 * (z ** 2).sum() - len(s) * np.log(np.diag(c)).sum())


def structured(s: np.ndarray, near: np.ndarray, people: np.ndarray) -> tuple[np.ndarray, list[float]]:
    """a·鄰近 + b·人口組成 + c·獨立，逐步縮小範圍找最大概似。"""
    parts, scale = [near, people, np.eye(len(near))], (s ** 2).mean()
    best, step = np.log(np.full(3, scale / 3)), 1.6
    top = loglik(s, sum(np.exp(b) * p for b, p in zip(best, parts)))
    while step > .04:
        moved = False
        for i in range(3):
            for sign in (-1, 1):
                b = best.copy()
                b[i] = max(b[i] + sign * step, np.log(scale * 1e-3))
                if (v := loglik(s, sum(np.exp(x) * p for x, p in zip(b, parts)))) > top + 1e-9:
                    best, top, moved = b, v, True
        step *= 1 if moved else .5
    return sum(np.exp(b) * p for b, p in zip(best, parts)), np.exp(best).tolist()


def shrink(s: np.ndarray, target: np.ndarray) -> tuple[np.ndarray, float]:
    """Ledoit–Wolf：樣本共變異往 target 縮多少。s 每列是一次擺盪（平均視為 0）。"""
    n, sample = len(s), s.T @ s / len(s)
    noise = sum(((np.outer(x, x) - sample) ** 2).sum() for x in s) / n ** 2
    lam = min(1.0, float(noise / ((sample - target) ** 2).sum()))
    return lam * target + (1 - lam) * sample, lam


def factor(cov: np.ndarray, k: int = RANK) -> tuple[np.ndarray, np.ndarray]:
    """cov ≈ B Bᵀ + 對角。"""
    e, v = np.linalg.eigh(cov)
    b = v[:, -k:][:, ::-1] * np.sqrt(np.maximum(e[-k:][::-1], 0))
    return b, np.sqrt(np.maximum(np.diag(cov) - (b ** 2).sum(1), 0))


def towns() -> tuple[list[str], np.ndarray, np.ndarray, pd.DataFrame, list[str]]:
    """368 鄉鎮：總統選舉各黨得票率、鄰近共變異、人口組成。"""
    raw = {f"{c}/{town_key(c, n)}": r for c, n, r in geo.features()}
    keys = sorted(raw)
    demo = pd.read_csv(PROCESSED / "demographics.csv")
    demo.index = demo.county + "/" + demo.tkey
    centers = np.array([shp.centroid(raw[k]) for k in keys]) * [geo.COS, 1]
    r, v = bym2.basis(bym2.graph(weights([raw[k] for k in keys], centers), centers))
    p = pd.read_csv(PROCESSED / "town_votes.csv").query("dataset == 'P'")
    p = p.assign(k=p.county + "/" + p.tkey)
    votes = p.pivot_table(index="k", columns=["date", "party"], values="votes", aggfunc="sum").reindex(keys).fillna(0)
    dates = sorted(p.date.unique())
    green = np.array([votes[d][DPP] / votes[d].sum(axis=1) * 100 for d in dates])
    return keys, green, (v * r) @ v.T, demo.loc[keys], dates


def region(e: Election, green: np.ndarray, near: np.ndarray, demo: pd.DataFrame) -> tuple[np.ndarray, dict]:
    """地區一起動的共變異（兩邊差距，百分點²）。green：用得到的幾次總統選舉。"""
    w = e.w / e.w.sum(1, keepdims=True)
    swing = center(2 * np.diff(green, axis=0) @ w.T, e.size)
    x = w @ np.column_stack([np.log(demo[f]) if f == "income_median" else demo[f] for f in FACTORS])
    x = (x - e.size @ x) / x.std(0)
    keep = np.eye(len(w)) - np.outer(np.ones(len(w)), e.size)  # 全國平均另外給定，所以各部分都扣掉全國平均
    parts = []
    for c in (w @ near @ w.T, x @ x.T / x.shape[1]):
        c = keep @ c @ keep.T
        parts.append(c / np.diag(c).mean())
    target, abc = structured(swing, *parts)
    cov, lam = shrink(swing, target)
    return cov, {"swings": len(swing), "lambda": round(lam, 3), "parts": [round(a / sum(abc), 3) for a in abc], "sd": round(float(np.sqrt(np.diag(cov).mean())), 2)}


def t_scale(x: np.ndarray, cov: np.ndarray) -> float:
    """候選人部分的比例：殘差絕對值的中位數換算，再扣掉地區一起動的變異。"""
    whole = np.median(np.abs(x)) / T_MEDIAN
    var = whole ** 2 * DF / (DF - 2) - np.diag(cov).mean()
    return float(np.sqrt(max(var, (whole / 3) ** 2) * (DF - 2) / DF))


def draw(cov: np.ndarray, c: float, size: np.ndarray, rng: np.random.Generator, n: int = DRAWS) -> np.ndarray:
    b, d = factor(cov)
    k = len(size)
    x = rng.standard_normal((n, b.shape[1])) @ b.T + rng.standard_normal((n, k)) * d + rng.standard_t(DF, (n, k)) * c
    return center(x, size)


def backtest(es: list[Election], green, near, demo, dates) -> list[dict]:
    rng, out, past = np.random.default_rng(57), [], []
    for a, b in zip(es, es[1:]):
        cov, info = region(b, green[[i for i, d in enumerate(dates) if d < b.date]], near, demo)
        if past:
            c = t_scale(np.concatenate(past), cov)
        else:  # 第一屆：2008 立委跟 2008 總統的落差，兩屆各有一份，所以變異乘 2
            pres = 2 * (a.w / a.w.sum(1, keepdims=True)) @ green[dates.index("2008-03-22")] - 100
            c = t_scale(np.sqrt(2) * center(a.margin - pres, a.size), cov * 0)
        base = a.moved_to(b)
        nation = b.size @ (b.margin - base)
        flat = base + nation
        sim = flat + draw(cov, c, b.size, rng)
        seats, real = (sim > 0).sum(1), int((b.margin > 0).sum())
        lo, hi = np.percentile(sim, [[5, 25], [95, 75]], axis=0)
        low, high = np.percentile(seats, [5, 25]), np.percentile(seats, [95, 75])
        dev = center(b.margin - base, b.size)
        names, wrong = district_names(b), np.flatnonzero((flat > 0) != (b.margin > 0))
        out.append({"year": b.date[:4], "nation": round(float(nation), 1), "real": real, "flat": int((flat > 0).sum()), "mid": float(np.median(seats)),
                    "r90": [int(low[0]), int(high[0])], "r50": [int(low[1]), int(high[1])], "in90": round(float(((b.margin >= lo[0]) & (b.margin <= hi[0])).mean()), 3),
                    "in50": round(float(((b.margin >= lo[1]) & (b.margin <= hi[1])).mean()), 3), "brier": round(float((((sim > 0).mean(0) - (b.margin > 0)) ** 2).mean()), 3),
                    "called": int((((sim > 0).mean(0) > .5) == (b.margin > 0)).sum()), "n": len(b.ds), "scale": round(c, 2), "wrong": [[names[i], round(float(flat[i]), 1), round(float(b.margin[i]), 1)] for i in wrong], **info})
        past.append(dev)
    return out


def district_names(e: Election) -> list[str]:
    first = e.df.drop_duplicates("d").set_index("d")
    many = Counter(first.county)
    return [first.county[d] + (f"第 {first.no[d]} 選區" if many[first.county[d]] > 1 else "") for d in e.ds]


def main() -> None:
    keys, green, near, demo, dates = towns()
    at = {k: i for i, k in enumerate(keys)}
    es = [Election(d, at) for d in DATES]
    back = backtest(es, green, near, demo, dates)
    for b in back:
        print({k: b[k] for k in ("year", "nation", "real", "flat", "mid", "r50", "r90", "in50", "in90", "brier", "called", "scale", "lambda", "parts", "sd")})
    e = es[-1]
    cov, info = region(e, green, near, demo)
    devs = np.concatenate([center(b.margin - a.moved_to(b), b.size) for a, b in zip(es, es[1:])])
    c = t_scale(devs, cov)
    b, s = factor(cov)
    seats = json.loads(SEATS.read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";"))
    y, party = seats["years"]["2024"], [p[0] for p in seats["party"]]
    turn = pd.read_csv(PROCESSED / "leg_turnout.csv").query("date == @e.date")
    ballots = turn.set_index(turn.county + "/" + turn.tkey).ballots.loc[keys].to_numpy()
    heads = demo[["young", "age65"]].to_numpy() / 100 * demo[["pop"]].to_numpy()
    split = e.w / e.w.sum(0)
    people = (split @ heads) / (split @ ballots)[:, None]
    nation = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))["nation"]
    turnaround = np.array([int(k.rsplit("_", 1)[1]) for k in e.ds]) * 2.4  # 同一個行政區分成幾區的，先各往不同方向挪一點再推開
    place = (e.w / e.w.sum(1, keepdims=True)) @ np.array([nation[k]["a"] for k in keys]) + .01 * np.column_stack([np.cos(turnaround), np.sin(turnaround)])
    spots = circles(dict(enumerate(place.tolist())), dict.fromkeys(range(len(place)), 1), 1.55, .012)
    county = e.df.drop_duplicates("d").set_index("d").county
    names, d, who = district_names(e), [], []
    for i, k in enumerate(e.ds):
        g = e.df[e.df.d == k].groupby(["cand", "party"], as_index=False).v.sum().sort_values("v", ascending=False).reset_index(drop=True)
        two = sides(e.df[e.df.d == k])[k]
        ps = g.party.tolist()
        who.append([int(g.index[g.cand == two[0]][0]), int(g.index[g.cand == two[1]][0]), ps.index(TPP) if TPP in ps else -1])
        d.append([names[i], county[k], int(county[k] in NORTH), int(g.v.sum()), *np.round(people[i], 3).tolist(), [[party.index(p), round(v / g.v.sum() * 100, 2)] for p, v in zip(g.party, g.v)], spots[i]])
    data = {"party": [[n, PARTY_SHORT.get(n, n), p[2]] for n, p in zip(party, seats["party"])], "d": d, "who": who, "B": np.round(b, 2).tolist(), "s": np.round(s, 2).tolist(), "c": round(c, 2),
            "pv": y["pv"], "ab": y["ab"], "list": y["list"], "ages": np.round(heads.sum(0) / ballots.sum(), 3).tolist(), "vb": bounds(np.array(list(spots.values()))), "info": info, "back": back}
    OUT.write_text("window.SCENARIO=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8", newline="\n")
    print(OUT.name, OUT.stat().st_size // 1024, "KB", info, "候選人比例", round(c, 2))


if __name__ == "__main__":
    main()
