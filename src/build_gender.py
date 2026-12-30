"""女性參政頁 → site/gender-data.js 與 data/processed/gender_level.csv。用法：python src/build_gender.py（約 20 秒；要先跑 cartogram.py）

一、里長、議員、區域與原住民立委、縣市長的男女候選人與當選人，依政黨。性別用中選會的 cand_sex，每一筆都要是 1 或 2，不然就停。
二、議員的婦女保障名額：拿掉「得票在應選名額之外、靠保障當選」的人之後，女性還有幾席。當選人與保障名額用 build_local.py 還原好的。
    只換掉那幾席，其他都不變；沒有保障名額的話政黨的提名也會不一樣，所以這不是「沒有這個制度會怎樣」。
三、區域立委 2008–2024，國民黨與民進黨提名的人：
    險區  政黨票基本盤＝該黨在選區的政黨票得票率 − 該黨當屆在所有選區的平均。女性減男性；負的表示女性被派到比較難的選區。
    選民  得票率 = 女性 + 政黨票得票率 + 自己是現任 + 對手有現任 + 屆別×政黨。看女性的係數。
    95% 區間：同一個選區（跨屆）整個一起重抽。政黨票跟立委票的選民範圍差一成以上的選區（花蓮、台東）不算。
"""
import csv
import json
from collections import Counter, defaultdict

import numpy as np
import pandas as pd

import electorate
from build_local import districts, mark
from build_personal import DPP, KMT, NONE, place, rows, table
from build_personal import YEARS as LEG
from cec_rows import rows_of
from datasets import DIST
from paths import PROCESSED, RAW, ROOT
from prepare_council import current
from prepare_town import norm, town_key
from prepare_village import V, code_to_county, first
from registry import m_cycle

OUT = ROOT / "site" / "gender-data.js"
PARTIES = [KMT, DPP, "台灣民眾黨", "時代力量", NONE, "其他政黨"]
HEADS = ("2010-11-27", "2014-11-29", "2018-11-24", "2022-11-26", "2026-11-28")
LEGS = ("1995-12-02", "1998-12-05", "2001-12-01", "2004-12-11", *LEG.values())
DRAWS = 4000
KIND = {"區": "區", "市": "鎮與縣轄市", "鎮": "鎮與縣轄市", "鄉": "鄉"}


class Tally(dict):
    """{(層級, 屆次): {政黨: [男候選, 女候選, 男當選, 女當選]}}"""

    def add(self, level: str, when: str, party: str, sex: str, won: bool) -> None:
        if sex not in ("1", "2"):
            raise SystemExit(f"{level} {when}：性別欄位是 {sex!r}")
        c = self.setdefault((level, when), {p: [0, 0, 0, 0] for p in PARTIES})[party if party in PARTIES else PARTIES[-1]]
        c[int(sex) - 1] += 1
        c[int(sex) + 1] += won


def one_each(rs: list[dict]) -> list[dict]:
    """跨鄉鎮的選區同一人有好幾列，留票最多的那一列（整個選區的合計）。"""
    best: dict = {}
    for r in rs:
        if r["cand_id"] not in best or r["ticket_num"] > best[r["cand_id"]]["ticket_num"]:
            best[r["cand_id"]] = r
    return list(best.values())


def mayors(t: Tally) -> None:
    redo = rows_of(RAW / "mayor_chiayi_redo_2022.json")  # 2022 年嘉義市有候選人過世，延後投票；用重新投票的名單
    for f in sorted((RAW / "history").glob("C[12]_*.json")):
        date = f.stem[3:]
        rs = [r for r in rows_of(f) if not (date == "2022-11-26" and norm(r["area_name"]) == "嘉義市")] + (list(redo) if f.stem == "C2_2022-11-26" else [])
        areas = Counter(norm(r["area_name"]) for r in rs if mark(r) == "*")
        if set(areas) != {norm(r["area_name"]) for r in rs} or max(areas.values()) > 1:
            raise SystemExit(f"{f.stem}：有縣市的當選人不是剛好一位")
        for r in rs:
            t.add("C", m_cycle(date) or date[:4], r["party_name"], r["cand_sex"], mark(r) == "*")


