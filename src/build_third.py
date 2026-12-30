"""小黨與 5% 門檻頁 → site/third-party-data.js 與 data/processed/threshold_waste.csv。用法：python src/build_third.py（約 20 秒；要先跑 cartogram.py、build_seats.py）

資料是 2008–2024 年五屆立委的政黨票（site/download/party_list_town.csv）、區域立委得票、2008 年起的席次（site/seats-data.js）。
  沒過門檻的票  全國得票率不到 5% 的政黨，全部政黨票加起來。用官方席次驗算：最大餘數法分 34 席要跟每一屆公告的一樣，不然就停。
  補助款門檻    當時的規定：2008、2012 年 5%，2015 年修法降到 3.5%，2017 年《政黨法》降到 3%。
  派人參選      一個黨有沒有在某個選區提名區域立委，跟它在那裡的政黨票有沒有關係。
                小黨會挑本來就支持它的地方派人，直接比會高估，所以比「同一個黨前後兩屆的變化」，而且只跟同縣市的其他鄉鎮比：
                  Δ政黨票得票率（鄉鎮）= b × Δ有沒有提名 + 縣市    依鄉鎮的政黨票數加權，標準誤以選區為一群
                鄉鎮被切成幾個選區時，「有沒有提名」用選票的比例算，是 0 到 1。
                同縣市裡有的選區變、有的沒變的縣市不到 5 個，就不算。
                p 是把「哪個選區變了」在同縣市裡重新隨便排 2,000 次，差距比真的還大的比例。
                安慰劑：用下一次的提名變化去對「上一段」的得票變化，應該是 0。上一段自己的提名變化也放進去，
                      不然這次有派、下次沒派的地方，上一段的上升就是派人的效果，會變成負的。
"""
import csv
import json
from collections import defaultdict

import numpy as np
import pandas as pd

from build_personal import DPP, KMT
from build_personal import YEARS as LEG
from build_turf import group
from datasets import DIST
from paths import PROCESSED, RAW, ROOT
from prepare_ref import to_current
from prepare_town import norm, town_key

OUT = ROOT / "site" / "third-party-data.js"
Y = sorted(LEG)
ALIAS = {"台灣綠黨": "綠黨", "綠黨社會民主黨聯盟": "綠黨"}  # 2016 年跟社民黨聯名；2024 年登記的名字是台灣綠黨
TRACK = ["新黨", "台灣團結聯盟", "親民黨", "綠黨", "時代力量", "台灣基進", "台灣民眾黨", "小民參政歐巴桑聯盟"]
SUBSIDY = {2008: 5, 2012: 5, 2016: 3.5, 2020: 3, 2024: 3}
LIST, BAR, MIN_COUNTY, SHUFFLE = 34, 5, 5, 2000


def allot(votes: dict, bar: float = BAR, n: int = LIST) -> dict:
    """最大餘數法。門檻用全部政黨票算，席次只用過門檻的票分。"""
    total = sum(votes.values())
    ok = {k: v for k, v in votes.items() if v / total * 100 >= bar}
    s = sum(ok.values())
    q = {k: v * n / s for k, v in ok.items()}
    seat = {k: int(x) for k, x in q.items()}
    for k in sorted(q, key=lambda k: -(q[k] - seat[k]))[:n - sum(seat.values())]:
        seat[k] += 1
    return {k: x for k, x in seat.items() if x}


def key(county: str, town: str) -> tuple[str, str]:
    c = to_current(norm(county))
    return c, town_key(c, norm(town))


def nominations():
    """{(年, 鄉鎮, 黨): 有提名的選區占這個鄉鎮選票的比例}、{(年, 鄉鎮): 票最多的選區}"""
    names = json.loads((RAW / "legislator" / "county_names.json").read_text(encoding="utf-8"))
    nom, area_of = defaultdict(float), {}
    for y, day in LEG.items():
        folder, parts = RAW / "legislator" / f"L1_{day}", defaultdict(list)
        for (code, area), (units, v, who) in group(folder, sorted({f.stem[10:] for f in folder.glob("tickets_D_*.json")})).items():
            c, total = names[f"L1_{day}"][code], sum(v.values())
            here = {ALIAS.get(r["party_name"], r["party_name"]) for r in who.values()}
            for i, u in enumerate(units):
                parts[key(c, u)].append((total[i], here, (norm(c), area)))
        for k, rs in parts.items():
            s = sum(r[0] for r in rs)
            area_of[y, k] = max(rs, key=lambda r: r[0])[2]
            for n, here, _ in rs:
                for p in here:
                    nom[y, k, p] += n / s
    return nom, area_of


