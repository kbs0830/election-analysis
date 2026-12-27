"""2024 每個投開票所 → site/stations-data.js（整頁的統計）與 site/station/<縣市代碼>.js（選了縣市才載入）。用法：python src/build_station.py

核對：每個村里、每個鄉鎮的投開票所加起來要跟既有的檔一票不差（得票、有效、無效、投票數、選舉人數），總統與政黨票都要，不符就停。
差異拆解：得票率的加權變異（權重＝有效票）拆成縣市之間、鄉鎮之間、村里之間、同一個里的投開票所之間，四層相加剛好等於總和。
        同里的差異有一部分只是抽籤般的偶然：假設同里每個人投給誰的機率都一樣，平均也會有這麼多，另外列出來。
里內差異：兩個投開票所之間，每 100 票要換幾票，三組候選人的比例才會一樣；只比有效票 300 以上的，另外檢定是不是偶然（卡方，BH 校正）。
無效票：每個所的無效票數用 beta-binomial 估正常範圍。預期值用同鄉鎮其他投開票所（不含自己）往全國平均收縮；兩個參數用最大概似挑。
末位數：每組候選人在每個所的得票，100 票以上的看個位數是不是 0–9 一樣多；再對每個鄉鎮各做一次，看光靠運氣會有幾個不及格。
"""
import json
import math
from collections import Counter, defaultdict

import numpy as np

from cec_rows import rows_of
from datasets import DIST
from fetch_station import STATION
from fetch_village_map import DATE
from paths import RAW, ROOT
from prepare_town import norm, town_key
from prepare_village import code_to_county, first
from slices import COUNTY_CODE

OUT, FOLDER = ROOT / "site" / "stations-data.js", ROOT / "site" / "station"
FIELDS = ("valid_ticket", "invalid_ticket", "vote_ticket", "votable_population")
MIN_VALID = 300  # 里內比較至少要有幾張有效票
LEAD = ("民主進步黨", "中國國民黨", "台灣民眾黨")


