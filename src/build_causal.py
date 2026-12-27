"""軌道通車與選票：村里層級的事件研究 → site/causal-data.js（site/causal.html 讀）。約 1 分鐘。

一個事件＝一批新車站（config/rail_stations.json）。車站 R 公尺內的村里跟同縣市、離得夠遠、通車前條件最像的村里比，看通車後的變化差多少。
先說好的主要結果（跑之前就定，不看結果改）：R＝1,000 公尺；民進黨、國民黨、其他、投票率四個數字 × 樣本夠的事件，一起做 BH 校正。
附近 1,000 公尺內更早就有別的新車站的村里不算（分不清是誰的影響）；剩不到 5 個里、或找不到 200 個假站位置的，不下結論。

  配對      通車前最後一次總統選舉的民進黨、國民黨得票率、投票率、20–39 歲占比、人口密度（取對數），同縣市裡馬氏距離最近的 5 個，可重複用。
            更早的選舉不拿來配，留著檢查通車前走勢是不是一樣。
  估計      每次選舉減掉通車前最後一次，再拿附近村里的平均減配對村里的平均。單一事件時等於雙向固定效應的事件研究。
            合併各事件時，每一批只跟沒通車的比（Callaway & Sant'Anna 的作法），不會拿已經通車的當對照。
  搬站檢定  同一批車站整組平移、旋轉到全台其他沒有新車站的地方，試 TRY 個位置，留下圈到的村里數在一半到兩倍之間的，再取人口密度最接近的 PLACEBO 個，
            照一樣的步驟重算。真的結果要比大部分假的都大才算不尋常。
            附近的村里彼此很像，鄉鎮又只有幾個，靠一般標準誤會太樂觀，所以以這個為準。
  合成控制  用同縣市的其他鄉鎮湊出通車前最像的組合；每個鄉鎮輪流當假的通車區。
  人口      用戶籍 20–39 歲占比與選舉人數的變化，看差距是不是人口換了造成的。只有 2016、2020、2024 有年齡資料。
"""
import json
import re

import numpy as np

import build_cliffs as bc
import shp
import village_history
from datasets import DIST
from paths import ROOT
from prepare_demographics import read, split_area
from prepare_town import norm

OUT = ROOT / "site" / "causal-data.js"
STATIONS = ROOT / "config" / "rail_stations.json"
YEARS = bc.YEARS
VOTE_DAY = ("2012-01-14", "2016-01-16", "2020-01-11", "2024-01-13")
FIELD = ("dpp", "kmt", "other", "turnout", "electors", "young")
MAIN = FIELD[:4]
RADII = {"500": (0, 500), "1000": (0, 1000), "2000": (0, 2000), "ring": (2000, 5000)}
ENOUGH = 200  # 假站少於這個數就不下結論
AGE = re.compile(r"(?:(\d+)歲(?:以上)?-[男女]|people_age_(\d+)(?:up)?_[mf])$")
SUB = re.compile(r"(三民|鳳山)[一二]$")  # 108 年以前高雄這兩區分兩個戶政事務所
FAR, NEAR_OTHER, K, PLACEBO, TRY, SEED = 3000, 1000, 5, 400, 8000, 60


