"""票數變化與選民流向（site/flow.html）的資料 → site/flow-data.js。

一、票數變化拆解（算術，沒有假設）：得票＝選舉人數 × 有效票比例 × 得票率，三項都用 Shapley 值分攤，加起來剛好等於票數變化。
    這裡只輸出每個鄉鎮每屆的四個數字，網頁當場算；split() 是同一個算法，用來核對。
二、選民流向（統計推論）：只有各村里的總數，沒有個人資料，要靠假設才能估。
    上下界＝Duncan–Davis／Fréchet：不加任何假設，數學上不可能超出的範圍。
    估計＝受限最小平方（每列加總 100%、不能是負的）：全國村里、全國鄉鎮、各縣市分開三種，
          再加「同溫層」：某黨越強的地方，每個人越容易投它；強度 κ 假設 0 到 2。只看總數分不出 κ 是多少，所以全部都算。
    點＝這些算法的平均；區間＝這些算法與鄉鎮抽樣（bootstrap）95% 範圍的聯集，再用上下界截斷。
    放寬＝用已知答案的假資料（TRUTH[0]）量出區間還差多少才抓得到 95% 的格子，所有區間往兩邊加這麼多。
    人數不到 5% 的組不管怎麼估都不準，區間直接用上下界。
    check()：換一組不同答案的假資料（TRUTH[1]）跑同一套方法，把抓到幾格寫進網頁。
FLOW={towns:[[縣市/鍵, 名稱]], shape, vb, years:[日期], t:{年:[[選舉人],[有效票],[民進黨],[國民黨]]},
      flows:[{id, rows, cols, n:[每列人數], villages, p／lo／hi／bl／bh:[[千分比]]}], check:[{name, hit, n, old, err}], margin:放寬幾個千分點}
用法：python src/build_flow.py（要先跑 build_village_site.py 與 cartogram.py；約 1 分鐘）
"""
import json

import numpy as np
import pandas as pd

from build_bellwether import call
from datasets import DIST
from paths import PROCESSED, ROOT
from slices import COUNTY_CODE

OUT = ROOT / "site" / "flow-data.js"
VILLAGE = ROOT / "site" / "village"
DPP, KMT, PFP, TPP = "民主進步黨", "中國國民黨", "親民黨", "台灣民眾黨"
NONE = "沒投或廢票"
KAPPA = (0, 0.5, 1, 1.5, 2)
SMALL = 0.05
DRAWS = 200


# ---------- 一、票數變化拆解 ----------
def split(a: tuple, b: tuple) -> list[float]:
    """a、b＝前後兩屆的（選舉人數, 有效票, 某黨得票）→ [選舉人數, 投票率, 得票率] 各造成多少票的變化，加起來＝得票的變化。"""
    f0, f1 = ((x[0], x[1] / x[0], x[2] / x[1]) for x in (a, b))
    out = []
    for i in range(3):
        j, k = (x for x in range(3) if x != i)
        out.append((f1[i] - f0[i]) * ((f0[j] * f0[k] + f1[j] * f1[k]) / 3 + (f0[j] * f1[k] + f1[j] * f0[k]) / 6))
    return out


def town_numbers(keys: list[str]) -> dict:
    turnout, votes = (pd.read_csv(PROCESSED / f"{n}.csv") for n in ("town_turnout", "town_votes"))
    turnout, votes = (d[d.dataset == "P"].assign(u=lambda x: x.county + "/" + x.tkey) for d in (turnout, votes))
    out = {}
    for date, g in turnout.groupby("date"):
        v = votes[votes.date == date]
        cols = [g.groupby("u").electors.sum(), g.groupby("u").valid.sum(), *(v[v.party == p].groupby("u").votes.sum() for p in (DPP, KMT))]
        if any(set(c.index) != set(keys) for c in cols) or not v.groupby("u").votes.sum().equals(cols[1].rename("votes")):
            raise SystemExit(f"{date}：鄉鎮不齊，或得票合計不等於有效票")
        out[date[:4]] = [c[keys].astype(int).tolist() for c in cols]
    return out


