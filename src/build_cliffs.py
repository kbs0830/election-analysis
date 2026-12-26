"""政治斷崖與自然分區（site/cliffs.html）的資料 → site/cliffs-data.js

斷崖：兩個相鄰村里（共用界線 50 公尺以上），歷次總統選舉同一邊一直高很多。強度＝各屆差距裡最小的那一次；有一屆方向相反就是 0。
分區：368 個鄉鎮只看選舉結果與相鄰關係，每次把最像的兩塊相鄰地區合併（REDCAP 的 full-order Ward），不輸入縣市名。
要先有 fetch_village_map.py、prepare_village_detail.py、fetch_demographics.py、cartogram.py 的輸出。用法：python src/build_cliffs.py（約 1 分鐘）
"""
import json
from collections import defaultdict

import numpy as np
import pandas as pd

import build_village_geo as village_geo
import geo
import shp
import slices
import village_history
from build_village_site import president
from cartogram import INSETS
from datasets import DIST
from paths import PROCESSED, ROOT
from prepare_demographics import COLLEGE, read, split_area
from prepare_town import norm
from spatial_econ import PARTIES, fdr

OUT = ROOT / "site" / "cliffs-data.js"
MIN_BORDER, MIN_VOTES, TOP = 50, 50, 200
YEARS = ("2012", "2016", "2020", "2024")
METRIC = {"three": (1, 2, 3), "four": (0, 1, 2, 3)}  # 用哪幾屆的藍綠差；另外有 mix＝2024 三黨
KS, KS_SHOW = range(2, 23), range(4, 23)
DIGIT = "0123456789abcdefghijklmnopqrstuvwxyz"
REGION = {"北部": "基隆市 台北市 新北市 桃園市 新竹市 新竹縣 宜蘭縣", "中部": "苗栗縣 台中市 彰化縣 南投縣 雲林縣", "南部": "嘉義市 嘉義縣 台南市 高雄市 屏東縣 澎湖縣", "東部": "花蓮縣 台東縣"}
NORTH = "基隆市 台北市 新北市 宜蘭縣 桃園市 新竹縣 新竹市 苗栗縣 台中市 彰化縣 南投縣 雲林縣 嘉義縣 嘉義市 台南市 高雄市 屏東縣".split()  # 由北到南，不含花東
ZONE = {c: z for z, cs in REGION.items() for c in cs.split()}