# ---------- 資料 ----------
def panel(keys: list[tuple[str, str, str]]) -> tuple[np.ndarray, np.ndarray]:
    """→ (村里 × 年 × FIELD, 四次都能用)。得票率、投票率、占比是 %；electors 是選舉人數取對數 × 100，相減就約等於成長 %。"""
    now: dict = {}
    for c, t, v in keys:
        now.setdefault((c, t), []).append(v)
    c24, p24 = bc.president()
    cands, past, _ = village_history.load(now, [p for _, p in c24])
    cands["2024"], past["2024"] = c24, p24
    y, ok = np.full((len(keys), 4, len(FIELD)), np.nan), np.ones(len(keys), bool)
    for j, year in enumerate(YEARS):
        two = [[p for _, p in cands[year]].index(p) for p in bc.PARTIES]
        hit = {k: village_history.moved_borders(past[YEARS[j - 1]][k], past[year][k]) for k in now} if j else {}
        for i, (c, t, v) in enumerate(keys):
            x = past[year].get((c, t), {}).get(v)
            if not x or x[-3] < bc.MIN_VOTES or v in hit.get((c, t), ()):
                ok[i] = False
                continue
            a, b = (x[q] / x[-3] * 100 for q in two)
            y[i, j, :5] = a, b, 100 - a - b, x[-2] / x[-1] * 100, np.log(x[-1]) * 100
    at = {(c, t, village_history.canon(v)): i for i, (c, t, v) in enumerate(keys)}
    for j, name in ((1, "age_10412.csv"), (2, "age_10812.csv"), (3, "age_11212.csv")):
        rows = read(name)
        n_, area_, li_ = ("人口數", "區域別", "村里") if "人口數" in rows[0] else ("people_total", "site_id", "village")  # 106 年以前的檔是英文欄名
        rows = [r for r in rows if r[n_].strip().isdigit() and int(r[n_])]
        ages = {c: int(m[1] or m[2]) for c in rows[0] if (m := AGE.match(c))}
        if len(ages) != 202:
            raise SystemExit(f"{name}：應有 0–100 歲男女 202 欄，實際 {len(ages)}")
        adult, young = [c for c, a in ages.items() if a >= 20], [c for c, a in ages.items() if 20 <= a < 40]
        for r in rows:
            i = at.get((*split_area(SUB.sub(r"\1區", re.sub(r"\s", "", r[area_]))), village_history.canon(norm(r[li_]))))
            n = sum(int(r[c]) for c in adult)
            if i is not None and n:
                y[i, j, 5] = sum(int(r[c]) for c in young) / n * 100
    return y, ok & ~np.isnan(y[:, 1:]).any((1, 2))


def centre(rings: list[np.ndarray]) -> np.ndarray:
    """最大一塊的面積中心。"""
    r = max(rings, key=lambda q: abs(shp.area2(q * [1, 1])))
    d = r - r[0]
    a = d[:-1, 0] * d[1:, 1] - d[1:, 0] * d[:-1, 1]
    return r[0] + ((d[:-1] + d[1:]) * a[:, None]).sum(0) / (3 * a.sum())


def flat(p: np.ndarray) -> np.ndarray:
    """經緯度 → 公尺平面（以北緯 24 度附近展開；幾十公里內的距離誤差約 1% 以內）。"""
    return np.column_stack([(p[..., 0] - 121) * 111320 * np.cos(np.radians(p[..., 1])), (p[..., 1] - 24) * 110850])


def nearest(p: np.ndarray, s: np.ndarray) -> np.ndarray:
    return np.sqrt(((p[:, None] - s[None]) ** 2).sum(2)).min(1)


# ---------- 估計 ----------
def match(x: np.ndarray, near: np.ndarray, pool: np.ndarray, inv: np.ndarray, k: int = K) -> np.ndarray:
    """near 每個村里在 pool 裡找最像的 k 個 → pool 每個村里的權重（加起來 1）。"""
    turn = np.linalg.cholesky(inv)  # 先轉成一般距離，再用 |a−b|² = |a|² + |b|² − 2ab 一次算完
    a, b = x[near] @ turn, x[pool] @ turn
    dist = (a ** 2).sum(1)[:, None] + (b ** 2).sum(1) - 2 * (a @ b.T)
    k = min(k, len(pool))
    pick = np.argpartition(dist, k - 1, axis=1)[:, :k]
    return np.bincount(pick.ravel(), minlength=len(pool)) / pick.size


def match_home(x: np.ndarray, near: np.ndarray, pool: np.ndarray, inv: np.ndarray, county: np.ndarray) -> np.ndarray | None:
    """每個村里只跟同縣市的配 → pool 的權重；有縣市不到 20 個對照村里就回 None。"""
    w = np.zeros(len(pool))
    for c in np.unique(county[near]):
        a, at = near[county[near] == c], np.flatnonzero(county[pool] == c)
        if len(at) < 20:
            return None
        w[at] = match(x, a, pool[at], inv) * len(a) / len(near)
    return w


def effect(y: np.ndarray, near: np.ndarray, pool: np.ndarray, w: np.ndarray, base: int) -> np.ndarray:
    """→ 年 × 欄：附近村里的變化 − 配對村里的變化（都減掉 base 那一年）。"""
    d = y - y[:, [base]]
    return d[near].mean(0) - np.tensordot(w, d[pool], 1)