def fit(d: pd.DataFrame, shuffle: int = 0) -> dict | None:
    """d：dy、dx、w、c（縣市，合併多組時含組別）、a（選區）→ 係數、95% 區間、有變化的縣市數"""
    if d.groupby("c").dx.agg(lambda s: s.max() - s.min() > .5).sum() < MIN_COUNTY:
        return None
    ci = d.c.factorize()[0]
    w = d.w.to_numpy(float)
    wc = np.bincount(ci, w)
    dm = lambda s: s - (np.bincount(ci, s * w) / wc)[ci]  # noqa: E731
    y, x = dm(d.dy.to_numpy(float)), dm(d.dx.to_numpy(float))
    if "z" in d:  # 控制同一段的提名變化
        z = dm(d.z.to_numpy(float))
        y, x = (v - (w * v * z).sum() / (w * z * z).sum() * z for v in (y, x))
    sx = (w * x * x).sum()
    b = (w * x * y).sum() / sx
    e = np.bincount(d.a.factorize()[0], w * x * (y - b * x))
    se = (e @ e * len(e) / (len(e) - 1)) ** .5 / sx
    out = {"b": round(float(b), 2), "lo": round(float(b - 1.99 * se), 2), "hi": round(float(b + 1.99 * se), 2), "n": len(d), "counties": int(d.groupby("c").dx.agg(lambda s: s.max() - s.min() > .5).sum())}
    if shuffle:
        rng, far = np.random.default_rng(100), 0
        area = d.groupby("a").agg(x=("dx", "mean"), c=("c", "first"))
        blocks = [np.flatnonzero(area.c == c) for c in area.c.unique()]
        at, xs = area.index.get_indexer(d.a), area.x.to_numpy()
        for _ in range(shuffle):
            z = xs.copy()
            for i in blocks:
                z[i] = xs[rng.permutation(i)]
            q = dm(z[at])
            far += abs((w * q * y).sum() / (w * q * q).sum()) >= abs(b)
        out["p"] = round(float((far + 1) / (shuffle + 1)), 4)
    return out


def lift(share: dict, total: dict, nom: dict, area_of: dict, keys: list) -> dict:
    def change(p, a, b, na=None, nb=None):
        na, nb = na or a, nb or b
        return pd.DataFrame([(share[b, k].get(p, 0) - share[a, k].get(p, 0), nom[nb, k, p] - nom[na, k, p], total[b, k], k[0], area_of[nb, k]) for k in keys], columns=["dy", "dx", "w", "c", "a"])

    ran = {(y, p) for (y, _, p) in list(nom)}
    listed = {(y, p) for y in Y for p in {p for k in keys for p in share[y, k]}}
    rows, pool, fake = [], [], []
    for p in TRACK:
        for i, (a, b) in enumerate(zip(Y, Y[1:])):
            if not ({(a, p), (b, p)} <= listed and {(a, p), (b, p)} & ran):
                continue
            d = change(p, a, b)
            count = [len({area_of[y, k] for k in keys if nom[y, k, p] > .5}) for y in (a, b)]
            r = fit(d, SHUFFLE)
            rows.append({"p": p, "a": a, "b": b, "nom": count, "fit": r})
            if r:
                pool.append(d.assign(c=[f"{p}{a}{c}" for c in d.c]))
            if i and (Y[i - 1], p) in listed:
                z = change(p, Y[i - 1], a, a, b).assign(z=change(p, Y[i - 1], a).dx)
                if fit(z):
                    fake.append(z.assign(c=[f"{p}{a}{c}" for c in z.c]))
    level = pd.DataFrame([(share[2024, k].get("小民參政歐巴桑聯盟", 0), nom[2024, k, "小民參政歐巴桑聯盟"], total[2024, k], k[0], area_of[2024, k]) for k in keys], columns=["dy", "dx", "w", "c", "a"])
    return {"rows": rows, "pool": fit(pd.concat(pool, ignore_index=True)), "groups": len(pool), "fake": fit(pd.concat(fake, ignore_index=True)), "fakes": len(fake), "level": fit(level, SHUFFLE)}


def related(waste: dict, keys: list) -> dict:
    """鄉鎮的沒過門檻比例跟人口條件的等級相關；區間把縣市整個一起重抽。人口是最近一年的，不是當年的。"""
    d = pd.read_csv(ROOT / "site" / "download" / "demographics_town.csv", encoding="utf-8-sig")
    d.index = [key(c, t) for c, t in zip(d["縣市"], d["鄉鎮市區"])]
    d = d.reindex(keys)
    cols = {"edu": "大專以上占比", "age": "年齡中位數", "young": "20–39 歲占比", "native": "原住民占比"}
    if d[list(cols.values())].isna().any().any():
        raise SystemExit("有鄉鎮對不到人口條件")
    county = np.array([k[0] for k in keys])
    blocks, rng, out = [np.flatnonzero(county == c) for c in sorted(set(county))], np.random.default_rng(100), {}
    picks = [np.concatenate([blocks[i] for i in rng.integers(0, len(blocks), len(blocks))]) for _ in range(1000)]
    for y in Y:
        v = np.array([waste[y, k] for k in keys])
        out[y] = {}
        for n, c in cols.items():
            x = d[c].to_numpy()
            rho = lambda i: np.corrcoef(pd.Series(v[i]).rank(), pd.Series(x[i]).rank())[0, 1]  # noqa: E731
            out[y][n] = [round(float(z), 2) for z in (rho(np.arange(len(v))), *np.percentile([rho(i) for i in picks], [2.5, 97.5]))]
    return out


