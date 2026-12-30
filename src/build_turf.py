"""候選人的票集中在哪裡：區域議員 2009/2010–2026（五屆）與區域立委 2008–2024（五屆），選區有 3 個以上鄉鎮市區的。

- 集中度＝候選人的票在各鄉鎮的分布，跟同一張選票全部有效票的分布差多少（0＝到處一樣，愈高愈集中）。
  只用同一張票，沒有選民範圍不同的問題。
- 同黨重疊＝同一個選區兩位同黨候選人的票分布重疊多少（0＝完全分開，1＝完全一樣）。
- 2024 六都立委用村里：得票率減自己政黨的政黨票，兩大黨再互減除以 2（小黨票多的里兩邊都會高，互減才會消掉），
  看離最突出的里愈遠是不是愈低。跨兩張票，先過 electorate。
"""
import csv
import json
from collections import defaultdict

import numpy as np

import build_cliffs
import electorate
import shp
from build_careers import plain
from build_local import districts
from paths import PROCESSED, RAW, ROOT
from prepare_town import norm, town_key
from village_history import canon

LEG = {2008: "2008-01-12", 2012: "2012-01-14", 2016: "2016-01-16", 2020: "2020-01-11", 2024: "2024-01-13"}
ROUND = {"2009-12-05": 2010, "2010-11-27": 2010, "2014-11-29": 2014, "2018-11-24": 2018, "2022-11-26": 2022, "2026-11-28": 2026}
NONE = "無黨籍及未經政黨推薦"
LEAST = 3.0  # 得票率 %，太少的候選人每個地方只有幾票，集中度是雜訊


def spread(v, w):
    """集中度 0–1：要搬走幾成的票，分布才會跟全部選票一樣。上限是 1 − 最小單位的占比。"""
    v, w = np.asarray(v, float), np.asarray(w, float)
    return float(np.abs(v / v.sum() - w / w.sum()).sum() / 2)


def kl(v, w):
    """KL 散度（自然對數），0＝一樣。"""
    p, q = np.asarray(v, float) / np.sum(v), np.asarray(w, float) / np.sum(w)
    k = p > 0
    return float((p[k] * np.log(p[k] / q[k])).sum())


def overlap(a, b):
    """兩個分布重疊的比例：完全分開 0，完全一樣 1。"""
    return 1 - spread(a, b)


def rows(folder, name):
    f = folder / name
    return [r for g in json.loads(f.read_text(encoding="utf-8")).values() for r in g] if f.exists() else []


def group(folder, codes, theme="D"):
    """(選區代碼) → 鄉鎮名單、{候選人: 各鄉鎮得票}、候選人資料。"""
    out = {}
    for code in codes:
        by = defaultdict(list)
        for r in rows(folder, f"{theme}_{code}.json" if (folder / f"{theme}_{code}.json").exists() else f"tickets_{theme}_{code}.json"):
            by[r["area_code"]].append(r)
        for area, rs in by.items():
            units = sorted({(r["dept_code"], norm(r["area_name"])) for r in rs})
            at = {u[0]: i for i, u in enumerate(units)}
            v, who = defaultdict(lambda: np.zeros(len(units), int)), {}
            for r in rs:
                v[r["cand_id"]][at[r["dept_code"]]] += r["ticket_num"]
                who[r["cand_id"]] = r
            out[code, area] = ([u[1] for u in units], dict(v), who)
    return out


def measure(units, v, who, meta, won):
    """一個選區：每位得票率 LEAST 以上的候選人一筆。"""
    total = sum(v.values())
    if (total <= 0).any():
        raise SystemExit(f"{meta} 有鄉鎮沒有票")
    cands = []
    for k in sorted(v, key=lambda k: -v[k].sum()):
        share = v[k].sum() / total.sum() * 100
        if share < LEAST:
            continue
        r = who[k]
        cands.append({"id": k, "name": r["cand_name"].strip(), "party": r["party_name"], "votes": v[k], "share": share, "d": spread(v[k], total), "kl": kl(v[k], total), "won": k in won, "inc": r["is_current"] == "Y", "who": person(r)})
    return {**meta, "units": units, "total": total, "cands": cands}


