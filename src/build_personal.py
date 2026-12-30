"""候選人得票率跟同一天的政黨票比：區域立委 2008–2024（5 屆 × 73 區）。

輸出 data/processed/leg_cands.csv（每位候選人一列）與 site/personal-vote-data.js（頁面 personal-vote.html）。

- 個人票差＝候選人在選區的得票率 − 所屬政黨在同一批地方的政黨票得票率（百分點）。
- 12 個鄉鎮市區被切成兩個選區。2024 年用村里政黨票分開（精確，竹北市除外：沒有村里的選區資料）；更早沒有村里政黨票，
  假設同一個鄉鎮市區裡各處的政黨票比例一樣，標成「估計」。誤差拿 2024 年兩種算法比。
- 區域立委不含原住民選民，政黨票含；政黨票有效票多出一成以上的選區（FAR）只列出來，不進任何統計與排名。
"""
import csv
import json
from collections import Counter, defaultdict

import numpy as np

import electorate
from paths import PROCESSED, RAW, ROOT

YEARS = {2008: "2008-01-12", 2012: "2012-01-14", 2016: "2016-01-16", 2020: "2020-01-11", 2024: "2024-01-13"}
KMT, DPP, NONE = "中國國民黨", "民主進步黨", "無黨籍及未經政黨推薦"
BIG = (KMT, DPP)
DRAWS = 2000


def rows(folder, theme):
    """一個資料夾裡某一層級的所有列。"""
    for f in sorted(folder.glob(f"tickets_{theme}*.json")):
        for part in json.loads(f.read_text(encoding="utf-8")).values():
            yield from part


def town_key(r):
    return r["prv_code"], r["city_code"], r["dept_code"]


def dist_key(r):
    return r["prv_code"], r["city_code"], r["area_code"]


def load(year, exact=True):
    """一屆的 (候選人, 選區 → 政黨票, 選區資訊)。exact=False 時 2024 年也用估計，用來量誤差。"""
    day = YEARS[year]
    names = json.loads((RAW / "legislator" / "county_names.json").read_text(encoding="utf-8"))[f"L1_{day}"]
    cands = [r for r in rows(RAW / "legislator" / f"L1_{day}", "A")]
    valid = defaultdict(Counter)  # 鄉鎮 → 選區 → 區域立委有效票
    label = {}
    for r in rows(RAW / "legislator" / f"L1_{day}", "D"):
        valid[town_key(r)][dist_key(r)] += r["ticket_num"]
        label[town_key(r)] = r["area_name"].replace("臺", "台")
    lists = defaultdict(Counter)  # 鄉鎮 → 政黨 → 政黨票
    for r in rows(RAW / "legislator" / f"L4_{day}", "D"):
        lists[town_key(r)][r["party_name"]] += r["ticket_num"]
    if set(valid) != set(lists):
        raise ValueError(f"{year} 兩張票的鄉鎮對不上：{sorted(set(valid) ^ set(lists))[:5]}")

    split = {t for t, d in valid.items() if len(d) > 1}
    village = defaultdict(Counter)
    if year == 2024 and exact:
        where = {}
        for r in rows(RAW / "village_district" / day, ""):
            where[(*town_key(r), r["li_code"])] = dist_key(r)
        for r in rows(RAW / "village_pv" / day, ""):
            if town_key(r) in split and (*town_key(r), r["li_code"]) in where:
                village[town_key(r), where[(*town_key(r), r["li_code"])]][r["party_name"]] += r["ticket_num"]

    party = defaultdict(Counter)
    towns = defaultdict(dict)
    for t, by in valid.items():
        whole = sum(by.values())
        for d, n in by.items():
            if t not in split:
                got = lists[t]
            elif (t, d) in village:
                got = village[t, d]
            else:
                got = {p: v * n / whole for p, v in lists[t].items()}
            for p, v in got.items():
                party[d][p] += v
            towns[d][label[t]] = (t in split, n, {p: v / sum(got.values()) * 100 for p, v in got.items()}, t)
    if abs(sum(sum(c.values()) for c in party.values()) - sum(sum(c.values()) for c in lists.values())) > 0.5:
        raise ValueError(f"{year} 選區加起來的政黨票不等於鄉鎮加起來")

    info = {}
    for d, c in party.items():
        info[d] = {"year": year, "county": names[f"{d[0]}_{d[1]}"].replace("臺", "台"), "no": int(d[2]), "towns": towns[d], "pr": sum(c.values()),
                   "est": any(d in by and len(by) > 1 and (t, d) not in village for t, by in valid.items())}
    return cands, party, info


