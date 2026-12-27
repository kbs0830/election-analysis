"""把鄰近效應放進社經迴歸（BYM2），跟舊的一般迴歸並列 → site/model-data.js（社經模型頁）

  得票率 = 截距 + 六個社經變數 + σ(√φ·u + √(1−φ)·v)
  u  鄰居互相像的部分（ICAR，縮放成平均變異 1）；v  各地獨立的部分；φ  沒解釋到的差異裡，有多少是鄰居互相像
得票率是連續數字，所以 β、u、v 都能直接積分掉，只剩 σ 與 φ 兩個參數。在細格子上算出它們的後驗機率再獨立抽樣，不用 MCMC，也就沒有收斂問題（R-hat、ESS 不適用）。
先驗：σ 指數分布（平均 10 個百分點）、φ 均勻 0–1、β 平均 0 標準差 30 個百分點（標準化後）、截距幾乎不限制。
鄰接同 spatial_econ.weights()，改成雙向；還是分成好幾塊的，用最近的一對接起來（離島）。

MODEL = {vars, towns, shape, vb, x:[[六個變數]], vif, party:[{name, ols3, ols6, bym3, bym6, moran, phi, sigma, loo, y, u, v}], check}
係數＝該變數多 1 個標準差，得票率差幾個百分點：[平均, 2.5%, 97.5%]
用法：python src/bym2.py（要先跑 prepare_demographics.py、cartogram.py）
"""
import json

import numpy as np
import pandas as pd

import geo
import shp
from datasets import DIST
from paths import PROCESSED, ROOT
from prepare_town import town_key
from spatial_econ import DEMO_DATE, TRIO, matrix, moran, regress, weights

OUT = ROOT / "site" / "model-data.js"
VARS = {"age_median": "年齡中位數", "college": "大專以上占比", "income_median": "所得中位數（對數）", "indigenous": "原住民占比", "young": "20–39 歲占比", "move": "淨遷入率"}
OLD = 3  # 前三個是舊模型用的
DRAWS = 8000
SD_BETA, SD_BASE, MEAN_SIGMA = 30.0, 1000.0, 10.0


def graph(near: list[np.ndarray], centers: np.ndarray) -> np.ndarray:
    n = len(near)
    a = np.zeros((n, n), bool)
    for i, nb in enumerate(near):
        a[i, nb] = a[nb, i] = True
    d = np.hypot(*(centers[:, None] - centers).transpose(2, 0, 1))
    while True:
        seen, stack = {0}, [0]
        while stack:
            for j in np.flatnonzero(a[stack.pop()]):
                if j not in seen:
                    seen.add(j)
                    stack.append(j)
        if len(seen) == n:
            return a
        inside = np.array(sorted(seen))
        rest = np.setdiff1d(np.arange(n), inside)
        i, j = np.unravel_index(d[np.ix_(inside, rest)].argmin(), (len(inside), len(rest)))
        a[inside[i], rest[j]] = a[rest[j], inside[i]] = True


