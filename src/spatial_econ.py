"""空間分析（368 個鄉鎮市區）→ dist/election/spatial.json

  moran  歷屆總統選舉得票率的 Global Moran's I 與 999 次置換檢定的雙尾 p 值
  lisa   Local Moran 群聚類型：HH／LL／HL／LH；沒列出來的是不明顯（NS）。條件式置換 99,999 次、雙尾 p ≤ 0.05；
         後面有 * 的，用 Benjamini–Hochberg 校正（每張圖 368 個鄉鎮一起，q ≤ 0.05）後仍然顯著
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
LISA_PERMS = 99_999
ALPHA = 0.05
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


def neighbours(n: int, i: int, k: int, rng: np.random.Generator, perms: int) -> np.ndarray:
    """perms 組「不含自己、不重複」的 k 個假鄰居。鄰居少時直接抽、有重複的整組重抽，比重排全部快很多。"""
    if k * k > n:
        pick = np.argpartition(rng.random((perms, n - 1)), k - 1, axis=1)[:, :k]
    else:
        got: list = []
        while (more := perms - sum(q.shape[1] for q in got)) > 0:
            col = rng.integers(0, n - 1, (int(more * 1.4) + 10, k), dtype=np.int32).T.copy()  # 一列一個鄰居，兩兩比有沒有重複，比每組各自排序快
            same = np.zeros(col.shape[1], bool)
            for a in range(1, k):
                for b in range(a):
                    same |= col[a] == col[b]
            got.append(col.take(np.flatnonzero(~same)[:more], axis=1))
        pick = np.concatenate(got, axis=1).T.astype(np.intp)
    return pick + (pick >= i)


def lisa(X: np.ndarray, near: list[np.ndarray], rng: np.random.Generator, perms: int = LISA_PERMS) -> tuple[np.ndarray, np.ndarray]:
    """X＝張數 × 單位。條件式置換，所有張數共用假鄰居。→ (類型 HH／LL／HL／LH, 雙尾 p 值)，形狀跟 X 一樣。"""
    Z = (X - X.mean(1, keepdims=True)) / X.std(1, keepdims=True)
    lag, p = np.empty_like(Z), np.empty_like(Z)
    for i, nb in enumerate(near):
        lag[:, i] = Z[:, nb].mean(1)
        up = down = 0
        for part in np.array_split(neighbours(len(near), i, len(nb), rng, perms), max(1, perms // 20_000)):
            sim = np.array([z.take(part.T).sum(0) for z in Z]) / len(nb)
            up, down = up + np.count_nonzero(sim >= lag[:, [i]] - 1e-12, axis=1), down + np.count_nonzero(sim <= lag[:, [i]] + 1e-12, axis=1)
        p[:, i] = np.minimum(1, 2 * (1 + np.minimum(up, down)) / (perms + 1))
    return np.char.add(np.where(Z > 0, "H", "L"), np.where(lag > 0, "H", "L")), p


def fdr(p: np.ndarray, q: float = ALPHA) -> np.ndarray:
    """Benjamini–Hochberg：→ 校正後仍然顯著的（True）。"""
    s = np.sort(p)
    ok = np.flatnonzero(s <= q * np.arange(1, p.size + 1) / p.size)
    return p <= s[ok[-1]] if ok.size else np.zeros(p.size, bool)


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
    v = pd.read_csv(PROCESSED / "town_votes.csv")
    v = v[v.dataset == "P"]
    total = v.groupby(["date", "county", "tkey"]).votes.sum()
    party = v.groupby(["date", "party", "county", "tkey"]).votes.sum()
    out: dict = {"parties": PARTIES, "moran": [], "lisa": {}, "covariates": list(COVARIATES.values()), "model": [], "resid": {}, "demoDate": DEMO_DATE}
    share, missing = {}, []
    for date in sorted(v.date.unique()):
        row = [date[:4]]
        for p in PARTIES:
            s = (party[date, p] / total[date] * 100).reindex(pd.MultiIndex.from_tuples(keys))
            miss = int(s.isna().sum())
            x = s.fillna(s.mean()).to_numpy()  # 沒有資料的鄉鎮用平均代替，數量一起輸出
            share[date, p] = x
            i, pv = moran(x, w, rng)
            row += [round(i, 3), round(pv, 3), miss]
            missing.append(s.isna().to_numpy())
        out["moran"].append(row)
    kinds, ps = lisa(np.array(list(share.values())), near, np.random.default_rng(39))
    for (date, _), kind, p, no in zip(share, kinds, ps, missing):
        own, star = np.flatnonzero(~no), np.zeros(len(names), bool)
        star[own] = fdr(p[own])
        out["lisa"].setdefault(date[:4], []).append({names[i]: kind[i] + "*" * int(star[i]) for i in own if p[i] <= ALPHA})
    out["perms"] = LISA_PERMS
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
    for y, both in out["lisa"].items():
        print(y, "群聚：校正前 → 校正後", *(f"{PARTIES[i]} {len(c)} → {sum(k.endswith('*') for k in c.values())}" for i, c in enumerate(both)))
    print("VIF", out["vif"])
    for m in out["model"]:
        print(m)


if __name__ == "__main__":
    main()