# ---------- 相鄰關係 ----------
def metres(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """經緯度兩點的距離（公尺，GRS80 橢球）；線段都很短，用當地的曲率半徑就夠。"""
    lat, e2, r = np.radians((a[..., 1] + b[..., 1]) / 2), 0.00669438, 6378137
    w, d = 1 - e2 * np.sin(lat) ** 2, np.radians(b - a)
    return np.hypot(d[..., 0] * r * np.cos(lat) / np.sqrt(w), d[..., 1] * r * (1 - e2) / w ** 1.5)


def shapes() -> dict[tuple[str, str, str], list[np.ndarray]]:
    d = pd.read_csv(PROCESSED / "village_detail.csv")
    d = d[d.cyc == "2026"]
    return village_geo.rename(village_geo.features(), set(zip(d.county, d.tkey, d.village)))


def borders(rings: list[list[np.ndarray]]) -> tuple[dict[tuple[int, int], list], dict[str, int]]:
    """共用的線段：兩邊走的方向相反、頂點完全相同。只碰到一個點的不會有共用線段。→ ({(i, j): [(a, b)…]}, 圖形檢查)"""
    own, twice, broken = {}, 0, 0
    for i, rs in enumerate(rings):
        for r in rs:
            broken += bool((r[0] != r[-1]).any() or shp.area2(r) == 0)
            pts = [tuple(p) for p in r.tolist()]
            for a, b in zip(pts, pts[1:]):
                if a != b:
                    twice += (a, b) in own
                    own[a, b] = i
    out = defaultdict(list)
    for (a, b), i in own.items():
        j = own.get((b, a))
        if j is not None and i < j:
            out[i, j].append((a, b))
    return dict(out), {"broken": broken, "twice": twice}


def pieces(n: int, pairs) -> np.ndarray:
    """每個點屬於哪一塊（連通分量），用塊裡最小的編號代表。"""
    up = list(range(n))

    def find(x: int) -> int:
        while up[x] != x:
            up[x] = up[up[x]]
            x = up[x]
        return x
    for i, j in pairs:
        a, b = find(int(i)), find(int(j))
        up[max(a, b)] = min(a, b)
    return np.array([find(i) for i in range(n)])


def chain(segs: list) -> list[np.ndarray]:
    """零散的線段接成線。"""
    nxt = {a: b for a, b in segs}
    heads = [a for a in nxt if a not in set(nxt.values())]
    out = []
    while nxt:
        a = heads.pop() if heads else min(nxt)
        line = [a]
        while a in nxt:
            a = nxt.pop(a)
            line.append(a)
        out.append(np.array(line))
    return out


# ---------- 村里的票與人 ----------
def votes(keys: list[tuple[str, str, str]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """→ (村里 × 年 × [民進黨, 國民黨, 其他] 得票率, 有效票, 界線可能調整過)。有效票不到 50、合併計票、對不到名字的是 nan。"""
    now: dict = {}
    for c, t, v in keys:
        now.setdefault((c, t), []).append(v)
    c24, p24 = president()
    cands, past, _ = village_history.load(now, [p for _, p in c24])
    cands["2024"], past["2024"] = c24, p24
    share, valid, moved = np.full((len(keys), 4, 3), np.nan), np.zeros((len(keys), 4)), np.zeros((len(keys), 4), bool)
    for y, year in enumerate(YEARS):
        two = [[p for _, p in cands[year]].index(p) for p in PARTIES]
        hit = {k: village_history.moved_borders(past[YEARS[y - 1]][k], past[year][k]) for k in now} if y else {}
        for i, (c, t, v) in enumerate(keys):
            x = past[year].get((c, t), {}).get(v)
            if x and x[-3] >= MIN_VOTES:
                a, b = (x[j] / x[-3] for j in two)
                share[i, y], valid[i, y] = (a, b, 1 - a - b), x[-3]
            moved[i, y] = v in hit.get((c, t), ())
    return share, valid, moved


def people(keys: list[tuple[str, str, str]]) -> np.ndarray:
    """→ 村里 × [65 歲以上 %, 大專以上 %, 所得中位數（千元）, 原住民 %, 人口]；對不到的是 nan。"""
    at = {(c, t, village_history.canon(v)): i for i, (c, t, v) in enumerate(keys)}
    out = np.full((len(keys), 5), np.nan)

    def put(rows: list[dict], area: str, name: str, col: int, value) -> None:
        for r in rows:
            i = at.get((*split_area(r[area]), village_history.canon(norm(r[name]))))
            if i is not None:
                out[i, col] = value(r)
    age = [r for r in read("age_11212.csv") if r["人口數"].isdigit() and int(r["人口數"])]
    old = [c for c in age[0] if "歲" in c and int(c.split("歲")[0]) >= 65]
    put(age, "區域別", "村里", 0, lambda r: sum(int(r[c]) for c in old) / int(r["人口數"]) * 100)
    put(age, "區域別", "村里", 4, lambda r: int(r["人口數"]))
    edu = [r for r in read("education_112.csv") if r["edu_age_15up_total"].isdigit() and int(r["edu_age_15up_total"])]
    put(edu, "site_id", "village", 1, lambda r: sum(int(r[c]) for c in r if COLLEGE.match(c)) / int(r["edu_age_15up_total"]) * 100)
    put([r for r in read("income_112.csv") if r["村里"] not in ("合計", "其他")], "縣市別", "村里", 2, lambda r: int(r["中位數"]) or np.nan)
    ind = [r for r in read("indigenous_11212.csv") if r["總計"].strip().isdigit() and int(r["總計"])]
    put(ind, "區域別", "村里名稱", 3, lambda r: sum(int(x) for c, x in r.items() if c.startswith("原住民人口數_")) / int(r["總計"]) * 100)
    return out


# ---------- 斷崖 ----------
def strength(d: np.ndarray) -> np.ndarray:
    """最後一軸是各屆的差：方向都一樣時取最小的差距，不然 0。"""
    return np.where((d > 0).all(-1) | (d < 0).all(-1), np.abs(d).min(-1), 0)


def chance(got: np.ndarray, u: np.ndarray, v: np.ndarray, x: np.ndarray, group: np.ndarray, how) -> np.ndarray:
    """條件置換檢定：兩側的縣市固定，村里在縣市裡任意重排，這條界線差這麼多的機率。
    重排後兩側就是「甲縣市隨便一個、乙縣市隨便一個」，所以直接把所有配對算完，得到精確的 p 值，不必抽樣。"""
    p = np.ones(len(got))
    a, b = np.minimum(group[u], group[v]), np.maximum(group[u], group[v])
    for i, j in sorted(set(zip(a.tolist(), b.tolist()))):
        here = np.flatnonzero((a == i) & (b == j))
        left, right = x[group == i], x[group == j]
        every = []
        for r, one in enumerate(left):
            every.append(how(one - (right[r + 1:] if i == j else right)))
        every = np.sort(np.concatenate(every))
        p[here] = 1 - np.searchsorted(every, got[here] - 1e-12) / len(every)
    return p


def mix(d: np.ndarray) -> np.ndarray:
    """三黨的差：每 100 人要換幾人投別黨，兩邊才會一樣（取比例）。"""
    return np.abs(d).sum(-1) / 2


# ---------- 分區 ----------
def regions(x: np.ndarray, pairs: list[tuple[int, int]]) -> dict[int, np.ndarray]:
    """相鄰才能合併，每次選合併後組內差異增加最少的一對（Ward）。→ {幾區: 每個鄉鎮的區號}，區號依組裡最小的編號排。"""
    n = len(x)
    size, mean, near = np.ones(n), x.astype(float).copy(), [set() for _ in range(n)]
    for i, j in pairs:
        near[i].add(j)
        near[j].add(i)
    label, live, out = np.arange(n), set(range(n)), {}

    def cost(i: int, j: int) -> float:
        return size[i] * size[j] / (size[i] + size[j]) * ((mean[i] - mean[j]) ** 2).sum()
    price = {(i, j): cost(i, j) for i in range(n) for j in near[i] if i < j}
    while price:
        i, j = min(price, key=lambda e: (price[e], e))
        mean[i] = (size[i] * mean[i] + size[j] * mean[j]) / (size[i] + size[j])
        size[i] += size[j]
        label[label == j] = i
        live.discard(j)
        for k in near[j]:
            near[k].discard(j)
            price.pop((min(j, k), max(j, k)), None)
            if k != i:
                near[k].add(i)
                near[i].add(k)
        near[i].discard(j)
        for k in near[i]:
            price[min(i, k), max(i, k)] = cost(i, k)
        if len(live) in KS:
            out[len(live)] = np.unique(label, return_inverse=True)[1]
    return out


def agree(a: np.ndarray, b: np.ndarray) -> tuple[float, float]:
    """兩種分法有多像：(調整蘭德指數 ARI, 正規化互資訊 NMI（算術平均）)"""
    n, t = len(a), np.zeros((a.max() + 1, b.max() + 1))
    np.add.at(t, (a, b), 1)
    pair = lambda x: float((x * (x - 1) / 2).sum())
    r, c = t.sum(1), t.sum(0)
    want = pair(r) * pair(c) / (n * (n - 1) / 2)
    ari = (pair(t) - want) / ((pair(r) + pair(c)) / 2 - want)
    h = lambda p: float(-(p[p > 0] / n * np.log(p[p > 0] / n)).sum())
    return ari, 2 * (h(r) + h(c) - h(t)) / (h(r) + h(c))


def explained(x: np.ndarray, g: np.ndarray) -> float:
    """分組之後，組跟組之間的差異占全部差異多少。"""
    total = ((x - x.mean(0)) ** 2).sum()
    return 1 - sum(((x[g == k] - x[g == k].mean(0)) ** 2).sum() for k in np.unique(g)) / total


def town_features(ids: list[tuple[str, str]]) -> dict[str, np.ndarray]:
    t = pd.read_csv(PROCESSED / "town_votes.csv")
    t = t[t.dataset == "P"]
    total = t.groupby(["date", "county", "tkey"]).votes.sum()
    green = t[t.party == "民主進步黨"].groupby(["date", "county", "tkey"]).votes.sum() / total
    last = t[t.date == t.date.max()]
    three = last.groupby(["county", "tkey", "party"]).votes.sum().unstack() / last.groupby(["county", "tkey"]).votes.sum().to_numpy()[:, None]
    r = pd.read_csv(PROCESSED / "ref_town.csv")
    r = r[r.date == "2018-11-24"]
    yes = (r.set_index(["case", "county", "tkey"]).agree / r.set_index(["case", "county", "tkey"]).valid)
    return {"long": green.unstack("date").loc[ids].to_numpy(), "mix": three.loc[ids, [*PARTIES, "台灣民眾黨"]].to_numpy(), "same": np.column_stack([yes[k].loc[ids] for k in (10, 14)])}


def paint(part: dict[int, np.ndarray], pairs: list[tuple[int, int]], colours: int = 8) -> dict[int, np.ndarray]:
    """每一區的顏色：相鄰的區不同色；區變多時，沒被切到的區顏色不變。"""
    out, before = {}, {}
    for k in sorted(part):
        g = part[k]
        near = defaultdict(set)
        for i, j in pairs:
            if g[i] != g[j]:
                near[g[i]].add(g[j])
                near[g[j]].add(g[i])
        size, now = np.bincount(g), {}
        for r in sorted(range(k), key=lambda r: (-size[r], r)):  # 大的先挑：切成兩塊時，大的那塊留著原來的顏色
            old = before.get(int(np.flatnonzero(g == r)[0]))
            free = [c for c in ([] if old is None else [old]) + list(range(colours)) if c not in {now.get(q) for q in near[r]}]
            if not free:
                raise SystemExit("顏色不夠分")
            now[r] = free[0]
        out[k] = np.array([now[r] for r in g])
        before = dict(enumerate(out[k].tolist()))
    return out


def divide(ids: list[tuple[str, str]], land: np.ndarray, pairs: list[tuple[int, int]]) -> dict:
    """三種選舉資料各分一次。文字一個字一個鄉鎮（36 進位的區號，- ＝離島不分）。"""
    home = np.array([ids[i][0] for i in land])
    county, zone = (np.unique(x, return_inverse=True)[1] for x in (home, [ZONE[c] for c in home]))
    west = np.flatnonzero(~np.isin(home, REGION["東部"].split()))
    here = {int(i): k for k, i in enumerate(west)}
    inner = [(here[a], here[b]) for a, b in pairs if a in here and b in here]
    text = lambda g: "".join(np.where(np.isin(np.arange(len(ids)), land), np.array(list(DIGIT))[np.r_[g, 0][np.minimum(np.searchsorted(land, np.arange(len(ids))), len(land))]], "-"))
    out = {}
    for name, x in town_features(ids).items():
        show = {"long": x.mean(1, keepdims=True), "mix": x, "same": x[:, 1:]}[name]  # 說明每一區用的數字：八屆平均、三黨、第 14 案同意率
        x = x[land]
        part = regions(x, pairs)
        for k, g in part.items():
            if (pieces(len(land), [(a, b) for a, b in pairs if g[a] == g[b]]) != np.array([np.flatnonzero(g == r)[0] for r in g])).any():
                raise SystemExit(f"{name} {k} 區：有一區不相連")
            order = np.argsort(np.lexsort((np.arange(k), -np.bincount(g))))  # 區號照大小排
            part[k] = order[g]
        colour = paint(part, pairs)
        move: dict = defaultdict(lambda: [0, defaultdict(int)])
        for k in KS_SHOW:
            g = part[k]
            main_of = {c: np.bincount(g[home == c]).argmax() for c in set(home)}
            for i in np.flatnonzero([g[i] != main_of[c] for i, c in enumerate(home)]):
                cs, n = np.unique(home[g == g[i]], return_counts=True)
                top = str(cs[n.argmax()])
                if top != home[i]:
                    move[int(land[i])][0] += 1
                    move[int(land[i])][1][top] += 1
        far = sorted(move.items(), key=lambda z: (-z[1][0], z[0]))[:20]
        halves = [[c, round(explained(x[west], np.isin(home[west], NORTH[:k + 1])), 3)] for k, c in enumerate(NORTH[:-1])]
        out[name] = {"x": [[round(float(z) * 1000) for z in s] for s in show], "label": {k: text(part[k]) for k in KS_SHOW}, "colour": {k: text(colour[k]) for k in KS_SHOW}, "stat": {k: [round(z, 3) for z in (*agree(part[k], county), explained(x, part[k]))] for k in KS_SHOW}, "zone": {k: round(agree(part[k], zone)[1], 3) for k in KS_SHOW},
                     "county": [int(county.max()) + 1, round(explained(x, county), 3)], "halves": halves, "best": round(explained(x[west], regions(x[west], inner)[2]), 3), "often": sum(n == len(KS_SHOW) for n, _ in move.values()), "move": [[i, n, max(cs, key=lambda c: (cs[c], c))] for i, (n, cs) in far]}
        print(name, out[name]["county"], {k: out[name]["stat"][k] for k in (4, 6, 10, 15, 22)}, halves, out[name]["best"], [["".join(ids[i]), n, c] for i, n, c in out[name]["move"]][:12])
    return out


def main() -> None:
    raw = shapes()
    keys = sorted(raw)
    rings = [raw[k] for k in keys]
    shared, bad = borders(rings)
    if any(bad.values()):
        raise SystemExit(f"村里界有問題：{bad}")
    long = {e: float(metres(np.array([a for a, _ in s]), np.array([b for _, b in s])).sum()) for e, s in shared.items()}
    edge = np.array(sorted(e for e, x in long.items() if x >= MIN_BORDER))
    u, v = edge.T
    part = pieces(len(keys), edge)
    main_id = np.bincount(part).argmax()
    ids = sorted({k[:2] for k in keys})
    share, valid, moved = votes(keys)
    who = people(keys)
    size = np.array([abs(sum(shp.area2(r * [1, 1]) for r in rs)) / 2 * (111.32 * 110.85) * np.cos(np.radians(rs[0][0, 1])) for rs in rings])
    margin = share[:, :, 0] - share[:, :, 1]
    group = np.unique([k[0] for k in keys], return_inverse=True)[1]
    phase0 = {"villages": len(keys), "touch": len(shared), "edges": len(edge), "main": int((part == main_id).sum()), "island": int((part != main_id).sum()), "parts": len(np.unique(part)) - 1, "km": round(sum(long.values()) / 1000)}
    print(phase0, "社經對不到", np.isnan(who).sum(0))

    gap = np.abs(who[u] - who[v])
    gap[:, 2] = np.abs(np.log(who[u, 2] / who[v, 2]))
    wide = np.nanquantile(gap[:, :3], 0.9, axis=0)

    def kind(e: int) -> int:
        """0 原住民比例差 20 點以上；1 年齡、學歷、所得至少一項的差距是所有相鄰村里的前 10%；2 都沒有；3 缺資料"""
        return 3 if np.isnan(gap[e, :4]).any() else 0 if gap[e, 3] >= 20 else 1 if (gap[e, :3] >= wide).any() else 2
    metric, used, line = {}, {}, {}
    for name in ("three", "four", "mix"):
        ys = METRIC.get(name, (3,))
        x, how = (share[:, 3], mix) if name == "mix" else (margin[:, ys], strength)
        fine = ~np.isnan(x).any(1) & ~moved[:, [y for y in ys if y > ys[0]]].any(1)
        ok, at = np.flatnonzero(fine[u] & fine[v]), np.cumsum(fine) - 1
        got = how(x[u[ok]] - x[v[ok]])
        p = chance(got, at[u[ok]], at[v[ok]], x[fine], group[fine], how)
        order = np.lexsort((ok, -got))[:TOP]
        rows = [[line.setdefault(int(ok[i]), len(line)), round(float(got[i]) * 1000), round(float(p[i]), 4)] for i in order]
        metric[name] = {"used": len(ok), "q": [round(float(q) * 100, 1) for q in np.quantile(got, [.5, .9, .99])], "same": round(float((got > 0).mean()), 3), "raw": int((p <= .05).sum()), "sure": int(fdr(p).sum()),
                        "min": round(float(p.min()), 5), "kind": np.bincount([kind(int(ok[i])) for i in order], minlength=4).tolist(), "list": rows}
        print(name, {k: x for k, x in metric[name].items() if k != "list"})
    outline = {}
    for code in slices.COUNTY_CODE.values():
        f = slices.read(village_geo.OUT / f"{code}.json")
        outline |= {(c, tk, n): r for c in [k for k, x in slices.COUNTY_CODE.items() if x == code] for tk, vs in f["towns"].items() for n, r in vs.items()}
    draw = lambda r: f"M{r[0]} {r[1]}l{' '.join(map(str, r[2:]))}"
    edges, villages, towns = [], [], {k: i for i, k in enumerate(ids)}
    for e in line:
        if {keys[u[e]][0], keys[v[e]][0]} & set(INSETS):
            raise SystemExit("金門、連江在全國圖上有移位，斷崖線要另外處理")
        path = ""
        for part_ in chain(shared[int(u[e]), int(v[e])]):
            q = np.round(geo.rdp(part_, 0.0002) * [geo.COS, -1] * village_geo.UNIT).astype(int)
            path += draw(np.vstack([q[:1], np.diff(q, axis=0)]).ravel().tolist())
        pair = []
        for k in (int(u[e]), int(v[e])):
            pair.append(used.setdefault(k, len(used)))
            if pair[-1] == len(villages):
                num = [round(float(z), d) if z == z else None for z, d in zip([*who[k], who[k, 4] / size[k]], (1, 1, 0, 1, 0, 0))]
                villages.append([towns[keys[k][:2]], keys[k][2], [None if np.isnan(z[0]) else [round(float(q) * 1000) for q in z] for z in share[k]], num, "".join(draw(r) + "z" for r in outline[keys[k]])])
        edges.append([*pair, round(long[int(u[e]), int(v[e])]), kind(e), path])

    # 鄉鎮：村里的共用界線加總；離島沒有陸地鄰居，不分區
    touch: dict = defaultdict(float)
    for (i, j), x in long.items():
        a, b = towns[keys[i][:2]], towns[keys[j][:2]]
        if a != b:
            touch[min(a, b), max(a, b)] += x
    pairs = sorted(e for e, x in touch.items() if x >= MIN_BORDER)
    home = pieces(len(ids), pairs)
    land = np.flatnonzero(home == np.bincount(home).argmax())
    pos = {int(i): k for k, i in enumerate(land)}
    pairs = [(pos[a], pos[b]) for a, b in pairs if a in pos and b in pos]
    nation = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))
    out = {"phase0": phase0, "wide": [round(float(wide[0]), 1), round(float(wide[1]), 1), round((float(np.exp(wide[2])) - 1) * 100)], "metric": metric, "villages": villages, "edges": edges,
           "vb": nation["vb"], "towns": [["/".join(k), nation["nation"]["/".join(k)]["n"], nation["nation"]["/".join(k)]["d"]] for k in ids], "regions": divide(ids, land, pairs)}
    OUT.write_text("window.CLIFFS=" + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8", newline="\n")
    print(f"{OUT.name} {OUT.stat().st_size:,} 位元組；{len(edges)} 條線、{len(villages)} 個村里")


if __name__ == "__main__":
    main()