def legislators(t: Tally) -> None:
    for date in LEGS:
        for kind, theme, seats in (("L1", "A", {"1995": 122, "1998": 168, "2001": 168, "2004": 168}.get(date[:4], 73)), ("L2", "N", 3 if date[:4] == "1995" or date >= "2008" else 4), ("L3", "N", 3 if date[:4] == "1995" or date >= "2008" else 4)):
            rs = one_each(list(rows(RAW / "legislator" / f"{kind}_{date}", theme)))
            if sum(mark(r) != "" for r in rs) != seats:
                raise SystemExit(f"立委 {kind} {date}：當選 {sum(mark(r) != '' for r in rs)} 人，應該是 {seats}")
            for r in rs:
                t.add("L", date[:4], r["party_name"], r["cand_sex"], mark(r) != "")


def heads(t: Tally, keys: list[str]) -> list:
    """順便算每個鄉鎮：{屆次: [女里長, 有當選人的村里]}。"""
    at, towns = {k: i for i, k in enumerate(keys)}, [[[0, 0] for _ in keys] for _ in HEADS]
    for n, date in enumerate(HEADS):
        folder, names = V / f"hist_{date}", code_to_county(date)
        for f in sorted(folder.glob("tickets_*.json")):
            code = f.stem.removeprefix("tickets_")
            if code not in names or not (county := current(names[code], date)):
                continue
            town = {r["dept_code"]: town_key(county, norm(r["area_name"])) for r in first(folder / f"profiles_{code}.json")}
            for r in rows_of(f):
                won = mark(r) in ("*", "!")
                t.add("V", date[:4], r["party_name"], r["cand_sex"], won)
                if won:
                    x = towns[n][at[f"{county}/{town[r['dept_code']]}"]]
                    x[0] += r["cand_sex"] == "2"
                    x[1] += 1
    return towns


def council(t: Tally, ds: list[dict]) -> list[dict]:
    """每屆 {席次, 女性, 靠保障, 區域選區數, 女性是最高票的選區數}。"""
    out: dict = defaultdict(Counter)
    for d in ds:
        when = m_cycle(d["date"])
        out[when].update(seats=d["n"], women=d["women"], up=len(d["up"]))
        for r in d["cands"]:
            t.add("T", when, r["party_name"], r["cand_sex"], r["cand_id"] in d["won"])
        if d["kind"] == "T1":
            out[when].update(areas=1, first=d["cands"][0]["cand_sex"] == "2")
    return [{"y": y, **{k: int(c[k]) for k in ("seats", "women", "up", "areas", "first")}} for y, c in sorted(out.items())]


def nominees() -> pd.DataFrame:
    """2008–2024 區域立委，國民黨與民進黨提名的人。"""
    sex = {(y, r["prv_code"], r["city_code"], r["area_code"], r["cand_no"]): r["cand_sex"] for y, date in LEG.items() for r in rows(RAW / "legislator" / f"L1_{date}", "A")}
    t = table()
    now = defaultdict(set)
    for r in t:
        if r["incumbent"]:
            now[r["year"], r["dist"]].add(r["cand_no"])
    base = {(y, p): np.mean([r["list_share"] for r in t if r["year"] == y and r["party"] == p]) for y in LEG for p in (KMT, DPP)}
    d = pd.DataFrame([{"year": r["year"], "party": r["party"], "f": int(sex[r["year"], *r["dist"], r["cand_no"]] == "2"), "list": r["list_share"], "base": r["list_share"] - base[r["year"], r["party"]], "share": r["share"], "won": int(r["won"]),
                       "inc": int(r["incumbent"]), "opp": int(bool(now[r["year"], r["dist"]] - {r["cand_no"]})), "place": "/".join(map(str, place(r))), "ok": electorate.alike(r["ratio"], 1)} for r in t if r["party"] in (KMT, DPP)])
    return d[d.ok].drop(columns="ok").reset_index(drop=True)