def table(exact=True):
    """每位候選人一列；選區分類也寫在列裡。"""
    out = []
    for year in YEARS:
        cands, party, info = load(year, exact)
        by = defaultdict(list)
        for r in cands:
            by[dist_key(r)].append(r)
        for d, rs in by.items():
            rs.sort(key=lambda r: -r["ticket_num"])
            total, pr, i = sum(r["ticket_num"] for r in rs), party[d], info[d]
            seats = i["county"] + (f"第{i['no']}選區" if sum(x["county"] == i["county"] for x in info.values()) > 1 else "")
            who = Counter(r["party_name"] for r in rs)
            lead = [next((r for r in rs if r["party_name"] == b), None) for b in BIG]  # 同黨有兩人參選時，第二位也算「另有人」
            third = [r for r in rs if r not in lead and r["ticket_num"] / total >= 0.1]
            kind = "miss" if not all(who[b] for b in BIG) else "third" if third else "duel"
            top = (rs[0]["ticket_num"] - rs[1]["ticket_num"]) / total * 100 if len(rs) > 1 else 100.0
            for n, r in enumerate(rs, 1):
                s = r["ticket_num"] / total * 100
                own = r["party_name"] != NONE and r["party_name"] in pr
                p = pr[r["party_name"]] / i["pr"] * 100 if own else None
                out.append({"year": year, "county": i["county"], "district": seats, "no": i["no"], "name": r["cand_name"].strip(), "party": r["party_name"],
                            "votes": r["ticket_num"], "share": s, "list_share": p, "gap": None if p is None else s - p, "rank": n,
                            "won": r["is_victor"] == "*", "incumbent": r["is_current"] == "Y", "kind": kind, "split": any(who[b] > 1 for b in BIG), "estimated": i["est"],
                            "margin": top, "total": total, "ratio": i["pr"] / total, "towns": "、".join(sorted(i["towns"])), "dist": d, "info": i, "cand_no": r["cand_no"]})
    return out


def r2(x, y):
    return float(np.corrcoef(x, y)[0, 1] ** 2)


def boot(fn, n, rng):
    """重抽 DRAWS 次的 95% 區間。"""
    v = [fn(rng.integers(0, n, n)) for _ in range(DRAWS)]
    return [round(float(q), 3) for q in np.percentile(v, [2.5, 97.5])]


NEW = {"台北縣": "新北市", "桃園縣": "桃園市", "台中縣": "台中市", "台南縣": "台南市", "高雄縣": "高雄市"}


def place(r):
    """跨屆認同一個選區：現在的縣市名＋包含的鄉鎮市區（去掉最後的鄉鎮市區字）。界線有動就不算同一區。"""
    return NEW.get(r["county"], r["county"]), tuple(sorted(t[:-1] for t in r["towns"].split("、")))


def places(t):
    """(屆, 選區) → 跨屆用的鍵。同一屆有兩個選區的鄉鎮完全一樣（板橋區分成第 6、第 7 選區）就再加上區號，不然會配錯人。"""
    key = {(r["year"], r["dist"]): (place(r), r["no"]) for r in t}
    many = {p for (_, p), n in Counter((y, p) for (y, _), (p, _) in key.items()).items() if n > 1}
    out = {k: (*p, no if p in many else 0) for k, (p, no) in key.items()}
    if len({(y, v) for (y, _), v in out.items()}) != len(out):
        raise ValueError("同一屆有兩個選區分不開")
    return out


def fair(r):
    """能拿來統計的選區：兩大黨各提名一人，而且兩張票的選民差不多。同黨兩人參選會分票，不能跟一張政黨票比。"""
    return r["kind"] != "miss" and not r["split"] and electorate.alike(r["ratio"], 1)


def add_extra(t):
    """extra＝個人票差再減掉同黨同屆的平均（只算藍綠都有提名的選區），扣掉「小黨沒人選、票往大黨跑」的共同部分。"""
    mean = {}
    for y in YEARS:
        for p in BIG:
            mean[y, p] = float(np.mean([r["gap"] for r in t if r["year"] == y and r["party"] == p and fair(r)]))
    for r in t:
        r["extra"] = r["gap"] - mean[r["year"], r["party"]] if r["party"] in BIG and fair(r) else None
    return mean


def pairs(t, use=fair):
    """只有藍綠各一位（可以有第三人）的選區：(年, 兩黨得票率差, 政黨票差, 現任方向, 分類)。"""
    by = defaultdict(list)
    for r in t:
        if use(r) and r["party"] in BIG:
            by[r["year"], r["district"]].append(r)
    out = []
    for (y, _d), rs in sorted(by.items()):
        if len(rs) != 2:
            continue
        k, g = sorted(rs, key=lambda r: r["party"] != KMT)
        out.append((y, k["share"] - g["share"], k["list_share"] - g["list_share"], k["incumbent"] - g["incumbent"], k["kind"]))
    return out