def spread(y: np.ndarray, near: np.ndarray, pool: np.ndarray, w: np.ndarray, base: int, town: np.ndarray) -> np.ndarray:
    """以鄉鎮為群的標準誤 → 年 × 欄。"""
    d = y - y[:, [base]]
    a, b = d[near] - d[near].mean(0), d[pool] - np.tensordot(w, d[pool], 1)
    used = w > 0
    part, who = np.concatenate([a / len(near), -b[used] * w[used][:, None, None]]), np.concatenate([town[near], town[pool][used]])
    g = np.unique(who, return_inverse=True)[1]
    total = np.zeros((g.max() + 1, *part.shape[1:]))
    np.add.at(total, g, part)
    n = len(total)
    return np.sqrt((total ** 2).sum(0) * n / (n - 1))


def adjusted(y: np.ndarray, near: np.ndarray, pool: np.ndarray, w: np.ndarray, base: int, t: int, col: int) -> float:
    """加進 20–39 歲占比與選舉人數的變化後，通車附近還差多少（加權最小平方）。"""
    d = y[:, t] - y[:, base]
    used = w > 0
    i, sw = np.concatenate([near, pool[used]]), np.sqrt(np.concatenate([np.full(len(near), 1 / len(near)), w[used]]))
    x = np.column_stack([np.ones(len(i)), np.arange(len(i)) < len(near), d[i, 4], d[i, 5]]) * sw[:, None]
    return float(np.linalg.lstsq(x, d[i, col] * sw, rcond=None)[0][1])


def simplex(a: np.ndarray, b: np.ndarray, steps: int = 3000) -> np.ndarray:
    """min |a w − b|²，w ≥ 0 且加起來 1（加速的投影梯度法）。"""
    n = a.shape[1]
    w = z = np.full(n, 1 / n)
    q, c, s = a.T @ a, a.T @ b, 1.0
    rate, count = 1 / np.linalg.eigvalsh(q)[-1], np.arange(1, n + 1)
    for _ in range(steps):
        v = z - rate * (q @ z - c)
        u = np.sort(v)[::-1]
        cut = (np.cumsum(u) - 1) / count
        new = np.maximum(v - cut[np.flatnonzero(u > cut)[-1]], 0)
        s2 = (1 + np.sqrt(1 + 4 * s * s)) / 2
        z, w, s = new + (s - 1) / s2 * (new - w), new, s2
    return w


def synthetic(own: np.ndarray, donor: np.ndarray, base: int) -> tuple[np.ndarray, np.ndarray, float]:
    """own＝年 × 欄，donor＝鄉鎮 × 年 × 欄。用通車前的四個主要數字配 → (年 × 欄的差, 權重, 通車前的平均誤差)。"""
    pre = donor[:, :base + 1, :4].reshape(len(donor), -1)
    w = simplex(pre.T, own[:base + 1, :4].ravel())
    gap = own - np.tensordot(w, donor, 1)
    return gap, w, float(np.sqrt((gap[:base + 1, :4] ** 2).mean()))


def in_space(own: np.ndarray, donor: np.ndarray, base: int) -> dict:
    """合成控制＋每個對照鄉鎮輪流假裝通車 → 差距、權重、配得多準、p（通車後差距 ÷ 通車前誤差的名次）。"""
    def ratio(g, miss):
        return np.abs(g[base + 1:, :4].mean(0)) / max(miss, .25)
    gap, w, miss = synthetic(own, donor, base)
    fake = [synthetic(donor[i], np.delete(donor, i, 0), base) for i in range(len(donor))]
    rank = np.array([ratio(g, e) for g, _, e in fake])
    return {"gap": gap, "w": w, "miss": miss, "p": (1 + (rank >= ratio(gap, miss)).sum(0)) / (len(donor) + 1)}


def shifted(stations: np.ndarray, to: np.ndarray, turn: float) -> np.ndarray:
    """整組車站繞中心轉 turn，再搬到 to；站跟站的距離不變。"""
    c, s = np.cos(turn), np.sin(turn)
    return (stations - stations.mean(0)) @ np.array([[c, -s], [s, c]]) + to


