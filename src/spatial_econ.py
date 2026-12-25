"""空間分析（368 個鄉鎮市區）→ dist/election/spatial.json

  moran  歷屆總統選舉得票率的 Global Moran's I 與 999 次置換檢定的雙尾 p 值
  lisa   Local Moran 群聚類型：HH／LL／HL／LH；沒列出來的是不明顯（NS）。條件式置換 999 次、單尾 p ≤ 0.025，沒有做多重比較校正
  model  2024 得票率對年齡中位數、大專以上占比、所得中位數（取對數）的迴歸；自變數都標準化，係數＝多 1 個標準差時差幾個百分點
         ols／wls（用有效票數加權）× 有沒有縣市固定效果；標準誤用 HC1
  resid  實際得票率 − 模型預測（百分點），wls＋縣市固定效果
鄰接：共用界線頂點就算相鄰（Queen）；沒有陸地鄰居的離島取最近 3 個鄉鎮。

這是鄉鎮的平均關係，不能推論到個人怎麼投票（生態謬誤）。用法：python src/spatial_econ.py
"""
from collections import defaultdict

import numpy as np
import pandas as pd

import geo
import shp
from paths import PROCESSED
from prepare_town import town_key
from publish import publish

PARTIES = ["民主進步黨", "中國國民黨"]
PERMS = 999
ALPHA = 0.025
COVARIATES = {"age_median": "年齡中位數", "college": "大專以上占比", "income_median": "所得中位數（對數）"}
DEMO_DATE = "2024-01-13"
TRIO = [*PARTIES, "台灣民眾黨"]  # 順序：民進黨、國民黨、民眾黨


def weights(rings: list[list[np.ndarray]], centers: np.ndarray, k: int = 3) -> list[np.ndarray]:
    """每個單位的鄰居索引。"""
    at = defaultdict(set)
    for i, rs in enumerate(rings):
        for r in rs:
            for p in map(tuple, np.asarray(r).tolist()):
                at[p].add(i)
    near: list[set] = [set() for _ in rings]
    for s in at.values():
        for i in s:
            near[i] |= s - {i}
    for i, s in enumerate(near):
        if not s:
            near[i] = set(np.argsort(np.hypot(*(centers - centers[i]).T))[1:k + 1].tolist())
    return [np.array(sorted(s)) for s in near]


def matrix(near: list[np.ndarray]) -> np.ndarray:
    w = np.zeros((len(near), len(near)))
    for i, n in enumerate(near):
        w[i, n] = 1 / len(n)
    return w


def moran(x: np.ndarray, w: np.ndarray, rng: np.random.Generator, perms: int = PERMS) -> tuple[float, float]:
    z = x - x.mean()
    i = float(z @ w @ z / (z @ z))
    sims = np.array([rng.permutation(z) for _ in range(perms)])
    sim = np.einsum("ij,ij->i", sims @ w.T, sims) / (z @ z)
    tail = min(int((sim >= i).sum()), int((sim <= i).sum()))
    return i, min(1.0, 2 * (1 + tail) / (perms + 1))  # 雙尾：群聚（正）與相間（負）都算得出顯著


def draws(near: list[np.ndarray], rng: np.random.Generator, perms: int = PERMS) -> list[np.ndarray]:
    """條件式置換：每個單位抽 perms 組「不含自己」的假鄰居；所有年份與政黨共用，不必重抽。"""
    n, out = len(near), []
    for i, nb in enumerate(near):
        pick = np.argpartition(rng.random((perms, n - 1), dtype=np.float32), len(nb) - 1, axis=1)[:, :len(nb)]
        out.append(pick + (pick >= i))
    return out


def lisa(x: np.ndarray, near: list[np.ndarray], drawn: list[np.ndarray]) -> list[str]:
    z, out = (x - x.mean()) / x.std(), []
    for i, nb in enumerate(near):
        lag, sim = z[nb].mean(), z[drawn[i]].mean(axis=1)
        p = (1 + min((sim >= lag).sum(), (sim <= lag).sum())) / (len(sim) + 1)
        out.append("NS" if p > ALPHA else ("H" if z[i] > 0 else "L") + ("H" if lag > 0 else "L"))
    return out


def regress(y: np.ndarray, x: np.ndarray, w: np.ndarray, groups: np.ndarray | None) -> dict:
    """加權最小平方；groups 給了就加固定效果。回傳前幾個自變數的係數、HC1 標準誤、R²、殘差。"""
    cols = [x, np.ones((len(y), 1))]
    if groups is not None:
        cols.append(np.column_stack([groups == g for g in sorted(set(groups))[1:]]).astype(float))
    a = np.column_stack(cols)
    s = np.sqrt(w / w.mean())
    q, b = a * s[:, None], y * s
    inv = np.linalg.pinv(q.T @ q)
    beta = inv @ q.T @ b
    e = b - q @ beta
    n, k = len(y), np.linalg.matrix_rank(q)
    cov = inv @ (q.T * e**2) @ q @ inv * n / (n - k)
    mean = np.average(y, weights=w)
    return {"beta": beta[:x.shape[1]], "se": np.sqrt(np.diag(cov))[:x.shape[1]], "r2": 1 - (e**2).sum() / (s**2 * (y - mean) ** 2).sum(), "resid": y - a @ beta}