def resample(d: pd.DataFrame, fn, seed: int = 84) -> list[float]:
    """[估計值, 95% 區間下, 上]；同一個選區各屆一起抽。"""
    ids = list(d.groupby("place").indices.values())
    rng, a = np.random.default_rng(seed), {c: d[c].to_numpy() for c in d}
    b = [fn({c: v[ix] for c, v in a.items()}) for ix in (np.concatenate([ids[i] for i in rng.integers(0, len(ids), len(ids))]) for _ in range(DRAWS))]
    return [round(float(x), 2) for x in (fn(a), *np.nanpercentile(b, [2.5, 97.5]))]


def gap(a: dict) -> float:
    """女性的基本盤平均減男性的。"""
    f = a["f"] == 1
    return a["base"][f].mean() - a["base"][~f].mean() if f.any() and (~f).any() else np.nan


def bonus(a: dict) -> float:
    """控制基本盤、現任、對手現任、屆別×政黨之後，女性的得票率差幾個百分點。"""
    cell = a["year"] * 10 + (a["party"] == DPP)
    x = np.column_stack([a["f"], a["list"], a["inc"], a["opp"], *(cell == c for c in np.unique(cell))]).astype(float)
    return np.linalg.lstsq(x, a["share"], rcond=None)[0][0]


def main() -> None:
    g = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))["nation"]
    vb = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))["vb"]
    keys, t = sorted(g), Tally()
    towns = heads(t, keys)
    seats = council(t, districts())
    legislators(t)
    mayors(t)
    kind = [KIND[g[k]["n"][-1]] for k in keys]
    groups = {k: [[sum(x[j] for x, q in zip(y, kind) if q == k) for j in (0, 1)] for y in towns] for k in dict.fromkeys(KIND.values())}
    d = nominees()
    cliff = []
    for label, q in (("both", d), (KMT, d[d.party == KMT]), (DPP, d[d.party == DPP])):
        q = q.reset_index(drop=True)
        new = q[q.inc == 0].reset_index(drop=True)
        cliff.append({"p": label, "n": len(q), "f": int(q.f.sum()), "gap": resample(q, gap), "newn": len(new), "newf": int(new.f.sum()), "newgap": resample(new, gap), "bonus": resample(q, bonus)})
        print(cliff[-1])
    bins = {}
    for p in (KMT, DPP):
        q = d[(d.party == p) & (d.inc == 0)]
        order = np.array_split(q.sort_values(["base", "year", "place"]).index, 5)
        bins[p] = [[len(i), int(q.f[i].sum()), round(float(q.base[i].min()), 1), round(float(q.base[i].max()), 1)] for i in order]
        print(p, bins[p])
    level = {lv: {y: list(c.values()) for (a, y), c in sorted(t.items()) if a == lv} for lv in "VTLC"}
    with open(PROCESSED / "gender_level.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["層級", "屆次", "政黨", "男候選人", "女候選人", "男當選人", "女當選人"])
        for lv, name in (("V", "村里長"), ("T", "縣市議員"), ("L", "區域與原住民立委"), ("C", "縣市長")):
            for y, cs in level[lv].items():
                w.writerows([name, y, p, *c] for p, c in zip(PARTIES, cs) if any(c))
                s = np.sum(cs, axis=0)
                print(name, y, f"候選 {s[0] + s[1]} 女 {s[1] / (s[0] + s[1]):.1%}，當選 {s[2] + s[3]} 女 {s[3] / (s[2] + s[3]):.1%}；當選率 男 {s[2] / s[0]:.1%} 女 {s[3] / max(s[1], 1):.1%}")
    print(*seats, groups, sep="\n")
    x = {"parties": PARTIES, "level": level, "seats": seats, "heads": [h[:4] for h in HEADS], "towns": [[k, g[k]["n"]] for k in keys], "shape": [g[k]["d"] for k in keys], "vb": vb, "town": towns, "kind": groups, "cliff": cliff, "bins": bins}
    OUT.write_text("window.GENDER=" + json.dumps(x, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8", newline="\n")
    print(f"{OUT.name}：{OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
