"""政治職涯頁 → site/careers-data.js 與 data/processed/council_turnover.csv。用法：python src/build_careers.py（約 20 秒）

把 1994–2026 年每一次參選串成人：總統、縣市長、區域與原住民立委、縣市議員、村里長（2010 年起）。
  同一個人  名字（去掉空白、標點與羅馬拼音，異體字統一）＋出生年＋性別都一樣。中選會的候選人編號每屆重編，不能用。
            出生年只在這支程式裡比對用，不寫進任何產出檔；tests/test_careers.py 會檢查。
  寧可漏    同一天在兩個地方參選，一定是不同人：那組名字只在同縣市裡串，不跨縣市。
            村里長人數多、撞名機會大，只有跟同縣市的其他層級才串；串了會變成同一天選兩種的，也不串。
            改名、寫法不同、出生年登記不同的人會漏掉。沒有不分區立委，也沒有補選與遞補。
  換跑道    同一人相鄰兩次參選不同層級。當時的身分：
              mid 任期中途、end 任期剛滿（下一屆投票日前後 100 天）、out 沒有在任（上一次落選，或已經卸任）。
  換黨      總統到議員，同一人相鄰兩次參選的推薦政黨不同。村里長多半無黨籍，不算。
  得票變化  議員，同縣市連續兩屆。得票＝自己的票 ÷（選區總票 ÷ 應選名額），100 就是剛好一席的票。
            換黨的人的變化，減掉「同一屆、原本同黨、上次同樣當選或落選、沒有換黨」的人的平均變化。縣市整個一起重抽。
"""
import csv
import json
import unicodedata
from collections import Counter, defaultdict
from datetime import date as day
from itertools import pairwise

import numpy as np

from build_gender import HEADS, LEGS, one_each
from build_local import districts, mark
from build_personal import DPP, KMT, NONE, rows
from cec_rows import rows_of
from paths import PROCESSED, RAW, ROOT
from prepare_ref import to_current
from prepare_town import norm
from prepare_village import V, code_to_county
from registry import m_cycle

OUT = ROOT / "site" / "careers-data.js"
LEVELS = "VTLCP"
PARTIES = [KMT, DPP, NONE, "親民黨", "新黨", "台灣團結聯盟", "台灣民眾黨", "時代力量", "其他政黨"]
SAME_PARTY = {"基進側翼": "台灣基進"}  # 改名，不算換黨
VARIANT = str.maketrans("峯栢姗羣臺温恒銹綉", "峰柏姍群台溫恆鏽繡")
GAP = {"V": 3.5, "T": 3.5, "C": 3.5, "L": 2.5, "P": 3.5}  # 同一層級的下一屆至少隔幾年（直轄市與縣市曾經差一年投票）
DRAWS = 4000


def plain(name: str) -> str:
    """只留漢字：去掉空白、間隔號、羅馬拼音。全是拼音的名字照原樣。"""
    n = unicodedata.normalize("NFKC", name).translate(VARIANT)
    return "".join(c for c in n if ord(c) > 0x2E7F and not unicodedata.category(c).startswith("P")) or n.strip()


def record(level: str, date: str, county: str, r: dict, won: bool, **more) -> dict:
    year = str(r["cand_birthyear"] or "").strip()
    party = SAME_PARTY.get(r["party_name"], r["party_name"])
    return {"level": level, "date": date, "county": county, "key": (plain(r["cand_name"]), year, r["cand_sex"]) if year.isdigit() and int(year) > 1900 else None,
            "name": r["cand_name"].strip(), "party": party, "won": won, **more}


def candidates() -> list[dict]:
    out = []
    for f in sorted((RAW / "more").glob("P0_tickets_*.json")):
        best = one_each([r for r in rows_of(f) if (r["is_vice"] or "").strip() != "Y"])
        out += [record("P", f.stem[-10:], "", r, mark(r) == "*") for r in best]
    redo = rows_of(RAW / "mayor_chiayi_redo_2022.json")
    for f in sorted((RAW / "history").glob("C[12]_*.json")):
        date = f.stem[3:]
        rs = [r for r in rows_of(f) if not (date == "2022-11-26" and norm(r["area_name"]) == "嘉義市")] + (list(redo) if f.stem == "C2_2022-11-26" else [])
        out += [record("C", date, to_current(r["area_name"]), r, mark(r) == "*") for r in rs]
    names = json.loads((RAW / "legislator" / "county_names.json").read_text(encoding="utf-8"))
    for date in LEGS:
        for kind, theme in (("L1", "A"), ("L2", "N"), ("L3", "N")):
            for r in one_each(list(rows(RAW / "legislator" / f"{kind}_{date}", theme))):
                out.append(record("L", date, to_current(names[f"L1_{date}"][f"{r['prv_code']}_{r['city_code']}"]) if kind == "L1" else "", r, mark(r) != ""))
    for d in districts():
        whole = sum(r["ticket_num"] for r in d["cands"])
        out += [record("T", d["date"], to_current(d["county"]), r, r["cand_id"] in d["won"], cycle=m_cycle(d["date"]), kind=d["kind"], share=r["ticket_num"] / whole * d["n"] * 100 if whole else None, now=r["is_current"] == "Y") for r in d["cands"]]
    for date in HEADS:
        names_v = code_to_county(date)
        for f in sorted((V / f"hist_{date}").glob("tickets_*.json")):
            if (code := f.stem.removeprefix("tickets_")) in names_v:
                out += [record("V", date, to_current(names_v[code]), r, mark(r) in ("*", "!")) for r in rows_of(f)]
    return out