def triples(votes: pd.DataFrame) -> tuple[dict, list]:
    """三黨得票率（占有效票 %）：{縣市或「縣市/鄉鎮」: [民進黨, 國民黨, 民眾黨]} 與全國。"""
    def pct(g: pd.DataFrame) -> list:
        return [round(float(g.votes[g.party == p].sum() / g.votes.sum() * 100), 2) for p in TRIO]
    return {**{c: pct(g) for c, g in votes.groupby("county")}, **{f"{c}/{t}": pct(g) for (c, t), g in votes.groupby(["county", "tkey"])}}, pct(votes)


def thirds(x: pd.Series) -> list:
    """分成三等份的兩個切點。"""
    return [round(float(q), 1) for q in x.dropna().quantile([1 / 3, 2 / 3])]


def for_maps(president: pd.DataFrame) -> dict:
    """三元色圖與雙變量地圖要的數字。切點分兩組：c＝22 縣市、u＝368 鄉鎮，看單一縣市時也用全台鄉鎮的切點，顏色才能跨縣市比。"""
    pv = pd.read_csv(PROCESSED / "leg_pv.csv")
    tri, nat = {}, {}
    for date in sorted(pv.date[pv.party == TRIO[2]].unique()):
        tri[date[:4]], nat["L" + date[:4]] = triples(pv[pv.date == date])
    nat["P" + DEMO_DATE[:4]] = triples(president[president.date == DEMO_DATE])[1]
    town, county = pd.read_csv(PROCESSED / "demographics.csv"), pd.read_csv(PROCESSED / "demographics_county.csv")
    t = pd.read_csv(PROCESSED / "town_turnout.csv")
    t = t[t.dataset == "P"]
    s = t.groupby(["date", "county"])[["ballots", "electors"]].sum()
    whole = (s.ballots / s.electors * 100).round(2)
    cut = {"t": {d[:4]: {"c": thirds(whole[d]), "u": thirds(g.turnout)} for d, g in t.groupby("date") if g.turnout.notna().any()}, "i": {"u": thirds(town.income_median)}}
    for k, col in (("c", "college"), ("a", "age65")):
        cut[k] = {"c": thirds(county[col]), "u": thirds(town[col])}
    return {"tri": tri, "triNat": nat, "cut": cut, "demoCounty": {r.county: [int(r.pop), r.college, r.age65] for r in county.rename(columns={"pop": "people"}).assign(pop=county["pop"]).itertuples()}}


def main() -> None:
    raw = {(c, town_key(c, n)): r for c, n, r in geo.features()}
    keys = sorted(raw)
    names = [f"{c}/{t}" for c, t in keys]
    centers = np.array([shp.centroid(raw[k]) for k in keys]) * [geo.COS, 1]
    near = weights([raw[k] for k in keys], centers)
    w = matrix(near)
    rng = np.random.default_rng(20240113)
    drawn = draws(near, rng)
    v = pd.read_csv(PROCESSED / "town_votes.csv")
    v = v[v.dataset == "P"]
    total = v.groupby(["date", "county", "tkey"]).votes.sum()
    party = v.groupby(["date", "party", "county", "tkey"]).votes.sum()
    out: dict = {"parties": PARTIES, "moran": [], "lisa": {}, "covariates": list(COVARIATES.values()), "model": [], "resid": {}, "demoDate": DEMO_DATE}
    share = {}
    for date in sorted(v.date.unique()):
        row, clusters = [date[:4]], []
        for p in PARTIES:
            s = (party[date, p] / total[date] * 100).reindex(pd.MultiIndex.from_tuples(keys))
            miss = int(s.isna().sum())
            x = s.fillna(s.mean()).to_numpy()  # 沒有資料的鄉鎮用平均代替，數量一起輸出
            share[date, p] = x
            i, pv = moran(x, w, rng)
            row += [round(i, 3), round(pv, 3), miss]
            clusters.append({n: c for n, c, ok in zip(names, lisa(x, near, drawn), s.notna()) if ok and c != "NS"})
        out["moran"].append(row)
        out["lisa"][date[:4]] = clusters
    demo = pd.read_csv(PROCESSED / "demographics.csv").set_index(["county", "tkey"]).loc[keys]
    x = demo[list(COVARIATES)].assign(income_median=np.log(demo.income_median)).to_numpy()
    x = (x - x.mean(0)) / x.std(0)
    ballots = total[DEMO_DATE].loc[keys].to_numpy(float)
    county = np.array([c for c, _ in keys])
    out["vif"] = [round(float(q), 1) for q in np.diag(np.linalg.inv(np.corrcoef(x.T)))]
    for pi, p in enumerate(PARTIES):
        y = share[DEMO_DATE, p]
        for weighted in (0, 1):
            for fixed in (0, 1):
                m = regress(y, x, ballots if weighted else np.ones(len(y)), county if fixed else None)
                i, pv = moran(m["resid"], w, rng)
                out["model"].append({"party": pi, "weighted": weighted, "fixed": fixed, "beta": [round(float(q), 2) for q in m["beta"]], "se": [round(float(q), 2) for q in m["se"]], "r2": round(float(m["r2"]), 3), "moran": round(i, 3), "p": round(pv, 3)})
                if weighted and fixed:
                    out["resid"][p] = {n: round(float(r), 1) for n, r in zip(names, m["resid"])}
    out["demo"] = {n: [int(r.pop), round(r.age_median, 1), round(r.college, 1), int(r.income_median), round(r.age65, 1)] for n, r in zip(names, demo.rename(columns={"pop": "people"}).assign(pop=demo["pop"].to_numpy()).itertuples())}
    out |= for_maps(v)
    publish("spatial", "SPATIAL", out)
    for r in out["moran"]:
        print(r)
    print("VIF", out["vif"])
    for m in out["model"]:
        print(m)


if __name__ == "__main__":
    main()