def main() -> None:
    geo = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))
    g = geo["nation"]
    names = sorted(g)
    keys = [tuple(k.split("/")) for k in names]
    p = pd.read_csv(ROOT / "site" / "download" / "party_list_town.csv", encoding="utf-8-sig")
    p["y"], p["黨"] = p["投票日"].str[:4].astype(int), p["政黨"].replace(ALIAS)
    p["k"] = [key(a, b) for a, b in zip(p["縣市"], p["鄉鎮市區"])]
    if set(p.k) != set(keys):
        raise SystemExit(f"鄉鎮對不上：{sorted(set(p.k) ^ set(keys))[:5]}")
    votes = {(y, k): dict(zip(d["黨"], d["得票"])) for (y, k), d in p.groupby(["y", "k", "黨"], as_index=False)["得票"].sum().groupby(["y", "k"])}
    total = {k: sum(v.values()) for k, v in votes.items()}
    share = {k: {q: x / total[k] * 100 for q, x in v.items()} for k, v in votes.items()}

    old = json.loads((ROOT / "site" / "seats-data.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";"))
    label = [ALIAS.get(x[0], x[0]) for x in old["party"]]
    years, low = {}, {}
    for y in Y:
        o = old["years"][str(y)]
        nation = p[p.y == y].groupby("黨")["得票"].sum().to_dict()
        if allot(nation) != {label[i]: n for i, n in o["list"]}:
            raise SystemExit(f"{y} 年不分區算出來跟公告不同")
        if nation != (want := {label[i]: n for i, n in o["pv"]}):
            raise SystemExit(f"{y} 年政黨票加總跟全國不同：{set(nation.items()) ^ set(want.items())}")
        base = defaultdict(int)
        for i, n in o["ab"]:
            base[label[i]] += n
        for _, cs in o["d"]:
            base[label[max(cs, key=lambda c: c[1])[0]]] += 1
        if sum(base.values()) != 79:
            raise SystemExit(f"{y} 年區域加原住民不是 79 席")
        s = sum(nation.values())
        low[y] = {q for q, n in nation.items() if n / s * 100 < BAR}
        years[y] = {"pv": sorted(nation.items(), key=lambda t: -t[1]), "base": sorted(base.items(), key=lambda t: -t[1]), "bar": SUBSIDY[y]}
        print(y, f"沒過 {BAR}%：{sum(nation[q] for q in low[y]):,} 票 {sum(nation[q] for q in low[y]) / s:.2%}；{len(nation)} 個政黨；區域加原住民 {dict(base)}")
    lost = {(y, k): sum(n for q, n in votes[y, k].items() if q in low[y]) for y in Y for k in keys}
    waste = {k: lost[k] / total[k] * 100 for k in lost}
    nom, area_of = nominations()
    ran = defaultdict(set)
    for y, k, q in nom:
        ran[y, q].add(area_of[y, k])
    cands = pd.read_csv(ROOT / "site" / "download" / "legislator_candidates.csv", encoding="utf-8-sig")
    cands["y"], cands["黨"] = cands["投票日"].str[:4].astype(int), cands["政黨"].replace(ALIAS)
    count = cands.groupby(["y", "黨"]).size()
    ten = {}
    for y in Y:
        small = [int(count.get((y, q), 0)) for q, _ in years[y]["pv"] if q not in (KMT, DPP)]
        ten[y] = [len(small), sum(n == 10 for n in small), sum(n in (8, 9, 11, 12, 13) for n in small)]
    life = {q: [[y, dict(years[y]["pv"]).get(q), int(count.get((y, q), 0)), dict(years[y]["base"]).get(q, 0), allot(dict(years[y]["pv"])).get(q, 0)] for y in Y] for q in TRACK}
    up, rel = lift(share, total, nom, area_of, keys), related(waste, keys)
    for q, v in life.items():
        print(q, v)
    for r in up["rows"]:
        print(r)
    print({k: v for k, v in up.items() if k != "rows"}, ten, rel, sep="\n")
    with open(PROCESSED / "threshold_waste.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["年", "縣市", "鄉鎮市區", "政黨票", "投給沒過 5% 政黨的票", "占比", *(f"{q}得票率" for q in TRACK)])
        for y in Y:
            for n, k in zip(names, keys):
                w.writerow([y, k[0], g[n]["n"], total[y, k], lost[y, k], round(waste[y, k], 2), *(round(share[y, k][q], 2) if q in share[y, k] else "" for q in TRACK)])
    town = {y: [[total[y, k], lost[y, k], *(votes[y, k].get(q) for q in TRACK)] for k in keys] for y in Y}
    x = {"track": TRACK, "years": years, "life": life, "town": town, "towns": [[n, g[n]["n"]] for n in names], "shape": [g[n]["d"] for n in names], "vb": geo["vb"], "lift": up, "rel": rel, "ten": ten, "color": {q: c for (q, _, c) in old["party"] if q in TRACK or q in (KMT, DPP)}, "short": {q: s for (q, s, _) in old["party"]}}
    OUT.write_text("window.THIRD=" + json.dumps(x, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8", newline="\n")
    print(f"{OUT.name}：{OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
