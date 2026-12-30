"""投票率頁 → site/turnout-data.js 與 data/processed/turnout_effect.csv。用法：python src/build_turnout.py（要先跑 build_village_site.py、build_station.py、build_referendum.py、cartogram.py）

一、投票率跟得票率：同一個地方前後兩屆的變化，再扣掉所在縣市（村里則是所在鄉鎮）那一屆的平均變化，剩下的才拿來比。
    斜率＝投票率多升 1 個百分點的地方，某黨得票率平均多變幾個百分點；用有效票加權。95% 區間：整個縣市一起重抽（同縣市的鄉鎮不獨立）。
    這是地方跟地方的比較，不能推到個人，也不是因果。
二、任兩次投票的投票率差：只放各次投票的選舉人數與投票數，頁面自己相減。
三、同一天的兩張票：領票數與無效票。選舉人數不一樣的（18 歲與 20 歲、居住條件）照實列出，標在頁面上。
"""
import csv
import json
from collections import Counter

import numpy as np
import pandas as pd

from build_flow import call
from datasets import DIST
from paths import PROCESSED, ROOT
from slices import COUNTY_CODE

OUT = ROOT / "site" / "turnout-data.js"
KMT, DPP = "中國國民黨", "民主進步黨"
DRAWS = 4000
LOCAL = ("2014", "2018", "2022", "2026")
DEMO = ("age65", "young", "college", "income_median", "move", "indigenous")
# 同一天的兩張票：[代號, 甲票, 乙票, 年齡是否相同]
SAME_DAY = [("2024", "P2024", "L2024", 1), ("2020", "P2020", "L2020", 1), ("2016", "P2016", "L2016", 1), ("2012", "P2012", "L2012", 1),
            ("2026r", "M2026", "R22", 0), ("2022r", "M2022", "R2022", 1), ("2018r", "M2018", "R7", 0), ("2008r", "P2008", "R5", 1), ("2008s", "L2008", "R3", 1), ("2004r", "P2004", "R2004", 1)]

REFS = ("R2004", "R3", "R5", "R7", "R17", "R2022", "R21", "R22")  # 同一天有好幾案的，頁面用號次最小的一案


def within(x, w, g) -> np.ndarray:
    """每個數減掉自己那一組的加權平均；減完之後每一組的加權和都是 0。"""
    x, w = np.asarray(x, float), np.asarray(w, float)
    _, i = np.unique(g, return_inverse=True)
    return x - (np.bincount(i, x * w) / np.bincount(i, w))[i]


def effect(dx, dy, w, group, cluster, seed: int = 86) -> dict:
    """組內斜率、整群重抽的 95% 區間、沒有扣掉組平均的斜率。dx＝投票率變化，dy＝得票率變化。"""
    dx, dy, w = (np.asarray(v, float) for v in (dx, dy, w))
    names, c = np.unique(cluster, return_inverse=True)
    draw = np.random.default_rng(seed).integers(0, len(names), (DRAWS, len(names)))

    def sums(x, y):
        return np.stack([np.bincount(c, v) for v in (w, w * x, w * y, w * x * x, w * x * y)])

    def slope(s):
        n, x, y, xx, xy = s
        return (xy - x * y / n) / (xx - x * x / n)

    own, raw = sums(within(dx, w, group), within(dy, w, group)), sums(dx, dy)
    b = slope(own[:, draw].sum(-1))
    lo, hi = np.percentile(b, [2.5, 97.5])
    return {"n": len(dx), "b": float(slope(own.sum(1))), "lo": float(lo), "hi": float(hi), "raw": float(slope(raw.sum(1)))}


def fifths(dx, dy, w) -> list[float]:
    """投票率變化最低與最高各五分之一的地方：[低組投票率變化, 低組得票率變化, 高組…, 高組…]，有效票加權。"""
    o, k = np.argsort(dx, kind="stable"), len(dx) // 5
    return [float(np.average(np.asarray(v)[i], weights=np.asarray(w)[i])) for i in (o[:k], o[-k:]) for v in (dx, dy)]