# ---------- 二、選民流向 ----------
def village_votes() -> dict[str, tuple]:
    """→ {流向: (前面的票, 後面的票, 縣市, 鄉鎮)}，一列一個村里；合併計票、界線可能調整過的不用。"""
    rows: dict[str, list] = {"p2024": [], "pv2024": []}
    for county, code in COUNTY_CODE.items():
        base, rest, past = (call(VILLAGE / f"{code}{x}.js") for x in ("", "-r", "-p"))
        old, new = [c[1] for c in past["cand"]["2020"]], [base["party"][i][0] for _, i in base["cand"]]
        for tk, t in base["towns"].items():
            h = past["towns"][tk]
            cut = set(h["cut"].get("2024", []))
            for i in range(len(t["v"])):
                a, b, q = h["y"]["2020"][i], rest["towns"][tk]["p"][i], h["pv"][i]
                if not b or len(b) > 6 and b[6]:
                    continue
                y = [b[new.index(p)] for p in (DPP, KMT, TPP)]
                y.append(b[5] - sum(y))
                if a and i not in cut and not (len(a) > 6 and a[6]):
                    x = [a[old.index(p)] for p in (DPP, KMT, PFP)]
                    rows["p2024"].append((x + [a[5] - sum(x)], y, county, f"{county}/{tk}"))
                if q and not (len(q) > 4 and q[4]) and b[5] >= q[3]:
                    z = [q[new.index(p)] for p in (DPP, KMT, TPP)]
                    rows["pv2024"].append((y, [*z, q[3] - sum(z), b[5] - q[3]], county, f"{county}/{tk}"))
    return {k: (np.array([r[0] for r in v], float), np.array([r[1] for r in v], float), np.array([r[2] for r in v]), np.array([r[3] for r in v])) for k, v in rows.items()}


def share(m: np.ndarray) -> np.ndarray:
    return m / m.sum(1, keepdims=True)


def add_up(m: np.ndarray, ix: np.ndarray) -> np.ndarray:
    out = np.zeros((ix.max() + 1, m.shape[1]))
    np.add.at(out, ix, m)
    return out