def fit_incumbent(ps, idx=None):
    """差距 ~ 屆別 + 政黨票差 + 現任；回傳現任的係數（藍綠差距多幾點）。"""
    ps = ps if idx is None else [ps[i] for i in idx]
    ys = sorted({p[0] for p in ps})
    x = np.array([[p[2], p[3], *(p[0] == y for y in ys)] for p in ps], float)
    return float(np.linalg.lstsq(x, np.array([p[1] for p in ps]), rcond=None)[0][1])


def follow(t):
    """連續兩屆：同一人、同選區換人的 extra 各一組。"""
    ys, key = list(YEARS), places(t)
    same, other = [], []
    for a, b in zip(ys, ys[1:]):
        for p in BIG:
            old = [r for r in t if r["year"] == a and r["party"] == p and r["extra"] is not None]
            new = [r for r in t if r["year"] == b and r["party"] == p and r["extra"] is not None]
            by_name = {r["name"]: r for r in old}
            by_place = {key[a, r["dist"]]: r for r in old}
            for r in new:
                q = by_place.get(key[b, r["dist"]])
                if q is None:
                    continue
                if r["name"] in by_name and by_name[r["name"]] is q:
                    same.append((q["extra"], r["extra"], r["name"], b))
                else:
                    other.append((q["extra"], r["extra"], r["name"], b))
    return same, other


def keep(t):
    """藍綠都有提名的選區裡，其他政黨的候選人（政黨票至少 3%）：留住自己政黨票的幾成。"""
    return [r for r in t if fair(r) and r["party"] not in BIG and r["list_share"] and r["list_share"] >= 3]


def spearman(x, y):
    rank = lambda v: np.argsort(np.argsort(v, kind="stable"), kind="stable")  # noqa: E731
    return float(np.corrcoef(rank(np.array(x)), rank(np.array(y)))[0, 1])


def shuffle_p(ks, rng):
    """留存率跟前兩名差距有沒有關係：同一屆裡把留存率打亂 DRAWS 次，比真的更極端的比例。"""
    x = np.array([r["margin"] for r in ks])
    y = np.array([r["share"] / r["list_share"] for r in ks])
    year = np.array([r["year"] for r in ks])
    real, more = spearman(x, y), 0
    for _ in range(DRAWS):
        z = y.copy()
        for g in set(year):
            z[year == g] = rng.permutation(z[year == g])
        more += abs(spearman(x, z)) >= abs(real) - 1e-12
    return real, (more + 1) / (DRAWS + 1)


def town_votes(year):
    """(鄉鎮代碼, 選區) → 候選人號次 → 得票。"""
    out = defaultdict(dict)
    for r in rows(RAW / "legislator" / f"L1_{YEARS[year]}", "D"):
        out[town_key(r), dist_key(r)][r["cand_no"]] = r["ticket_num"]
    return out


def stats(t):
    rng = np.random.default_rng(20261229)
    ps = pairs(t)
    years = []
    for y in YEARS:
        q = [p for p in ps if p[0] == y]
        a, b = np.array([p[1] for p in q]), np.array([p[2] for p in q])
        gaps = [np.mean([r["gap"] for r in t if r["year"] == y and r["party"] == p and fair(r)]) for p in BIG]
        years.append({"y": y, "n": len(q), "r2": round(r2(b, a), 3), "ci": boot(lambda i, a=a, b=b: r2(b[i], a[i]), len(q), rng), "gap": [round(float(g), 1) for g in gaps],
                      "inc": round(fit_incumbent(q), 1), "inc_ci": [round(v, 1) for v in boot(lambda i, q=q: fit_incumbent(q, i), len(q), rng)]})
    same, other = follow(t)
    lasting = []
    for g in (same, other):
        a = np.array([x[:2] for x in g])
        lasting.append({"n": len(g), "r": round(float(np.corrcoef(a.T)[0, 1]), 2), "ci": [round(v, 2) for v in boot(lambda i, a=a: np.corrcoef(a[i].T)[0, 1], len(a), rng)]})
    a, b = (np.array([x[:2] for x in g]) for g in (same, other))
    lasting.append(boot2(a, b, rng))
    ks = keep(t)
    rho, p = shuffle_p(ks, rng)
    bins = []
    for lo, hi in ((0, 5), (5, 10), (10, 20), (20, 101)):
        v = [r["share"] / r["list_share"] * 100 for r in ks if lo <= r["margin"] < hi]
        bins.append([lo, hi, len(v), *(round(float(q)) for q in np.percentile(v, [25, 50, 75]))])
    rough = {(r["year"], r["district"], r["name"]): r["list_share"] for r in table(exact=False) if r["party"] in BIG and r["estimated"] and r["year"] == 2024}
    err = [abs(r["list_share"] - rough[k]) for r in t if (k := (r["year"], r["district"], r["name"])) in rough and not r["estimated"]]
    every = pairs(t, lambda r: r["kind"] != "miss")
    wide = [r2([p[2] for p in every if p[0] == y], [p[1] for p in every if p[0] == y]) for y in YEARS]
    far = [r for r in t if r["rank"] == 1 and not electorate.alike(r["ratio"], 1)]
    return {"every": {"n": len(far), "r2": [round(min(wide), 3), round(max(wide), 3)], "inc": round(fit_incumbent(every), 1)}, "years": years, "n": len(ps), "inc": round(fit_incumbent(ps), 1), "inc_ci": [round(v, 1) for v in boot(lambda i: fit_incumbent(ps, i), len(ps), rng)], "lasting": lasting,
            "keep": {"n": len(ks), "rho": round(rho, 2), "p": round(p, 2), "bins": bins, "median": round(float(np.median([r["share"] / r["list_share"] * 100 for r in ks])))},
            "error": {"n": len(err), "mean": round(float(np.mean(err)), 1), "max": round(max(err), 1)}}