def council():
    out, cache = [], {}
    for d in districts():
        if d["kind"] != "T1" or d["date"] not in ROUND:
            continue
        for s in ("T1", "T2"):
            folder = RAW / "council" / f"{s}_{d['date']}_T1"
            if folder.exists() and folder not in cache:
                cache[folder] = group(folder, sorted({f.stem[2:] for f in folder.glob("D_*.json")}))
            if folder in cache:
                for (_code, area), g in cache[folder].items():
                    if area == d["area"] and set(g[1]) == {r["cand_id"] for r in d["cands"]}:
                        want = {r["cand_id"]: r["ticket_num"] for r in d["cands"]}
                        if bad := [k for k, x in g[1].items() if x.sum() != want[k]]:
                            raise SystemExit(f"{d['date']} {d['county']} 第 {area} 選區鄉鎮加總不等於選區：{bad[:3]}")
                        if len(g[0]) >= 3 and len(g[1]) > 1:  # 只有一位候選人的話，集中度一定是 0
                            out.append(measure(*g, {"kind": "T", "y": ROUND[d["date"]], "c": d["county"], "now": d["now"], "no": int(area), "seats": d["n"]}, d["won"]))
    return out


def person(r):
    """認人用：名字＋出生年＋性別。只在這裡比對，不寫進產出檔。"""
    return plain(r["cand_name"]), str(r["cand_birthyear"] or ""), r["cand_sex"]


def everyone():
    """每一屆每個縣市的所有區域議員候選人 → 有沒有當選。得票不到 LEAST、選區鄉鎮太少的也要在，不然慘敗的人會憑空消失。"""
    out = defaultdict(dict)
    for d in districts():
        if d["kind"] == "T1" and d["date"] in ROUND:
            for r in d["cands"]:
                out[ROUND[d["date"]], d["now"]][person(r)] = r["cand_id"] in d["won"]
    return out


def comeback(ds, later):
    """議員當選人四年後在同一縣市再選 → {連任: [集中度 %], 落選: [集中度 %]}"""
    out = {True: [], False: []}
    for d in ds:
        for c in d["cands"]:
            if d["kind"] == "T" and c["won"] and (again := later.get((d["y"] + 4, d["now"]), {}).get(c["who"])) is not None:
                out[again].append(c["d"] * 100)
    return out


def legislator():
    out = []
    names = json.loads((RAW / "legislator" / "county_names.json").read_text(encoding="utf-8"))
    for y, day in LEG.items():
        folder = RAW / "legislator" / f"L1_{day}"
        whole = {r["cand_id"]: r for f in folder.glob("tickets_A_*.json") for r in rows(folder, f.name)}
        for (code, area), (units, v, who) in group(folder, sorted({f.stem[10:] for f in folder.glob("tickets_D_*.json")})).items():
            if any(v[k].sum() != whole[k]["ticket_num"] for k in v):
                raise SystemExit(f"{y} {code} {area} 鄉鎮加總不等於選區")
            if len(units) >= 3:
                out.append(measure(units, v, who, {"kind": "L", "y": y, "c": norm(names[f"L1_{day}"][code]), "no": int(area), "seats": 1}, {k for k in v if whole[k]["is_victor"] == "*"}))
    return out


def raw_villages(folder):
    """村里一層：(縣市, 鄉鎮, 里) → {政黨或候選人: 票}，連同里名與選區。"""
    votes, info = defaultdict(lambda: defaultdict(int)), {}
    for f in sorted((RAW / folder / LEG[2024]).glob("tickets_*.json")):
        for r in rows(f.parent, f.name):
            k = (r["prv_code"], r["city_code"], r["dept_code"], r["li_code"])
            votes[k][r["cand_id"] if folder == "village_district" else r["party_name"]] += r["ticket_num"]
            info[k] = r
    return votes, info


RINGS = (0, 1, 2, 3, 5, 8, 12, 100)  # 公里