def towns(keys: list[str]) -> dict[str, dict]:
    """{投票代號: {e 選舉人數, b 投票數, i 無效票, k 國民黨, d 民進黨}}，順序同 keys；沒有投票或沒有推人的地方是 None。"""
    def col(d, c):
        s = d.set_index(d.county + "/" + d.tkey)[c]
        if not s.index.is_unique or not set(s.index) <= set(keys):
            raise SystemExit(f"鄉鎮重複或多出來：{list(s.index[s.index.duplicated()])[:3]} {sorted(set(s.index) - set(keys))[:3]}")
        return [None if pd.isna(v) else int(v) for v in s.reindex(keys)]

    t, v, leg, ref = (pd.read_csv(PROCESSED / f"{n}.csv") for n in ("town_turnout", "town_votes", "leg_turnout", "ref_town"))
    if not (t.ballots == t.valid + t.invalid).all() or not (t.ballots <= t.electors).all():
        raise SystemExit("投票數不等於有效票加無效票，或比選舉人多")
    out = {}

    def add(name, d):
        day = d.date.mode()[0]  # 延期投票的地方（2022 年嘉義市）另外記著，比「同一天」時不能算
        out[name] = {"date": day, "late": [keys.index(k) for k in (d.county + "/" + d.tkey)[d.date != day]], **{a: col(d, b) for a, b in (("e", "electors"), ("b", "ballots"), ("i", "invalid"))}}

    for y, g in t[t.dataset == "P"].groupby(t.date.str[:4]):
        add("P" + y, g)
    for y in LOCAL:
        add("M" + y, t[(t.dataset == "M") & (t.date.str[:4] == y)])
    for y, g in leg.groupby(leg.date.str[:4]):
        add("L" + y, g)
    ref["id"] = ["R" + (str(c) if d[:4] not in ("2004", "2022") else d[:4] if c == 1 else f"{d[:4]}-{c}") for c, d in zip(ref.case, ref.date)]
    for name, g in ref.groupby("id"):
        add(name, g)
    for name in [n for n in out if n[0] in "PM"]:
        d = v[(v.dataset == name[0]) & (v.date.str[:4] == name[1:])]
        for a, p in (("k", KMT), ("d", DPP)):
            out[name][a] = col(d[d.party == p].groupby(["county", "tkey"], as_index=False).votes.sum(), "votes")
    return out


def changes(a: dict, b: dict, party: str) -> tuple[np.ndarray, ...]:
    """(哪些地方, 投票率變化, 得票率變化, 後一屆有效票)；兩屆都有投票、那個黨兩屆都推人的地方才算。"""
    ix = np.array([i for i in range(len(a["e"])) if None not in (a["e"][i], b["e"][i], a[party][i], b[party][i])])
    f = [[np.array([z[c][i] for i in ix], float) for c in ("e", "b", "i", party)] for z in (a, b)]
    (e0, b0, i0, p0), (e1, b1, i1, p1) = f
    return ix, (b1 / e1 - b0 / e0) * 100, (p1 / (b1 - i1) - p0 / (b0 - i0)) * 100, b1 - i1


def villages() -> dict[str, dict]:
    """2012–2024 總統的村里 {屆次: {e, b, i, k, d}}＋鄉鎮、縣市；合併計票的不用，界線可能調整過的在配對時拿掉。"""
    years = ("2012", "2016", "2020", "2024")
    rows, cuts, place = {y: [] for y in years}, {y: [] for y in years}, []
    for county, code in COUNTY_CODE.items():
        base, rest, past = (call(ROOT / "site" / "village" / f"{code}{x}.js") for x in ("", "-r", "-p"))
        cand = {y: [c[1] for c in past["cand"][y]] for y in years[:3]} | {"2024": [base["party"][i][0] for _, i in base["cand"]]}
        for tk, t in base["towns"].items():
            h = past["towns"][tk]
            for i in range(len(t["v"])):
                place.append((county, f"{county}/{tk}"))
                for y in years:
                    x, n = (rest["towns"][tk]["p"] if y == "2024" else h["y"][y])[i], len(cand[y])
                    ok = bool(x) and len(x) == n + 3
                    rows[y].append([x[n + 2], x[n + 1], x[n + 1] - x[n], x[cand[y].index(KMT)], x[cand[y].index(DPP)]] if ok else [None] * 5)
                    cuts[y].append(i in h["cut"].get(y, []))
    return {"place": place, "cut": cuts, **{y: dict(zip(("e", "b", "i", "k", "d"), map(list, zip(*rows[y])))) for y in years}}


def stations(t: dict, keys: list[str]) -> dict:
    """2024 每個投開票所的總統票與政黨票；加起來要跟鄉鎮檔一票不差。"""
    text = (ROOT / "site" / "stations-data.js").read_text(encoding="utf-8")
    order = [x[0] for x in json.loads(text[text.index("=") + 1:].rstrip().rstrip(";"))["towns"]]
    total, rows = {k: np.zeros(5, int) for k in keys}, []
    for code in COUNTY_CODE.values():
        text = (ROOT / "site" / "station" / f"{code}.js").read_text(encoding="utf-8")
        for no, vs in json.loads(text[text.index("]=") + 2:].rstrip().rstrip(";")).items():
            key = order[int(no)]  # 對錯的話下面的加總會不一樣
            for v, boxes in vs.items():
                for x in boxes:
                    r = np.array([x[1], x[2], x[3], x[7], x[8]])
                    total[key] += r
                    rows.append((keys.index(key), v, x[0], *r.tolist()))
    for i, k in enumerate(keys):
        want = [t["P2024"][c][i] for c in "ebi"] + [t["L2024"][c][i] for c in "bi"]
        if total[k].tolist() != want:
            raise SystemExit(f"{k}：投開票所加總 {total[k].tolist()} 跟鄉鎮檔 {want} 不同")
    gap = np.array([r[4] - r[6] for r in rows])
    low, high = np.array([r[5] / r[4] for r in rows]), np.array([r[7] / r[6] for r in rows])
    cut = [-50, -10, -3, 0, 1, 4, 11, 51]
    top = sorted(rows, key=lambda r: (-abs(r[4] - r[6]), r[0], r[2]))[:10]
    return {"n": len(rows), "hist": np.bincount(np.searchsorted(cut, gap, side="right"), minlength=9).tolist(), "more": int((high > low).sum()), "same": int((high == low).sum()),
            "med": [round(float(np.median(x)) * 100, 2) for x in (low, high)], "top": [list(r) for r in top]}