def bounds(X: np.ndarray, Y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """每一格的上下界。兩屆選舉人數不同，所以兩邊都換成占當地選舉人的比例。"""
    x, y, w = share(X)[:, :, None], share(Y)[:, None, :], X.sum(1)[:, None, None]
    total = X.sum(0)[:, None]
    return (np.maximum(0, x + y - 1) * w).sum(0) / total, (np.minimum(x, y) * w).sum(0) / total


def simplex(v: np.ndarray) -> np.ndarray:
    """每列投影成「不是負的、加總是 1」裡最近的一點。"""
    flat = v.reshape(-1, v.shape[-1])
    u = -np.sort(-flat, 1)
    c = np.cumsum(u, 1) - 1
    k = np.arange(1, flat.shape[1] + 1)
    r = (u - c / k > 0).sum(1) - 1
    return np.maximum(flat - (c[np.arange(len(flat)), r] / (r + 1))[:, None], 0).reshape(v.shape)


def least_squares(A: np.ndarray, B: np.ndarray, steps: int = 600) -> np.ndarray:
    """min |xP − y|²，P 每列在機率單純形上；A＝x'wx、B＝x'wy，可以一次解很多組。"""
    size = np.trace(A, axis1=-2, axis2=-1)[..., None, None]
    P = Z = np.full(B.shape, 1 / B.shape[-1])
    t = 1.0
    for _ in range(steps):
        Q = simplex(Z - (A @ Z - B) / size)
        s = (1 + (1 + 4 * t * t) ** 0.5) / 2
        Z, P, t = Q + (t - 1) / s * (Q - P), Q, s
    return P


def moments(X: np.ndarray, Y: np.ndarray, ix: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    x, y, w = share(X), share(Y), X.sum(1)
    out = []
    for z in (x, y):
        m = np.zeros((ix.max() + 1, x.shape[1], z.shape[1]))
        np.add.at(m, ix, np.einsum("n,ni,nj->nij", w, x, z))
        out.append(m)
    return out[0], out[1]


def straight(X: np.ndarray, Y: np.ndarray, town: np.ndarray, county_of: np.ndarray, seed: int = 0) -> np.ndarray:
    """→ [3 種算法, 1＋DRAWS, 列, 欄]；第 0 個用全部資料，其他每個縣市各自重抽鄉鎮。"""
    n = county_of.size
    Xt, Yt = add_up(X, town), add_up(Y, town)
    small, large = moments(X, Y, town), moments(Xt, Yt, np.arange(n))
    rng, W = np.random.default_rng(seed), np.ones((DRAWS + 1, n))
    groups = [np.flatnonzero(county_of == c) for c in range(county_of.max() + 1)]
    for m in groups:
        for b in range(1, DRAWS + 1):
            W[b, m] = np.bincount(rng.integers(0, m.size, m.size), minlength=m.size)
    every = [least_squares(*(np.tensordot(W, z, 1) for z in s)) for s in (small, large)]
    own, size = 0, 0
    for m in groups:
        q = (W[:, m] @ Xt[m])[..., None]
        own, size = own + least_squares(*(np.tensordot(W[:, m], z[m], 1) for z in small), 400) * q, size + q
    return np.stack([*every, own / size])


def echo(X: np.ndarray, Y: np.ndarray, kappa: float, same: list, start: np.ndarray, steps: int = 700) -> tuple[np.ndarray, np.ndarray]:
    """同溫層：第 i 組投第 j 欄的比例 ∝ exp(θij ＋ κ × 當地第 same[j] 組比全國多的比例)。→ (全國流向, θ)"""
    x, y, w = share(X), share(Y), X.sum(1) / X.sum()
    c = np.zeros_like(y)
    for j, i in enumerate(same):
        if i is not None:
            c[:, j] = x[:, i] - w @ x[:, i]
    K = np.exp(kappa * c)[:, None, :]
    theta, m, v = start.copy(), 0.0, 0.0

    def rates():
        e = np.exp(theta)[None] * K
        return e / e.sum(2, keepdims=True)

    for s in range(1, steps + 1):
        M = rates()
        r = np.einsum("ni,nij->nj", x, M) - y
        g = np.einsum("n,ni,nij,nij->ij", w, x, M, r[:, None, :] - np.einsum("nij,nj->ni", M, r)[:, :, None]) * 100
        m, v = 0.9 * m + 0.1 * g, 0.99 * v + 0.01 * g * g
        theta = theta - 0.05 * (m / (1 - 0.9**s)) / (np.sqrt(v / (1 - 0.99**s)) + 1e-9)
        theta = np.clip(theta - theta.max(1, keepdims=True), -9, 0)
    return np.einsum("ni,nij->ij", X, rates()) / X.sum(0)[:, None], theta


def estimate(X: np.ndarray, Y: np.ndarray, county: np.ndarray, town: np.ndarray, same: list, margin: float = 0) -> dict:
    """→ {p 點, lo／hi 區間, bl／bh 數學上下界, old 只用一般做法的區間}，都是比例。"""
    names, ix = np.unique(town, return_inverse=True)
    county_of = np.zeros(names.size, int)
    county_of[ix] = np.unique(county, return_inverse=True)[1]
    z = straight(X, Y, ix, county_of)
    old = np.percentile(z, 2.5, axis=1).min(0), np.percentile(z, 97.5, axis=1).max(0)
    Xt, Yt = add_up(X, ix), add_up(Y, ix)
    more = []
    for A, B in ((Xt, Yt), (X[::4], Y[::4])):  # 鄉鎮；村里每 4 個取 1 個，省時間
        theta = np.log(least_squares(*(q.sum(0) for q in moments(A, B, np.zeros(len(A), int)))) + 0.01)
        for k in KAPPA:
            p, theta = echo(A, B, k, same, theta)
            more.append(p)
    points = np.stack([*z[:, 0], *more])
    lo, hi = np.minimum(old[0], points.min(0)) - margin, np.maximum(old[1], points.max(0)) + margin
    bl, bh = bounds(X, Y)
    few = X.sum(0) / X.sum() < SMALL
    lo, hi = np.where(few[:, None], bl, np.clip(lo, bl, bh)), np.where(few[:, None], bh, np.clip(hi, bl, bh))
    return {"p": np.clip(points.mean(0), bl, bh), "lo": lo, "hi": hi, "bl": bl, "bh": bh, "old": old}


def tenths(p: np.ndarray) -> list[list[int]]:
    """比例 → 千分比整數，每列加總剛好 1000（最大餘數法）。"""
    out = []
    for row in p / p.sum(1, keepdims=True) * 1000:
        n = np.floor(row).astype(int)
        n[np.argsort(n - row, kind="stable")[: 1000 - n.sum()]] += 1
        out.append(n.tolist())
    return out


TRUTH = np.array([[[0.62, 0.04, 0.20, 0.14], [0.03, 0.76, 0.10, 0.11], [0.10, 0.20, 0.52, 0.18], [0.09, 0.06, 0.10, 0.75]],   # 量放寬幅度用
                  [[0.70, 0.02, 0.12, 0.16], [0.05, 0.66, 0.21, 0.08], [0.20, 0.30, 0.30, 0.20], [0.05, 0.10, 0.17, 0.68]]])  # 驗收用
CASES = [("每個地方的流向都一樣", 0, 0), ("各地隨機不同", 0.25, 0), ("同溫層效果 1", 0.25, 1), ("同溫層效果 2", 0.25, 2), ("反過來：越強的地方越留不住", 0.25, -1)]


def pretend(X: np.ndarray, county: np.ndarray, town: np.ndarray, spread: float, kappa: float, truth: np.ndarray, rng) -> tuple[np.ndarray, np.ndarray]:
    """用真的 2020 年村里得票，照已知的流向產生假的下一屆。→ (假的得票, 真正的全國流向)"""
    c, t = (np.unique(v, return_inverse=True)[1] for v in (county, town))
    M = np.log(truth) + rng.normal(0, spread, (c.max() + 1, 4, 4))[c] + rng.normal(0, spread, (t.max() + 1, 4, 4))[t]
    x = share(X)
    M[:, :, [0, 1, 3]] += (kappa * (x - np.average(x, axis=0, weights=X.sum(1))))[:, None, [0, 1, 3]]
    M = np.exp(M)
    M /= M.sum(2, keepdims=True)
    Y = sum(rng.multinomial(X[:, i].astype(int), M[:, i]) for i in range(4)).astype(float)
    return Y, np.einsum("ni,nij->ij", X, M) / X.sum(0)[:, None]


def trial(X: np.ndarray, county: np.ndarray, town: np.ndarray, which: int, margin: float = 0) -> list[tuple[str, np.ndarray, dict]]:
    rng, out = np.random.default_rng(20261225 + which), []
    for name, spread, kappa in CASES:
        Y, truth = pretend(X, county, town, spread, kappa, TRUTH[which], rng)
        out.append((name, truth, estimate(X, Y, county, town, SAME["p2024"], margin)))
    return out


def widen(X: np.ndarray, county: np.ndarray, town: np.ndarray) -> float:
    """第一組假資料：真正的比例跑出區間多遠，取 95% 的位置，進位到 0.5 個百分點。"""
    away = np.concatenate([np.maximum(0, np.maximum(e["lo"] - truth, truth - e["hi"])).ravel() for _, truth, e in trial(X, county, town, 0)])
    return float(np.ceil(np.percentile(away, 95) * 200) / 200)


def check(X: np.ndarray, county: np.ndarray, town: np.ndarray, margin: float) -> list[dict]:
    out = []
    for name, truth, e in trial(X, county, town, 1, margin):
        inside = [int(((truth >= lo - 5e-4) & (truth <= hi + 5e-4)).sum()) for lo, hi in ((e["lo"], e["hi"]), e["old"])]
        out.append({"name": name, "hit": inside[0], "old": inside[1], "n": truth.size, "err": round(float(np.abs(e["p"] - truth).mean() * 100), 1)})
    return out


SAME = {"p2024": [0, 1, None, 3], "pv2024": [0, 1, 2, None, 3]}
LABEL = {"p2024": (["2020 民進黨", "2020 國民黨", "2020 親民黨", NONE], ["民進黨", "國民黨", "民眾黨", NONE]),
         "pv2024": (["總統投民進黨", "總統投國民黨", "總統投民眾黨", NONE], ["民進黨", "國民黨", "民眾黨", "其他政黨", NONE])}


def main() -> None:
    g = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))
    keys = sorted(g["nation"])
    data = village_votes()
    X, _, county, town = data["p2024"]
    margin = widen(X, county, town)
    print(f"區間往兩邊各放寬 {margin * 100:.1f} 個百分點")
    flows = []
    for name, (X, Y, county, town) in data.items():
        e = estimate(X, Y, county, town, SAME[name], margin)
        down, up = (lambda m: np.floor(m * 1000 + 1e-9).astype(int).tolist()), (lambda m: np.ceil(m * 1000 - 1e-9).astype(int).tolist())
        flows.append({"id": name, "rows": LABEL[name][0], "cols": LABEL[name][1], "n": X.sum(0).astype(int).tolist(), "villages": len(X),
                      "p": tenths(e["p"]), "lo": down(e["lo"]), "hi": up(e["hi"]), "bl": down(e["bl"]), "bh": up(e["bh"])})
        print(name, len(X), "個村里")
        for r, *row in zip(LABEL[name][0], flows[-1]["p"], flows[-1]["lo"], flows[-1]["hi"]):
            print("  ", r, "　".join(f"{a / 10:.1f}（{b / 10:.0f}–{c / 10:.0f}）" for a, b, c in zip(*row)))
    X, _, county, town = data["p2024"]
    x = {"towns": [[k, g["nation"][k]["n"]] for k in keys], "shape": [g["nation"][k]["d"] for k in keys], "vb": g["vb"], "t": town_numbers(keys),
         "flows": flows, "check": check(X, county, town, margin), "margin": round(margin * 1000)}
    for c in x["check"]:
        print(c)
    OUT.write_text("window.FLOW=" + json.dumps(x, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8", newline="\n")
    print(f"{OUT.name}：{OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