def clash(rs: list[dict]) -> bool:
    return len({r["date"] for r in rs}) < len(rs)


def link(rs: list[dict]) -> tuple[list[list[dict]], dict]:
    """→ (每個人的參選紀錄，依日期排；{撞名幾組、村里長不串幾組、沒有出生年幾筆})。"""
    up, low, alone = defaultdict(list), defaultdict(list), []
    for r in rs:
        if r["key"] is None:
            alone.append([r])
        elif r["level"] == "V":
            low[r["key"], r["county"]].append(r)
        else:
            up[r["key"]].append(r)
    people, note = {}, {"same": 0, "village": 0, "blank": len(alone)}
    for k, g in up.items():
        if not clash(g):
            people[k, None] = g
            continue
        note["same"] += 1
        by = defaultdict(list)
        for r in g:
            by[r["county"]].append(r)
        for c, x in by.items():  # 撞名：只在同縣市裡串；同縣市也撞就完全不串
            if clash(x):
                alone += [[r] for r in x]
            else:
                people[k, c] = x
    for (k, c), g in low.items():
        if clash(g):
            note["village"] += 1
            alone += [[r] for r in g]
            continue
        one = next((people[x] for x in ((k, None), (k, c)) if x in people and any(r["county"] == c for r in people[x])), None)
        if one is not None and not clash(one + g):
            one += g
        else:
            note["village"] += one is not None
            people[k, c, "V"] = g
    return [sorted(p, key=lambda r: r["date"]) for p in people.values()] + alone, note


def years(a: str, b: str) -> float:
    return (day.fromisoformat(b) - day.fromisoformat(a)).days / 365.25


def status(p: list[dict], i: int, dates: dict[str, list[str]]) -> tuple[str, int]:
    """第 i 次參選之後、下一次參選時的身分；連續當選同一層級幾屆。"""
    a, b = p[i], p[i + 1]
    run = 0
    while i - run >= 0 and p[i - run]["level"] == a["level"] and p[i - run]["won"]:
        run += 1
    if not a["won"]:
        return "out", 0
    end = next((d for d in dates[a["level"]] if years(a["date"], d) >= GAP[a["level"]]), None)
    late = 1 if end is None else years(end, b["date"]) * 365.25
    if end is None or late < -100:
        return "mid", run
    return ("end", run) if late <= 100 else ("out", run)


def local(a: dict, b: dict) -> bool:
    """名單上只列同縣市的，或有一次是總統、原住民立委（沒有縣市）；跨縣市撞名的機會比較大。"""
    return a["county"] == b["county"] or not a["county"] or not b["county"]


def turnover(ps: list[list[dict]]) -> tuple[list[str], dict]:
    """{縣市: 每屆 [席次, 上屆當選又當選, 以前當過回來的, 選過沒上的, 第一次選的, 上屆當選人, 其中再選的, 連續屆數合計]}"""
    cycles = sorted({r["cycle"] for p in ps for r in p if r["level"] == "T"})
    out: dict = defaultdict(lambda: [[0] * 8 for _ in cycles])
    for p in ps:
        by = defaultdict(dict)
        for r in p:
            if r["level"] == "T":
                by[r["county"]][cycles.index(r["cycle"])] = r["won"]
        for c, h in by.items():
            for n, won in h.items():
                x = out[c][n]
                if h.get(n - 1):
                    x[6] += 1
                if won and n + 1 < len(cycles):
                    out[c][n + 1][5] += 1
                if won:
                    run = next(k for k in range(1, 99) if not h.get(n - k))
                    x[0] += 1
                    x[7] += run
                    x[1 if run > 1 else 2 if any(w for m, w in h.items() if m < n) else 3 if any(m < n for m in h) else 4] += 1
    return cycles, dict(out)