def nearby():
    """2024 六都立委，每位國民黨、民進黨候選人：每個里比政黨票多幾點（減掉全區平均），離最突出的里多遠。"""
    v1, info = raw_villages("village_district")
    v4, _ = raw_villages("village_pv")
    names = {k: norm(v) for k, v in json.loads((RAW / "legislator" / "county_names.json").read_text(encoding="utf-8"))[f"L1_{LEG[2024]}"].items()}
    towns = {(r["prv_code"], r["city_code"], r["dept_code"]): norm(r["area_name"]) for f in (RAW / "legislator" / f"L1_{LEG[2024]}").glob("tickets_D_*.json") for r in rows(f.parent, f.name)}
    land = {k: shp.centroid(r) for k, r in build_cliffs.shapes().items()}
    by = defaultdict(list)
    for k in v1:
        by[k[0], k[1], info[k]["area_code"]].append(k)
    out, lost, left = [], 0, []
    for d, ks in sorted(by.items()):
        county = names[f"{d[0]}_{d[1]}"]
        good = [k for k in ks if electorate.alike(sum(v1[k].values()), sum(v4[k].values())) and sum(v1[k].values()) >= 300]
        at = {k: land.get((county, town_key(county, towns[k[:3]]), canon(norm(info[k]["area_name"])))) for k in good}
        lost += sum(p is None for p in at.values())
        good = [k for k in good if at[k]]
        if sum(sum(v1[k].values()) for k in good) < .8 * sum(sum(v1[k].values()) for k in ks):
            left.append(f"{county}第{int(d[2])}選區")  # 兩張票選民不同的里太多，整區不算
            continue
        electorate.require((info[k]["area_name"], sum(v1[k].values()), sum(v4[k].values())) for k in good)
        n = np.array([sum(v1[k].values()) for k in good], float)
        xy = np.array([at[k] for k in good])
        km = np.hypot((xy[:, None, 0] - xy[None, :, 0]) * 111.32 * np.cos(np.radians(xy[:, 1].mean())), (xy[:, None, 1] - xy[None, :, 1]) * 110.85)
        found = []
        cand = {r["cand_id"]: r for f in [RAW / "village_district" / LEG[2024] / f"tickets_{d[0]}_{d[1]}.json"] for r in rows(f.parent, f.name) if r["area_code"] == d[2]}
        for c, r in cand.items():
            if r["party_name"] not in ("中國國民黨", "民主進步黨"):
                continue
            e = np.array([v1[k][c] / sum(v1[k].values()) - v4[k][r["party_name"]] / sum(v4[k].values()) for k in good]) * 100
            found.append((r, e - (e * n).sum() / n.sum()))
        if len(found) != 2:  # 有大黨沒提名，沒辦法互減
            left.append(f"{county}第{int(d[2])}選區")
            continue
        for (r, a), (_, b) in (found, found[::-1]):
            e = (a - b) / 2
            out.append({"d": f"{county}第{int(d[2])}選區", "name": r["cand_name"].strip(), "party": r["party_name"], "won": r["is_victor"] == "*", "top": int(e.argmax()), "e": e, "km": km, "n": n,
                        "v": [towns[k[:3]] + info[k]["area_name"] for k in good]})
    return out, left, lost


def ring(cs, start):
    """每一圈的平均（先算每位候選人自己的，再平均；起點那個里不算）。start(c)＝起點。"""
    got = [[] for _ in RINGS[1:]]
    for c in cs:
        s = start(c)
        for i, (lo, hi) in enumerate(zip(RINGS, RINGS[1:])):
            m = (c["km"][s] >= lo) & (c["km"][s] < hi)
            m[s] = False
            if m.sum() >= 3:
                got[i].append(float((c["e"][m] * c["n"][m]).sum() / c["n"][m].sum()))
    return got