def boot2(a, b, rng):
    """兩組相關係數的差與 95% 區間。"""
    c = lambda v: np.corrcoef(v.T)[0, 1]  # noqa: E731
    d = [c(a[rng.integers(0, len(a), len(a))]) - c(b[rng.integers(0, len(b), len(b))]) for _ in range(DRAWS)]
    return {"diff": round(round(float(c(a)), 2) - round(float(c(b)), 2), 2), "ci": [round(float(q), 2) for q in np.percentile(d, [2.5, 97.5])]}


KINDS = ("duel", "third", "miss")
TYPE = {"duel": "兩大黨對決", "third": "兩大黨都有人選，另有人得票一成以上", "miss": "國民黨或民進黨沒有提名"}


def main():
    t = table()
    add_extra(t)
    parties = sorted({r["party"] for r in t}, key=lambda p: (p not in BIG, -sum(r["party"] == p for r in t), p))
    x1 = lambda v: None if v is None else round(v, 1)  # noqa: E731
    votes = {y: town_votes(y) for y in YEARS}
    dist = {}
    for r in t:
        i = r["info"]
        d = dist.setdefault((r["year"], r["dist"]), {"y": r["year"], "c": r["county"], "d": r["district"], "k": KINDS.index(r["kind"]), "e": int(r["estimated"]), "m": round(r["margin"], 2), "v": r["total"], "q": round(r["ratio"], 2), "u": int(not electorate.alike(r["ratio"], 1)), "p": [], "no": []})
        d["p"].append([r["name"], parties.index(r["party"]), r["votes"], None if r["list_share"] is None else round(r["list_share"], 2), x1(r["extra"]), int(r["won"]), int(r["incumbent"])])
        d["no"].append((r["cand_no"], r["party"], r["list_share"] is not None))
    for (y, d), out in dist.items():
        i = next(r["info"] for r in t if r["year"] == y and r["dist"] == d)
        no = out.pop("no")
        out["t"] = [[name, int(cut), n, [votes[y][key, d][c] for c, _, _ in no], [round(pr.get(p, 0), 1) if own else None for _, p, own in no]]
                    for name, (cut, n, pr, key) in sorted(i["towns"].items(), key=lambda q: -q[1][1])]
    data = {"parties": parties, "dist": list(dist.values()), "stats": stats(t)}
    (ROOT / "site" / "personal-vote-data.js").write_text("window.PERSONAL=" + json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + ";\n", encoding="utf-8", newline="\n")
    with open(PROCESSED / "leg_cands.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["投票日", "縣市", "選區", "候選人", "政黨", "得票", "得票率", "政黨票得票率", "個人票差", "當選", "現任", "選區類型", "政黨票分法"])
        for r in t:
            w.writerow([YEARS[r["year"]], r["county"], r["no"] or 1, r["name"], r["party"], r["votes"], f"{r['share']:.2f}", *("" if r[k] is None else f"{r[k]:.2f}" for k in ("list_share", "gap")),
                        "是" if r["won"] else "否", "是" if r["incumbent"] else "否", TYPE[r["kind"]], "估計" if r["estimated"] else "直接加總"])
    print("personal-vote-data.js", (ROOT / "site" / "personal-vote-data.js").stat().st_size // 1024, "KB；候選人", len(t), "位")
    print(json.dumps(data["stats"], ensure_ascii=False))


if __name__ == "__main__":
    main()