def effects(ps: list[list[dict]], cycles: list[str]) -> list[dict]:
    """議員同縣市連續兩屆，換黨的人得票變化減掉條件相同、沒換黨的人。"""
    d = []
    for p in ps:
        t = [r for r in p if r["level"] == "T" and r["kind"] == "T1" and r["share"]]
        d += [(a["party"], b["party"], cycles.index(a["cycle"]), a["won"], b["share"] - a["share"], a["county"]) for a, b in pairwise(t) if a["county"] == b["county"] and cycles.index(b["cycle"]) - cycles.index(a["cycle"]) == 1]
    out = []
    for f in PARTIES[:-1]:
        stay = [x for x in d if x[0] == f == x[1]]
        for t in PARTIES[:-1]:
            move = [x for x in d if x[0] == f and x[1] == t and f != t]
            if len(move) < 20:
                continue
            value = lambda m, s: float(np.mean([x[4] - s[x[2], x[3]] for x in m if (x[2], x[3]) in s])) if m else np.nan
            mean = lambda s: {k: np.mean(v) for k, v in group(s).items()}
            counties = sorted({x[5] for x in move + stay})
            mv, st = {c: [x for x in move if x[5] == c] for c in counties}, {c: [x for x in stay if x[5] == c] for c in counties}
            rng, b = np.random.default_rng(85), []
            for _ in range(DRAWS // 4):
                pick = [counties[i] for i in rng.integers(0, len(counties), len(counties))]
                b.append(value([x for c in pick for x in mv[c]], mean([x for c in pick for x in st[c]])))
            used = [x for x in move if (x[2], x[3]) in mean(stay)]
            out.append({"f": PARTIES.index(f), "t": PARTIES.index(t), "n": len(used), "raw": round(float(np.mean([x[4] for x in used])), 1), "d": [round(float(v), 1) for v in (value(move, mean(stay)), *np.nanpercentile(b, [2.5, 97.5]))]})
    return out


def group(s: list[tuple]) -> dict:
    g = defaultdict(list)
    for x in s:
        g[x[2], x[3]].append(x[4])
    return g


def main() -> None:
    rs = candidates()
    ps, note = link(rs)
    dates = {lv: sorted({r["date"] for r in rs if r["level"] == lv}) for lv in LEVELS}
    known = {id(p) for p in ps if any(r["won"] and r["level"] != "V" for r in p)}  # 名單只列當選過議員以上的人
    side = lambda x: x if x in PARTIES else PARTIES[-1]
    ladder: dict = defaultdict(lambda: [0, 0])
    moves, switch, cases = Counter(), defaultdict(lambda: [0, 0, 0]), []
    for p in ps:
        for i, (a, b) in enumerate(pairwise(p)):
            if a["level"] != b["level"]:
                s, run = status(p, i, dates)
                c = ladder[a["level"], b["level"], s + ("2" if s == "end" and run > 1 else "")]
                c[0] += 1
                c[1] += b["won"]
                moves[a["level"], b["level"]] += 1
        top = [r for r in p if r["level"] != "V"]
        for a, b in pairwise(top):
            jump, turn = a["level"] != b["level"], a["party"] != b["party"]
            if turn:
                c = switch[PARTIES.index(side(a["party"])), PARTIES.index(side(b["party"]))]
                c[0] += 1
                c[1] += a["won"]
                c[2] += b["won"]
            if (jump or turn) and id(p) in known and local(a, b):
                cases.append([b["name"], *(v for r in (a, b) for v in (int(r["date"][:4]), LEVELS.index(r["level"]), r["county"], PARTIES.index(side(r["party"])), int(r["won"])))])
    cycles, council = turnover(ps)
    fx = effects(ps, cycles)
    cases.sort(key=lambda c: (-c[6], c[7], c[0]))
    total = [[sum(council[c][n][k] for c in council) for k in range(8)] for n in range(len(cycles))]
    nT = [r for p in ps for r in p if r["level"] == "T"]
    people = Counter("".join(sorted({r["level"] for r in p}, key=LEVELS.index)) for p in ps)
    with open(PROCESSED / "council_turnover.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["縣市", "屆次", "席次", "連任", "回鍋", "選過沒上", "第一次選", "上屆當選人", "其中再選", "連續屆數合計"])
        for c in sorted(council):
            w.writerows([c, cycles[n], *x] for n, x in enumerate(council[c]) if n and x[0])
    x = {"parties": PARTIES, "people": len(ps), "runs": len(rs), "note": note, "count": {lv: sum(r["level"] == lv for r in rs) for lv in LEVELS}, "multi": sum(n for k, n in people.items() if len(k) > 1),
         "ladder": [[LEVELS.index(a), LEVELS.index(b), s, *v] for (a, b, s), v in sorted(ladder.items())], "switch": [[a, b, *v] for (a, b), v in sorted(switch.items())], "fx": fx, "cycles": cycles, "council": {"": total, **{c: council[c] for c in sorted(council)}}, "cases": cases}
    OUT.write_text("window.CAREERS=" + json.dumps(x, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8", newline="\n")
    print(f"{OUT.name}：{OUT.stat().st_size // 1024} KB；{len(rs)} 次參選 {len(ps)} 人，{note}，跨層級 {x['multi']} 人，名單 {len(cases)} 筆")
    print(*sorted(moves.items(), key=lambda m: -m[1]), sep=" ")
    print(*x["ladder"], sep=" ")
    print(*x["switch"], sep=" ")
    print(*fx, sep="\n")
    print(*zip(cycles, total), sep="\n")
    y = Counter((r["cycle"], r["now"]) for r in nT)
    print("中選會標現任的議員候選人", {c: y[c, True] for c in cycles}, "串到上屆當選的再選人數", [t[6] for t in total])


if __name__ == "__main__":
    main()