def summary(ds, near, left):
    rng = np.random.default_rng(20261229)
    med = lambda v: [round(float(q), 1) for q in np.percentile(v, [25, 50, 75])] if len(v) else None  # noqa: E731
    pick = lambda f, g=lambda c: True: [c["d"] * 100 for d in ds if f(d) for c in d["cands"] if g(c)]  # noqa: E731
    size = [(str(k), lambda d, k=k: len(d["units"]) == k) for k in (3, 4, 5)] + [("6+", lambda d: len(d["units"]) >= 6)]
    kinds = {"T1": lambda d: d["kind"] == "T" and d["seats"] > 1, "S": lambda d: d["kind"] == "T" and d["seats"] == 1, "L": lambda d: d["kind"] == "L"}
    by_size = [[n, *([len(v := pick(lambda d, a=a, f=f: a(d) and f(d))), med(v)] for a in kinds.values())] for n, f in size]
    boot = lambda g: [len(g), round(float(np.mean(g)), 1), [round(float(q), 1) for q in np.percentile([np.mean(np.asarray(g)[rng.integers(0, len(g), len(g))]) for _ in range(2000)], [2.5, 97.5])]]  # noqa: E731
    even = [[lo, hi, *([len(v := pick(kinds[k], lambda c, lo=lo, hi=hi: lo <= c["share"] < hi)), med(v)] for k in ("T1", "L"))] for lo, hi in ((5, 10), (10, 25), (25, 40))]
    same, other, inside = [], [], []
    for d in ds:
        if d["kind"] == "T" and d["seats"] > 1:
            s, o = [], []
            for i, a in enumerate(d["cands"]):
                for b in d["cands"][i + 1:]:
                    (s if a["party"] == b["party"] != NONE else o).append(overlap(a["votes"], b["votes"]) * 100)
            same, other = same + s, other + o
            if s and o:
                inside.append(np.mean(s) - np.mean(o))
    party = [[p, *[[len(v := pick(kinds[k], lambda c, p=p: c["party"] == p)), med(v)] for k in ("T1", "L")]] for p in ("中國國民黨", "民主進步黨", "台灣民眾黨", "時代力量", NONE)]
    years = [[k, y, med(pick(lambda d, k=k, y=y: kinds[k](d) and d["y"] == y))] for k in ("T1", "L") for y in sorted({d["y"] for d in ds if kinds[k](d)})]
    # 當選：同一選區、同一黨裡，當選的跟落選的比（平均），重抽選區算區間
    gaps = {}
    for k in ("T1", "L"):
        g = []
        for d in filter(kinds[k], ds):
            for p in sorted({c["party"] for c in d["cands"]}) if k == "T1" else [None]:
                w, x = ([c["d"] * 100 for c in d["cands"] if c["won"] == t and (p is None or c["party"] == p) and c["share"] >= 5] for t in (True, False))
                if w and x and p != NONE:
                    g.append(np.mean(w) - np.mean(x))
        gaps[k] = boot(g)
    # 議員當選人四年後在同一縣市再選：連任的跟落選的比
    back = {t: np.array(v) for t, v in comeback(ds, everyone()).items()}
    a, b = back[True], back[False]
    again = [len(a), len(b), round(float(a.mean()), 1), round(float(b.mean()), 1), [round(float(q), 1) for q in np.percentile([a[rng.integers(0, len(a), len(a))].mean() - b[rng.integers(0, len(b), len(b))].mean() for _ in range(2000)], [2.5, 97.5])]]
    real = ring(near, lambda c: c["top"])
    fake = [ring(near, lambda c: int(rng.integers(len(c["n"])))) for _ in range(200)]
    rings = [[RINGS[i], RINGS[i + 1], len(real[i]), round(float(np.mean(real[i])), 1), [round(float(q), 1) for q in np.percentile([np.mean(f[i]) for f in fake if f[i]], [2.5, 97.5])]] for i in range(len(RINGS) - 1) if len(real[i]) >= 10]
    return {"n": {k: [sum(map(f, ds)), len(pick(f))] for k, f in kinds.items()}, "size": by_size, "same": [len(same), med(same)], "other": [len(other), med(other)], "inside": boot(inside), "even": even, "again": again, "party": party, "years": years, "won": gaps,
            "rings": rings, "near": len(near), "left": left}


def main():
    ds = council() + legislator()
    near, left, lost = nearby()
    stats = summary(ds, near, left)
    with open(PROCESSED / "turf_cands.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["年", "選舉", "縣市", "選區", "應選", "鄉鎮市區數", "候選人", "政黨", "得票", "得票率", "集中度", "KL 散度", "票最多的鄉鎮市區", "票最多處占比", "當選", "現任"])
        for d in ds:
            for c in d["cands"]:
                t = int(c["votes"].argmax())
                w.writerow([d["y"], "區域議員" if d["kind"] == "T" else "區域立委", d["c"], d["no"], d["seats"], len(d["units"]), c["name"], c["party"], c["votes"].sum(), round(c["share"], 2), round(c["d"] * 100, 2), round(c["kl"], 4), d["units"][t], round(c["votes"][t] / c["votes"].sum() * 100, 2), *("是" if v else "否" for v in (c["won"], c["inc"]))])
    parties = sorted({c["party"] for d in ds for c in d["cands"]} | {c["party"] for c in near})
    out = {"parties": parties, "stats": stats,
           "dist": [[d["kind"], d["y"], d["c"], d["no"], d["seats"], d["units"], d["total"].tolist(), [[c["name"], parties.index(c["party"]), c["votes"].tolist(), round(c["share"], 1), round(c["d"] * 100, 1), int(c["won"]), int(c["inc"])] for c in d["cands"]], f"{d['c']}第{d['no']}選區"] for d in ds],
           "near": [[c["d"], c["name"], parties.index(c["party"]), int(c["won"]), c["v"][c["top"]], [[v, round(float(k), 1), round(float(e), 1)] for v, k, e in zip(c["v"], c["km"][c["top"]], c["e"])]] for c in near]}
    f = ROOT / "site" / "turf-data.js"
    f.write_text("window.TURF=" + json.dumps(out, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + ";\n", encoding="utf-8", newline="\n")
    print(f.name, f.stat().st_size // 1024, "KB；找不到位置的里", lost)
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