def bh(p: list[float]) -> list[float]:
    """Benjamini–Hochberg 校正後的 p。"""
    p = np.asarray(p, float)
    order = np.argsort(p)
    q = np.minimum.accumulate((p[order] * len(p) / np.arange(1, len(p) + 1))[::-1])[::-1]
    out = np.empty(len(p))
    out[order] = np.minimum(q, 1)
    return out.tolist()


# ---------- 一個事件 ----------
def study(e: dict, ring: tuple[int, int], y: np.ndarray, ok: np.ndarray, at: np.ndarray, x: np.ndarray, county: np.ndarray, town: np.ndarray, blocked: np.ndarray, skip: np.ndarray, rng) -> dict:
    """blocked＝太靠近任何新車站、不能當對照；skip＝通車前就已經有別的新車站，不算這次的附近村里。"""
    lo, hi = ring
    far = max(FAR, hi) if lo else FAR
    home = np.flatnonzero(e["home"] & ok)
    s, base = flat(np.array([q[1:] for q in e["stations"]], float)), e["base"]
    d = nearest(at[home], s)
    near, pool = home[(d <= hi) & (d > lo) & ~skip[home]], home[(d > far) & ~blocked[home]]
    v = x[:, base]
    if len(near) < 5:
        return {"near": near, "pool": pool, "fake": []}
    inv = np.linalg.inv(np.cov(v[ok].T))
    w = match_home(v, near, pool, inv, county)
    real, se = effect(y, near, pool, w, base), spread(y, near, pool, w, base, town)
    free = np.flatnonzero(ok & ~blocked)
    place = at[free]
    line = np.argsort(place[:, 0], kind="stable")  # 照東西向排好，只看左右 reach 以內的
    along = place[line, 0]
    cand, reach = [], np.sqrt(((s - s.mean(0)) ** 2).sum(1)).max() + far + 1
    for _ in range(TRY):
        to = at[rng.choice(free)]
        f = shifted(s, to, rng.uniform(0, 2 * np.pi))
        some = line[np.searchsorted(along, to[0] - reach):np.searchsorted(along, to[0] + reach, side="right")]
        box = np.sort(some[(np.abs(place[some] - to) < reach).all(1)])  # 只算附近的，省時間
        df = nearest(place[box], f)
        a = free[box[(df <= hi) & (df > lo)]]
        if len(near) / 2 <= len(a) <= len(near) * 2:
            out = np.ones(len(free), bool)
            out[box[df <= far]] = False
            cand.append((abs(v[a, 4].mean() - v[near, 4].mean()), len(cand), a, free[out & np.isin(county[free], county[a])]))
    fake, used = [], []
    for *_, a, b in sorted(cand, key=lambda q: q[:2]):
        if (u := match_home(v, a, b, inv, county)) is not None:
            fake.append(effect(y, a, b, u, base))
            used.append(a)
            if len(fake) == PLACEBO:
                break
    return {"near": near, "pool": pool, "w": w, "real": real, "se": se, "fake": np.array(fake), "gap": [float(np.exp(v[g, 4].mean())) for g in [near, np.concatenate(used)]] if used else None}


def band(fake: np.ndarray) -> np.ndarray:
    """搬站結果中間 95% 的範圍；沒有資料的年份是 NaN。"""
    out = np.full((2, *fake.shape[1:]), np.nan)
    has = ~np.isnan(fake).any(0)
    out[:, has] = np.percentile(fake[:, has], [2.5, 97.5], axis=0)
    return out


def centred(real: np.ndarray, fake: np.ndarray) -> np.ndarray:
    """假車站的平均不一定是 0；改成離假車站平均多遠再比一次 → p。"""
    m = fake.mean(0)
    return (1 + (np.abs(fake - m) >= np.abs(real - m)).sum(0)) / (len(fake) + 1)


def early(est: np.ndarray, lo: np.ndarray, hi: np.ndarray, base: int) -> list[int]:
    """通車前就落在假車站 95% 範圍外的欄；1 是有。"""
    return ((est[:base] < lo[:base]) | (est[:base] > hi[:base])).any(0).astype(int).tolist()