def chi2_sf(x: float, df: int) -> float:
    """卡方分布右尾，整數自由度的精確式。"""
    h = x / 2
    if df % 2 == 0:
        term, s = 1.0, 1.0
        for i in range(1, df // 2):
            term *= h / i
            s += term
        return min(1.0, math.exp(-h) * s)
    s, term = math.erfc(math.sqrt(h)), math.exp(-h) * math.sqrt(h) / math.gamma(1.5)
    for i in range((df - 1) // 2):
        s += term
        term *= h / (i + 1.5)
    return min(1.0, s)


def chi2_table(t: np.ndarray) -> float:
    """列聯表的卡方檢定 p 值（整欄或整列是 0 的先拿掉）。"""
    t = t[t.sum(1) > 0][:, t.sum(0) > 0]
    if min(t.shape) < 2:
        return 1.0
    e = np.outer(t.sum(1), t.sum(0)) / t.sum()
    return chi2_sf(float(((t - e) ** 2 / e).sum()), (t.shape[0] - 1) * (t.shape[1] - 1))


def bh(p: np.ndarray, q: float = .05) -> np.ndarray:
    """Benjamini–Hochberg：哪些在 q 之下仍然成立。"""
    o = np.argsort(p)
    ok = np.nonzero(p[o] <= q * np.arange(1, len(p) + 1) / len(p))[0]
    out = np.zeros(len(p), bool)
    if len(ok):
        out[o[:ok[-1] + 1]] = True
    return out


def lgamma(x) -> np.ndarray:
    """ln Γ(x)，x > 0，整個陣列一起算：先往上推到 10 以上，再用 Stirling 級數（跟 math.lgamma 比，相對誤差在 1e-14 上下）。"""
    x = np.asarray(x, float)
    small = x < 10
    up = np.where(small, x, 1.0)
    prod = np.ones_like(up)
    for i in range(10):
        prod = prod * (up + i)
    z = np.where(small, x + 10, x)
    r = 1 / (z * z)
    tail = (1 / 12 - r * (1 / 360 - r * (1 / 1260 - r * (1 / 1680 - r * (1 / 1188 - r * (691 / 360360 - r / 156)))))) / z
    return (z - .5) * np.log(z) - z + .5 * math.log(2 * math.pi) + tail - np.where(small, np.log(prod), 0)


def choose(k, n) -> np.ndarray:
    """ln C(n, k)"""
    return lgamma(n + 1) - lgamma(k + 1) - lgamma(n - k + 1)


def bb_log(k, n, mu, s) -> np.ndarray:
    """beta-binomial 的對數機率；s＝a+b，越大越接近一般的二項分布。"""
    return choose(k, n) + bb_part(k, n, mu, s)


def bb_part(k, n, mu, s) -> np.ndarray:
    """bb_log 裡跟 mu、s 有關的部分；找最大值時 ln C(n, k) 是常數，不用一直重算。s＝inf 就是一般的二項分布。"""
    if math.isinf(s):
        return k * np.log(mu) + (n - k) * np.log1p(-mu)
    a, b = mu * s, (1 - mu) * s
    return lgamma(k + a) + lgamma(n - k + b) - lgamma(n + s) + lgamma(s) - lgamma(a) - lgamma(b)


def bb_tails(k: np.ndarray, n: np.ndarray, mu: np.ndarray, s: float) -> np.ndarray:
    """每個所一列：[P(X ≤ k), P(X ≥ k)]。把每個所的 0…k 接成一長條一起算，再照所加總。"""
    k, n, mu = np.atleast_1d(k), np.atleast_1d(n), np.atleast_1d(mu)
    out = []
    for at in np.array_split(np.arange(len(k)), max(1, len(k) // 2000)):  # 分段，省記憶體
        size = k[at] + 1
        first = np.r_[0, np.cumsum(size)[:-1]]
        j = np.arange(size.sum()) - np.repeat(first, size)
        p = np.exp(bb_log(j, np.repeat(n[at], size), np.repeat(mu[at], size), s))
        whole = np.add.reduceat(p, first)
        out.append(np.column_stack([np.minimum(1, whole), np.clip(1 - (whole - p[first + k[at]]), 0, 1)]))
    return np.concatenate(out)


def layers(share: np.ndarray, w: np.ndarray, keys: list[np.ndarray]) -> list[float]:
    """加權平方和逐層拆開；keys 由大到小（縣市、鄉鎮、村里），最後一層是同里的投開票所之間。"""
    total = np.average(share, weights=w)
    prev, out = np.full(len(share), total), []
    for k in keys:
        m = (np.bincount(k, share * w) / np.bincount(k, w))[k]
        out.append(float((w * (m - prev) ** 2).sum()))
        prev = m
    return [*out, float((w * (share - prev) ** 2).sum())]


def chance(share: np.ndarray, w: np.ndarray, village: np.ndarray) -> float:
    """同里每個人機率都一樣時，最後一層平方和的期望值：每個里 p(1−p) ×（所數 − 1）。"""
    n = np.bincount(village)
    p = np.bincount(village, share * w) / np.bincount(village, w)
    return float((p * (1 - p) * (n - 1)).sum())


def swap(a: np.ndarray, b: np.ndarray) -> float:
    """每 100 票要換幾票，兩邊的比例才會一樣。"""
    return float(np.abs(a / a.sum() - b / b.sum()).sum() * 50)


def read(kind: str) -> tuple[list[tuple[str, str]], dict]:
    """→ ([(候選人或政黨, 政黨)] 依號次, {(縣市碼, 鄉鎮碼, 里碼, 所號): [各號次得票…, 有效, 無效, 投票數, 選舉人數]})，跟村里檔與鄉鎮檔核對。"""
    names, out = {}, {}
    village_dir = RAW / ("village_pres" if kind == "P0" else "village_pv") / DATE
    for f in sorted((STATION / kind).glob("tickets_*.json")):
        code = f.stem.removeprefix("tickets_")

        def load(folder, code=code) -> tuple[dict, dict]:
            v, p = defaultdict(dict), {}
            for r in rows_of(folder / f"tickets_{code}.json"):
                if (r.get("is_vice") or "").strip() == "Y":
                    continue
                names[r["cand_no"]] = (r.get("cand_name") or r["party_name"], r["party_name"])
                key = r["dept_code"], r["li_code"], r["tbox_no"]
                if r["cand_no"] in v[key] and v[key][r["cand_no"]] != r["ticket_num"]:
                    raise SystemExit(f"{folder.name} {code} {key}：同一組有兩個票數")
                v[key][r["cand_no"]] = r["ticket_num"]
            for r in rows_of(folder / f"profiles_{code}.json"):
                p[r["dept_code"], r["li_code"], r["tbox_no"]] = [r[x] for x in FIELDS]
            if set(v) != set(p):
                raise SystemExit(f"{folder.name} {code}：得票檔跟概況檔的投開票所不一樣")
            return v, p

        v, p = load(STATION / kind)
        big, prof = load(village_dir)
        nos = sorted({n for x in big.values() for n in x})
        add: dict = {}
        for (d, li, box), x in v.items():
            row = [x.get(n, 0) for n in nos] + p[d, li, box]
            if sum(row[:-4]) != row[-4] or row[-4] + row[-3] != row[-2] or row[-2] > row[-1]:
                raise SystemExit(f"{kind} {code} {d} {li} {box}：票數自己對不起來 {row}")
            out[code, d, li, box] = row
            add[d, li] = [a + b for a, b in zip(add.get((d, li), [0] * len(row)), row)]
        want = {(d, li): [x.get(n, 0) for n in nos] + prof[d, li, b] for (d, li, b), x in big.items()}
        if bad := {k: (add.get(k), want.get(k)) for k in set(add) | set(want) if add.get(k) != want.get(k)}:
            raise SystemExit(f"{kind} {code}：{len(bad)} 個村里跟投開票所加總不同，例 {list(bad.items())[:2]}")
    return [names[n] for n in sorted(names)], out


def towns_match(kind: str, st: dict) -> int:
    """跟鄉鎮檔核對，回傳核對了幾個鄉鎮。"""
    folder = RAW / ("town" if kind == "P0" else "legislator") / f"{kind}_{DATE}"
    mine: dict = {}
    for (c, d, _, _), row in st.items():
        mine[c, d] = [a + b for a, b in zip(mine.get((c, d), [0] * len(row)), row)]
    done = 0
    for f in sorted(folder.glob("tickets_*.json")):
        code = f.stem.removeprefix("tickets_").removeprefix("D_")
        if f.stem.startswith(("tickets_C_", "tickets_N_")):
            continue
        got: dict = defaultdict(dict)
        for r in rows_of(f):
            if (r.get("is_vice") or "").strip() != "Y" and r["dept_code"] != "000":
                got[r["dept_code"]][r["cand_no"]] = r["ticket_num"]
        for d, x in got.items():
            if [x[n] for n in sorted(x)] != mine[code, d][:len(x)]:
                raise SystemExit(f"{kind} {code} {d}：鄉鎮票數跟投開票所加總不同")
            done += 1
    return done


def invalid(k: np.ndarray, n: np.ndarray, town: np.ndarray) -> dict:
    """無效票的正常範圍。回傳預期率、參數、上下尾 p 值、顯著的多與少，另附只用全國平均與一般二項分布會標出幾個。"""
    mu = k.sum() / n.sum()
    K, N = np.bincount(town, k)[town] - k, np.bincount(town, n)[town] - n
    best, fixed = (-np.inf, 0.0, 0.0), float(choose(k, n).sum())
    for m in (300, 1000, 3000, 10000):  # 收縮強度：相當於先放幾張全國平均的票
        rate = (K + m * mu) / (N + m)
        lo, hi = math.log(30), math.log(30000)
        f = lambda t, rate=rate: fixed + float(bb_part(k, n, rate, math.exp(t)).sum())
        for _ in range(18):  # 黃金分割找分散程度
            a, b = hi - (hi - lo) * .618, lo + (hi - lo) * .618
            lo, hi = (lo, b) if f(a) > f(b) else (a, hi)
        t = (lo + hi) / 2
        best = max(best, (f(t), m, math.exp(t)))
    _, m, s = best
    rate = (K + m * mu) / (N + m)

    def flag(r: np.ndarray, s: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        t = bb_tails(k, n, r, s)
        p = np.minimum(1, 2 * t.min(1))
        ok = bh(p)
        return p, ok & (t[:, 1] < t[:, 0]), ok & (t[:, 0] < t[:, 1])

    p, high, low = flag(rate, s)
    plain = flag(np.full(len(k), mu), math.inf)
    return {"mu": mu, "m": m, "s": s, "rate": rate, "p": p, "high": high, "low": low, "nominal": int((p < .05).sum()), "plain": int((plain[1] | plain[2]).sum())}


def digits(votes: np.ndarray, town: np.ndarray) -> dict:
    """votes：每列一個所、每欄一組候選人。"""
    use = votes >= 100
    last = [np.bincount(votes[use[:, j], j] % 10, minlength=10).tolist() for j in range(votes.shape[1])]
    head = [np.bincount([int(str(v)[0]) for v in votes[votes[:, j] > 0, j]], minlength=10)[1:].tolist() for j in range(votes.shape[1])]
    flat = lambda c: chi2_sf(float(((np.array(c) - sum(c) / 10) ** 2 / (sum(c) / 10)).sum()), 9)
    t2 = np.repeat(town[:, None], votes.shape[1], 1)[use]
    d = votes[use] % 10
    p = np.array([flat(np.bincount(d[t2 == t], minlength=10)) for t in np.unique(t2) if (t2 == t).sum() >= 50])
    return {"last": last, "p": [flat(c) for c in last], "head": head, "tests": len(p), "nominal": int((p < .05).sum()), "bh": int(bh(p).sum())}


def main() -> None:
    cands, P = read("P0")
    lists, L = read("L4")
    if set(P) != set(L):
        raise SystemExit(f"總統票與政黨票的投開票所不同：{len(set(P) ^ set(L))}")
    print("投開票所", len(P), "村里", len({k[:3] for k in P}), "鄉鎮核對", towns_match("P0", P), towns_match("L4", L))
    c2n = code_to_county(DATE)
    town_name, li_name = {}, {}
    for code in c2n:
        for r in first(RAW / "village" / "hist_2022-11-26" / f"profiles_{code}.json"):
            town_name[code, r["dept_code"]] = norm(r["area_name"])
        for r in rows_of(RAW / "village_pres" / DATE / f"tickets_{code}.json"):
            li_name[code, r["dept_code"], r["li_code"]] = norm(r["area_name"]).replace("売", "壳")
    g = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))
    order = {k: i for i, k in enumerate(g["nation"])}
    keys = sorted(P)
    X = np.array([P[k] for k in keys])
    Y = np.array([L[k] for k in keys])
    at = {p: next(i for i, c in enumerate(cands) if c[1] == p) for p in LEAD}
    lat = {p: next(i for i, c in enumerate(lists) if c[1] == p) for p in LEAD}
    V, PV = X[:, [at[p] for p in LEAD]], Y[:, [lat[p] for p in LEAD]]
    valid, bad, cast, able = X[:, -4], X[:, -3], X[:, -2], X[:, -1]
    ids = lambda f: np.unique([f(k) for k in keys], return_inverse=True)[1]
    county, village = ids(lambda k: k[0]), ids(lambda k: "/".join(k[:3]))
    town = np.array([order[f"{c2n[k[0]]}/{town_key(c2n[k[0]], town_name[k[:2]])}"] for k in keys])

    var = {}
    ok = valid > 0
    for name, votes, w in (("P", V, valid), ("L", PV, Y[:, -4])):
        var[name] = []
        for j in range(3):
            s = votes[ok, j] / w[ok]
            _, vi = np.unique(village[ok], return_inverse=True)
            ls = layers(s, w[ok], [county[ok], town[ok], vi])
            var[name].append([round(x / sum(ls) * 100, 2) for x in ls] + [round(chance(s, w[ok], vi) / sum(ls) * 100, 2)])

    boxes = defaultdict(list)
    for i, v in enumerate(village):
        boxes[v].append(i)
    gap, test, pair = {}, {}, {}
    for v, b in boxes.items():
        big = [i for i in b if valid[i] >= MIN_VALID]
        if len(big) < 2:
            continue
        gap[v], *pair[v] = max((swap(V[i], V[j]), i, j) for n, i in enumerate(big) for j in big[n + 1:])
        test[v] = chi2_table(V[big])
    vs = list(gap)
    sure = dict(zip(vs, bh(np.array([test[v] for v in vs])).tolist()))
    nm = lambda i: li_name[keys[i][:3]]
    box = lambda i: int(keys[i][3])
    top = [[int(town[boxes[v][0]]), nm(boxes[v][0]), round(gap[v], 1), len(boxes[v]), *[[box(i), int(valid[i]), *map(int, V[i])] for i in pair[v]]] for v in sorted((v for v in vs if sure[v]), key=lambda v: -gap[v])[:50]]

    inv = {}
    for name, k, n in (("P", bad, cast), ("L", Y[:, -3], Y[:, -2])):
        use = n > 0
        r = invalid(k[use], n[use], town[use])
        idx = np.nonzero(use)[0]
        rows = lambda flag: [[int(town[i]), nm(i), box(i), int(n[i]), int(k[i]), round(float(r["rate"][j]) * 100, 2)] for j, i in sorted(((j, idx[j]) for j in np.nonzero(flag)[0]), key=lambda t: r["p"][t[0]])]
        hist = np.bincount(np.minimum((k[use] / n[use] * 400).astype(int), 20), minlength=21).tolist()  # 每 0.25 個百分點一格，5% 以上合併
        inv[name] = {"rate": round(r["mu"] * 100, 3), "m": r["m"], "s": round(r["s"]), "nominal": r["nominal"], "plain": r["plain"], "high": rows(r["high"]), "low": rows(r["low"]), "hist": hist, "n": int(use.sum())}
        print("無效票", name, {a: b for a, b in inv[name].items() if a not in ("high", "low", "hist")}, "多", len(inv[name]["high"]), "少", len(inv[name]["low"]), inv[name]["high"][:5])

    turn = cast / np.maximum(able, 1) * 100
    edges = [0, 100, 500, 800, 1000, 1200, 1400, 1600, 1800, 2000, 10 ** 6]
    size = [[a, b if b < 10 ** 6 else None, int(m.sum()), round(float(cast[m].sum() / able[m].sum() * 100), 2)] for a, b in zip(edges, edges[1:]) if (m := (able >= a) & (able < b)).any()]
    within = lambda x, k: x - (np.bincount(k, x) / np.bincount(k))[k]
    slope = {}
    for name, k in (("all", np.zeros(len(able), int)), ("town", town), ("village", village)):
        m = (able >= 300) & (able <= 1800)  # 太小的不穩定；1,800 人以上有一批投票率特別低的，會把整條線帶偏
        _, kk = np.unique(k[m], return_inverse=True)
        a, b = within(able[m] / 500, kk), within(turn[m], kk)
        beta = float((a * b).sum() / (a * a).sum())
        e = b - beta * a  # 標準誤按鄉鎮分群
        g_ = np.unique(town[m], return_inverse=True)[1]
        slope[name] = [round(beta, 2), round(float(np.sqrt((np.bincount(g_, a * e) ** 2).sum()) / (a * a).sum()), 2)]
    ext = np.argsort(-able)
    print("超過 2,000 人的投票率", sorted(np.round(turn[able > 2000], 1).tolist()), Counter(c2n[keys[i][0]] for i in np.nonzero(able > 2000)[0]))
    load = {"size": size, "slope": slope, "mean": round(float(able.mean())), "median": int(np.median(able)), "over": [int((able > x).sum()) for x in (1500, 1800, 2000)], "tiny": int((able < 100).sum()),
            "big": [[int(town[i]), nm(i), box(i), int(able[i]), round(float(turn[i]), 1)] for i in ext[:20]], "small": [[int(town[i]), nm(i), box(i), int(able[i]), round(float(turn[i]), 1)] for i in ext[::-1][:20]]}
    dig = digits(V, town)

    T = len(order)
    per = []
    for t in range(T):
        m = np.nonzero(town == t)[0]
        v = [x for x in np.unique(village[m]) if x in gap]
        per.append([len(m), len(np.unique(village[m])), round(float(np.median([gap[x] for x in v])), 1) if v else None, sum(sure[x] for x in v), len(v), round(float(bad[m].sum() / cast[m].sum() * 100), 2), round(float(able[m].mean())), int((able[m] > 1500).sum()), round(float(Y[m, -3].sum() / Y[m, -2].sum() * 100), 2)])
    out = {"vb": g["vb"], "shape": [x["d"] for x in g["nation"].values()], "towns": [[k, x["n"]] for k, x in g["nation"].items()], "cands": [cands[at[p]] for p in LEAD], "n": len(keys), "nv": len(boxes), "single": sum(len(b) == 1 for b in boxes.values()),
           "var": var, "gap": {"n": len(vs), "sure": sum(sure.values()), "median": round(float(np.median(list(gap.values()))), 1), "over10": sum(x >= 10 for x in gap.values()), "min": MIN_VALID}, "top": top, "inv": inv, "load": load, "dig": dig, "per": per, "code": COUNTY_CODE}
    dump = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))
    OUT.write_text("window.STATIONS=" + dump(out) + ";", encoding="utf-8", newline="\n")
    FOLDER.mkdir(exist_ok=True)
    for name, code in COUNTY_CODE.items():
        x: dict = {}
        for i, k in enumerate(keys):
            if c2n[k[0]] == name:  # 每個所：[所號, 選舉人數, 投票數, 無效票, 三組候選人（民進、國民、民眾）, 政黨票的投票數、無效票、三黨]
                x.setdefault(int(town[i]), {}).setdefault(nm(i), []).append([box(i), *map(int, (able[i], cast[i], bad[i], *V[i], Y[i, -2], Y[i, -3], *PV[i]))])
        (FOLDER / f"{code}.js").write_text(f"(window.STATION??={{}})[{dump(name)}]={dump(x)};", encoding="utf-8", newline="\n")
    print(OUT.stat().st_size // 1024, "KB；分縣市", sum(f.stat().st_size for f in FOLDER.glob("*.js")) // 1024, "KB")
    for k in ("var", "gap", "single", "nv"):
        print(k, out[k])
    print("負荷", {k: v for k, v in load.items() if k not in ("big", "small")}, load["big"][:3], load["small"][:3])
    print("末位", {k: v for k, v in dig.items()}, "\n里內差最多", *[[g and out["towns"][t[0]][0], *t[1:]] for t in top[:12]], sep="\n")
    print(Counter(len(b) for b in boxes.values()))


if __name__ == "__main__":
    main()