def main() -> None:
    g = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))
    keys = sorted(g["nation"])
    t = towns(keys)
    county = np.array([k.split("/")[0] for k in keys])
    out, pool = [], {}

    def record(level, y0, y1, party, dx, dy, w, group, cluster):
        r = {"l": level, "a": y0, "z": y1, "p": party, **effect(dx, dy, w, group, cluster), "q": fifths(within(dx, w, group), within(dy, w, group), w)}
        out.append(r)
        pool.setdefault((level, party), []).append((dx, dy, w, [f"{y1}{x}" for x in group], cluster))

    for kind, years in (("P", sorted(n[1:] for n in t if n[0] == "P")), ("M", LOCAL)):
        for y0, y1 in zip(years, years[1:]):
            for party in "kd":
                ix, dx, dy, w = changes(t[kind + y0], t[kind + y1], party)
                record(kind, y0, y1, party, dx, dy, w, county[ix], county[ix])
    v = villages()
    vc, vt = (np.array([p[j] for p in v["place"]]) for j in (0, 1))
    for y0, y1 in (("2012", "2016"), ("2016", "2020"), ("2020", "2024")):
        for party in "kd":
            ix, dx, dy, w = changes(v[y0], v[y1], party)
            ok = ~np.array(v["cut"][y1])[ix]
            record("V", y0, y1, party, dx[ok], dy[ok], w[ok], vt[ix][ok], vc[ix][ok])
    for (level, party), parts in pool.items():
        dx, dy, w = (np.concatenate([p[i] for p in parts]) for i in range(3))
        out.append({"l": level, "a": "", "z": "", "p": party, **effect(dx, dy, w, np.concatenate([p[3] for p in parts]), np.concatenate([p[4] for p in parts])), "q": []})
    pd.DataFrame([{"範圍": {"P": "總統（鄉鎮）", "M": "縣市長（鄉鎮）", "V": "總統（村里）"}[r["l"]], "前一屆": r["a"] or "合併", "後一屆": r["z"] or "合併", "政黨": {"k": KMT, "d": DPP}[r["p"]], "地方數": r["n"],
                   "斜率": f"{r['b']:.3f}", "區間下": f"{r['lo']:.3f}", "區間上": f"{r['hi']:.3f}", "不分縣市斜率": f"{r['raw']:.3f}"} for r in out]).to_csv(PROCESSED / "turnout_effect.csv", index=False, encoding="utf-8-sig", quoting=csv.QUOTE_MINIMAL)
    demo = pd.read_csv(PROCESSED / "demographics.csv")
    demo = demo.set_index(demo.county + "/" + demo.tkey).loc[keys]
    st = stations(t, keys)
    for r in out:
        r.update({k: round(r[k], 3) for k in ("b", "lo", "hi", "raw")}, q=[round(x, 2) for x in r["q"]])
        print(r["l"], r["a"], r["z"], r["p"], r["n"], f"{r['b']:+.2f} [{r['lo']:+.2f}, {r['hi']:+.2f}]", f"不分組 {r['raw']:+.2f}", r["q"])
    for name, a, b, _ in SAME_DAY:
        if t[a]["date"] != t[b]["date"]:
            raise SystemExit(f"{a} 跟 {b} 不是同一天")
        ok = [i for i in range(len(keys)) if t[a]["e"][i] and t[b]["e"][i] and i not in t[a]["late"] + t[b]["late"]]
        s = [[sum(t[n][c][i] for i in ok) for c in "ebi"] for n in (a, b)]
        print(name, a, b, s, f"投票率差 {(s[0][1] / s[0][0] - s[1][1] / s[1][0]) * 100:+.2f} 無效票 {s[0][2] / s[0][1]:.2%} {s[1][2] / s[1][1]:.2%}")
    print("投開票所", {k: x for k, x in st.items() if k != "top"}, Counter(r[0] for r in st["top"]))
    for r in st["top"]:
        print("  ", keys[r[0]], r[1:])
    x = {"towns": [[k, g["nation"][k]["n"]] for k in keys], "shape": [g["nation"][k]["d"] for k in keys], "vb": g["vb"], "v": {n: d for n, d in t.items() if n[0] != "R" or n in REFS}, "fx": out, "same": SAME_DAY,
         "demo": {c: [None if pd.isna(q) else float(q) for q in demo[c]] for c in DEMO}, "st": st}
    OUT.write_text("window.TURNOUT=" + json.dumps(x, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8", newline="\n")
    print(f"{OUT.name}：{OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