def verdict(real: np.ndarray, fake: np.ndarray, base: int) -> dict:
    """通車後平均（主要結果）與通車前最大偏離，各自跟搬站的結果比 → 每欄的 p。"""
    post, pre = slice(base + 1, None), slice(0, base)
    a, b = real[post].mean(0), fake[:, post].mean(1)
    c, d = np.nan_to_num(np.abs(real[pre])).max(0), np.nan_to_num(np.abs(fake[:, pre])).max(1)
    n = len(fake)
    return {"post": a, "p": (1 + (np.abs(b) >= np.abs(a)).sum(0)) / (n + 1), "pre": np.where(np.isnan(real[pre]).all(0), np.nan, (1 + (d >= c).sum(0)) / (n + 1)), "see": np.percentile(np.abs(b), 95, axis=0), "null": b}


def main() -> None:
    raw = bc.shapes()
    keys = sorted(raw)
    at = flat(np.array([centre(raw[k]) for k in keys]))
    size = np.array([abs(sum(shp.area2(r * [1, 1]) for r in raw[k])) / 2 * 111.32 * 110.85 * np.cos(np.radians(raw[k][0][0, 1])) for k in keys])
    y, ok = panel(keys)
    x = np.stack([np.column_stack([y[:, j, [0, 1, 3]], y[:, max(j, 1), 5], np.log(np.exp(y[:, j, 4] / 100) / size)]) for j in range(4)], 1)
    ok &= np.isfinite(x[:, 1:]).all((1, 2))
    names, county = np.unique([k[0] for k in keys], return_inverse=True)
    town = np.unique(["/".join(k[:2]) for k in keys], return_inverse=True)[1]
    conf = json.loads(STATIONS.read_text(encoding="utf-8"))
    pos = {g["name"]: flat(np.array([q[1:] for q in g["stations"]], float)) for g in conf["events"] + conf["other"]}
    dist = {n: nearest(at, s) for n, s in pos.items()}
    blocked = np.any([dist[e["name"]] <= FAR for e in conf["events"]] + [dist[o["name"]] <= NEAR_OTHER for o in conf["other"]], axis=0)
    got: dict = {}
    for e in conf["events"]:
        e["base"] = max(j for j, d in enumerate(VOTE_DAY) if d < e["open"])
        e["home"] = np.isin(names[county], e["counties"])
        before = [o["name"] for o in conf["events"] if o["open"] < e["open"]] + [o["name"] for o in conf["other"] if o["open"][-4:] <= e["open"][:4]]
        skip = np.any([dist[n] <= NEAR_OTHER for n in before] or [np.zeros(len(keys), bool)], axis=0)
        for r, ring in RADII.items():
            rng = np.random.default_rng([SEED, conf["events"].index(e), list(RADII).index(r)])
            got[e["id"], r] = study(e, ring, y, ok, at, x, county, town, blocked, skip, rng)
    out = {"years": YEARS, "radii": RADII, "field": FIELD, "k": K, "far": FAR, "placebo": PLACEBO, "phase0": {"villages": len(keys), "usable": int(ok.sum())}, "events": [], "source": conf["source"]}

    full = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))["nation"]

    def short(a, k=2):
        return [None if not np.isfinite(q) else round(float(q), k) for q in a]
    main_p: list = []
    for e in conf["events"]:
        base = e["base"]
        rec = {"id": e["id"], "open": e["open"], "base": base, "stations": len(e["stations"]), "r": {}}
        for r in RADII:
            g = got[e["id"], r]
            if len(g["near"]) < 5 or len(g["fake"]) < ENOUGH:
                rec["r"][r] = {"n": len(g["near"]), "few": len(g["fake"])}
                continue
            v = verdict(g["real"], g["fake"], base)
            lo, hi = band(g["fake"])
            adj = [[round(adjusted(y, g["near"], g["pool"], g["w"], base, t, c), 2) for c in range(4)] for t in range(base + 1, 4)]
            rec["r"][r] = {"n": len(g["near"]), "towns": sorted({"/".join(keys[i][:2]) for i in g["near"]}), "matched": int((g["w"] > 0).sum()), "pool": len(g["pool"]), "fakes": len(g["fake"]), "density": [round(q) for q in g["gap"]],
                           "est": [short(a) for a in g["real"].T], "se": [short(a) for a in g["se"].T], "lo": [short(a) for a in lo.T], "hi": [short(a) for a in hi.T],
                           "near": [short(a) for a in y[g["near"]].mean(0).T], "like": [short(a) for a in np.tensordot(g["w"], y[g["pool"]], 1).T],
                           "post": short(v["post"]), "p": short(v["p"], 4), "pre": short(v["pre"], 4), "see": short(v["see"]), "mid": short(centred(v["post"], v["null"]), 4), "early": early(g["real"], lo, hi, base), "adj": short(np.mean(adj, 0)), "null": [short(np.sort(v["null"][:, c])[::4]) for c in range(len(FIELD))]}
            if r == "1000":
                main_p += [(rec["r"][r], c, v["p"][c]) for c in range(4)]
        # 合成控制（1 公里）
        g = got[e["id"], "1000"]
        units = [t for t in np.unique(town[g["pool"]]) if (town[g["pool"]] == t).sum() >= 5]
        donor = np.array([y[g["pool"][town[g["pool"]] == t]].mean(0) for t in units])
        q = in_space(y[g["near"]].mean(0), donor, base)
        w = q["w"]
        label = {t: k for k, t in zip(("/".join(k[:2]) for k in keys), town)}
        rec["scm"] = {"gap": [short(a) for a in q["gap"].T[:4]], "miss": round(q["miss"], 2), "donors": len(donor), "p": short(q["p"], 3), "weight": [[label[units[i]], round(float(w[i]), 3)] for i in np.argsort(-w) if w[i] > .01]}
        out["events"].append(rec)
    for (rec, c, _), q in zip(main_p, bh([p for *_, p in main_p])):
        rec.setdefault("q", [None] * 4)[c] = round(q, 4)
    # 樣本夠的事件合在一起：依附近村里數加權，e＝離通車後第一次選舉差幾屆（−1 是基準）
    out["all"] = {}
    for r in RADII:
        part = [(e, got[e["id"], r]) for e in conf["events"] if len(got[e["id"], r]["near"]) >= 5 and len(got[e["id"], r]["fake"]) >= ENOUGH]
        n = min(len(g["fake"]) for _, g in part)
        size_ = np.array([len(g["near"]) for _, g in part], float)

        def pool_(xs):   # xs：每個事件 年 × 欄 → 相對時間 −3…1 × 欄
            res = np.full((5, len(FIELD)), np.nan)
            for k in range(-3, 2):
                have = [(s, z[e["base"] + 1 + k]) for s, z, (e, _) in zip(size_, xs, part) if 0 <= e["base"] + 1 + k < 4]
                res[k + 3] = np.average([z for _, z in have], axis=0, weights=[s for s, _ in have]) if have else np.nan
            return res
        real, fake = pool_([g["real"] for _, g in part]), np.array([pool_([g["fake"][i] for _, g in part]) for i in range(n)])
        lo, hi = band(fake)
        p = (1 + (np.abs(fake[:, 3]) >= np.abs(real[3])).sum(0)) / (n + 1)
        out["all"][r] = {"events": [e["id"] for e, _ in part], "n": int(size_.sum()), "est": [short(a) for a in real.T], "lo": [short(a) for a in lo.T], "hi": [short(a) for a in hi.T], "p": short(p, 4), "see": short(np.percentile(np.abs(fake[:, 3]), 95, axis=0)), "mid": short(centred(real[3], fake[:, 3]), 4), "early": early(real, lo, hi, 2), "fakes": n, "null": [short(np.sort(fake[:, 3, c])[::4]) for c in range(len(FIELD))]}
    used = {t for e in out["events"] for g in e["r"].values() for t in g.get("towns", [])} | {t for e in out["events"] for t, _ in e["scm"]["weight"]}
    out["town"] = {t: full[t]["n"] for t in sorted(used)}
    OUT.write_text("window.CAUSAL=" + json.dumps(out, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + ";\n", encoding="utf-8", newline="\n")
    print(f"{OUT.name} {OUT.stat().st_size:,} 位元組；可用村里 {ok.sum():,} / {len(keys):,}")


if __name__ == "__main__":
    main()