def basis(a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """ICAR 共變異的特徵分解，縮放到各地變異的幾何平均是 1。"""
    e, v = np.linalg.eigh(np.diag(a.sum(1)) - a.astype(float))
    r = np.where(e > 1e-8, 1 / np.maximum(e, 1e-8), 0)
    return r / np.exp(np.log(((v ** 2) * r).sum(1)).mean()), v


def fit(y: np.ndarray, x: np.ndarray, r: np.ndarray, v: np.ndarray, rng: np.random.Generator, draws: int = DRAWS, grid: int = 120, local: bool = True) -> dict:
    """local=False：只要係數與散布，不算各地的 u、v（亂數照抽，結果才會一樣）。"""
    X = np.column_stack([x, np.ones(len(y))])
    yy, XX = v.T @ y, v.T @ X
    prior = np.diag(1 / np.r_[np.full(x.shape[1], SD_BETA), SD_BASE] ** 2)
    s0 = np.log((y - X @ np.linalg.lstsq(X, y, rcond=None)[0]).std())
    ls, ph = np.linspace(s0 - 1.2, s0 + 1.2, grid), (np.arange(grid) + .5) / grid
    c = np.outer(ph, r) + 1 - ph[:, None]
    A, b, q = np.einsum("jn,na,nb->jab", 1 / c, XX, XX, optimize=True), (yy / c) @ XX, (yy ** 2 / c).sum(1)
    s2 = np.exp(2 * ls)[:, None, None, None]  # 以下前兩軸是格子：σ、φ
    L = np.linalg.cholesky(A / s2 + prior)
    z = np.linalg.solve(L, b[:, :, None] / s2)[..., 0]
    lp = (-len(y) * ls + ls - np.exp(ls) / MEAN_SIGMA)[:, None] - .5 * np.log(c).sum(1) - np.log(np.diagonal(L, axis1=2, axis2=3)).sum(2) - .5 * (q / s2[..., 0, 0] - (z ** 2).sum(2))
    p = np.exp(lp - lp.max())
    at = rng.choice(grid * grid, draws, p=(p / p.sum()).ravel())
    i, j = np.divmod(at, grid)
    k = X.shape[1]
    e = rng.standard_normal((draws, k + len(y)))  # 每次抽樣：前 k 個給係數，其餘給各地
    sig, phi = np.exp(ls[i]), ph[j]
    beta = np.linalg.solve(L[i, j].transpose(0, 2, 1), (z[i, j] + e[:, :k])[..., None])[..., 0]
    if not local:
        return {"beta": beta, "sigma": sig, "phi": phi}
    f, c = phi[:, None], c[j]
    u = (f * r / c * (yy - beta @ XX.T) + sig[:, None] * np.sqrt(f * r * (1 - f) / c) * e[:, k:]) @ v.T
    return {"beta": beta, "u": u, "v": y - beta @ X.T - u, "sigma": sig, "phi": phi}


def loo(y: np.ndarray, x: np.ndarray, r=None, v=None, sigma=1.0, phi=0.0) -> float:
    """輪流蓋住一個鄉鎮，用其他鄉鎮猜它，平均差幾個百分點（均方根）。"""
    X = np.column_stack([x, np.ones(len(y))])
    P = np.eye(len(y)) / sigma ** 2 if r is None else (v / (sigma ** 2 * (phi * r + 1 - phi))) @ v.T
    M = P - P @ X @ np.linalg.solve(X.T @ P @ X, X.T @ P)
    return float(np.sqrt(np.mean((M @ y / np.diag(M)) ** 2)))


def span(b: np.ndarray, nd: int = 2) -> list:
    return [round(float(q), nd) for q in (b.mean(), *np.quantile(b, [.025, .975]))]


def check(x: np.ndarray, r: np.ndarray, v: np.ndarray, beta: np.ndarray, sigma: float, phi: float, times: int = 100) -> dict:
    """已知答案的假資料：95% 區間該有 95% 蓋到真正的係數。"""
    rng = np.random.default_rng(5)
    hit, old, got = [], [], []
    for _ in range(times):
        y = x @ beta + 40 + v @ (sigma * np.sqrt(phi * r + 1 - phi) * rng.standard_normal(len(r)))
        f = fit(y, x, r, v, rng, 1000, 40, local=False)
        lo, hi = np.quantile(f["beta"][:, :len(beta)], [.025, .975], axis=0)
        hit.append((lo <= beta) & (beta <= hi))
        m = regress(y, x, np.ones(len(y)), None)
        old.append(np.abs(m["beta"] - beta) <= 1.96 * m["se"])
        got.append(f["phi"].mean())
    return {"times": times, "bym": round(float(np.mean(hit)) * 100, 1), "ols": round(float(np.mean(old)) * 100, 1), "phi": [round(phi, 2), round(float(np.mean(got)), 2)]}


def main() -> None:
    raw = {(c, town_key(c, n)): r for c, n, r in geo.features()}
    keys = sorted(raw)
    centers = np.array([shp.centroid(raw[k]) for k in keys]) * [geo.COS, 1]
    near = weights([raw[k] for k in keys], centers)
    w, (r, v) = matrix(near), basis(graph(near, centers))
    demo = pd.read_csv(PROCESSED / "demographics.csv").set_index(["county", "tkey"]).loc[keys]
    x = demo[list(VARS)].assign(income_median=np.log(demo.income_median)).to_numpy()
    z = (x - x.mean(0)) / x.std(0)
    t = pd.read_csv(PROCESSED / "town_votes.csv")
    t = t[(t.dataset == "P") & (t.date == DEMO_DATE)]
    total = t.groupby(["county", "tkey"]).votes.sum().loc[keys].to_numpy(float)
    rng = np.random.default_rng(11)
    parties, first = [], None
    for name in TRIO:
        y = t[t.party == name].groupby(["county", "tkey"]).votes.sum().loc[keys].to_numpy() / total * 100
        row: dict = {"name": name, "y": y.round(1).tolist(), "moran": {}, "loo": {}, "r2": {}}
        for tag, xs in (("3", z[:, :OLD]), ("6", z)):
            for kind, ww in (("ols", np.ones(len(y))), ("wls", total)):
                m = regress(y, xs, ww, None)
                row[kind + tag] = [[round(float(b), 2), round(float(b - 1.96 * s), 2), round(float(b + 1.96 * s), 2)] for b, s in zip(m["beta"], m["se"])]
                row["moran"][kind + tag], row["r2"][kind + tag] = round(moran(m["resid"], w, rng, 199)[0], 2), round(float(m["r2"]), 2)
            row["loo"]["ols" + tag] = round(loo(y, xs), 1)
            f = fit(y, xs, r, v, rng)
            row["bym" + tag] = [span(f["beta"][:, k]) for k in range(xs.shape[1])]
            some = f["v"][:1000] - f["v"][:1000].mean(1, keepdims=True)
            row["moran"]["bym" + tag] = span((some @ w.T * some).sum(1) / (some ** 2).sum(1))
            row["loo"]["bym" + tag] = round(loo(y, xs, r, v, f["sigma"].mean(), f["phi"].mean()), 1)
            row["phi" + tag], row["sigma" + tag] = span(f["phi"]), span(f["sigma"], 1)
        row["u"], row["v"] = f["u"].mean(0).round(1).tolist(), f["v"].mean(0).round(1).tolist()
        first = first or (f["beta"][:, :len(VARS)].mean(0), float(f["sigma"].mean()), float(f["phi"].mean()))
        parties.append(row)
        print(name, {k: row[k] for k in row if k not in "yuv"}, flush=True)
    g = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))
    ids = ["/".join(k) for k in keys]
    out = {"vars": list(VARS.values()), "sd": x.std(0).round(2).tolist(), "towns": [[k, g["nation"][k]["n"]] for k in ids], "shape": [g["nation"][k]["d"] for k in ids], "vb": g["vb"],
           "x": demo[list(VARS)].round(1).to_numpy().tolist(), "vif": [round(float(q), 1) for q in np.diag(np.linalg.inv(np.corrcoef(z.T)))], "party": parties, "check": check(z, r, v, *first)}
    print("VIF", out["vif"], "假資料", out["check"])
    OUT.write_text("window.MODEL=" + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
