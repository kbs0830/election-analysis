"""政治職涯頁：不外流出生年、同名的人不會被串在一起、串人的規則用假資料試過、每一屆的席次對得起來。"""
import csv
import json
import re

import numpy as np
import pytest

import build_careers as m
from paths import RAW, ROOT

FILES = ("site/careers-data.js", "site/careers.html", "site/download/council_turnover.csv")
need_raw = pytest.mark.skipif(not (RAW / "history").exists(), reason="沒有原始檔")


def load(name):
    return json.loads(re.sub(r"^window\.\w+=|;\s*$", "", (ROOT / "site" / name).read_text(encoding="utf-8")))


D = load("careers-data.js")


def test_no_birth_year():
    """產出檔不能有出生年或年齡：沒有這些欄位，數字裡也沒有 1994 年以前的年份。"""
    for f in FILES:
        text = (ROOT / f).read_text(encoding="utf-8-sig")
        assert "birth" not in text.lower() and "cand_" not in text
    rest = json.dumps({k: v for k, v in D.items() if k != "council"})  # 議會那一塊全是人數與屆數的合計，會剛好長得像年份
    assert not re.search(r"(?<![\d.])(19[0-8]\d|199[0-3])(?!\d)", rest)
    assert {len(c) for c in D["cases"]} == {11}
    for c in D["cases"]:  # 名字、（年、職位、縣市、政黨、當選）兩次；除了投票年沒有別的年份
        assert 1994 <= c[1] <= c[6] <= 2026 and c[2] in range(1, 5) and c[7] in range(1, 5) and c[5] in (0, 1) and c[10] in (0, 1)


@need_raw
def test_birth_year_not_next_to_name():
    """拿原始檔的出生年對：名單裡沒有任何一筆帶著本人的出生年。"""
    born = {r["name"]: int(r["key"][1]) for r in m.candidates() if r["key"] and r["level"] != "V"}
    assert not [c[0] for c in D["cases"] if born.get(c[0]) in c[1:]]


def rec(name="甲", year="1960", sex="1", level="T", date="2014-11-29", county="台北市", won=True, party=m.KMT):
    return {"level": level, "date": date, "county": county, "key": (name, year, sex), "name": name, "party": party, "won": won}


def groups(*rs):
    return sorted(len(p) for p in m.link(list(rs))[0])


def test_link_rules():
    later = "2018-11-24"
    assert groups(rec(), rec(date=later)) == [2]
    assert groups(rec(), rec(date=later, year="1961")) == [1, 1]  # 出生年不同
    assert groups(rec(), rec(date=later, sex="2")) == [1, 1]
    assert groups(rec(), rec(date="2016-01-16", level="L", county="新北市")) == [2]  # 議員以上可以跨縣市
    # 同一天在兩個縣市：不跨縣市串，同縣市照樣串
    assert groups(rec(), rec(county="台中市"), rec(date=later), rec(date="2016-01-16", level="L", county="新北市")) == [1, 1, 2]
    # 村里長只跟同縣市的串
    assert groups(rec(), rec(level="V", date=later)) == [2]
    assert groups(rec(), rec(level="V", date=later, county="台中市")) == [1, 1]
    assert groups(rec(), rec(level="V")) == [1, 1]  # 同一天選議員又選里長，一定是兩個人
    blank = {**rec(), "key": None}
    assert groups(blank, {**blank, "date": later}) == [1, 1]  # 沒有出生年就不串


def test_plain_name():
    assert m.plain("宋雨蓁Nikar．Falong") == m.plain("宋雨蓁 Nikar‧Falong") == "宋雨蓁"
    assert m.plain("陳　杰") == "陳杰" and m.plain("瓦歷斯‧貝林") == "瓦歷斯貝林" and m.plain("戴瑋姗") == m.plain("戴瑋姍")


def test_status():
    dates = {"T": ["2014-11-29", "2018-11-24", "2022-11-26"], "L": ["2016-01-16", "2020-01-11"], "V": [], "C": [], "P": []}
    a, mid, end = rec(), rec(level="L", date="2016-01-16"), rec(level="C", date="2018-11-24")
    assert m.status([a, mid], 0, dates) == ("mid", 1) and m.status([a, end], 0, dates) == ("end", 1)
    assert m.status([a, rec(date="2018-11-24"), rec(level="C", date="2022-11-26")], 1, dates) == ("end", 2)
    assert m.status([a, rec(level="L", date="2020-01-11")], 0, dates)[0] == "out"  # 任期早就滿了
    assert m.status([rec(won=False), mid], 0, dates) == ("out", 0)


@need_raw
def test_same_name_same_election_never_merged():
    """同一屆同名同姓的候選人，沒有一組被當成同一個人；每一筆參選都剛好屬於一個人。"""
    rs = m.candidates()
    ps, _ = m.link(rs)
    who = {id(r): n for n, p in enumerate(ps) for r in p}
    assert len(who) == len(rs) == D["runs"] and len(ps) == D["people"]
    pairs = {}
    for r in rs:
        if r["level"] in "TL":
            pairs.setdefault((r["level"], r["date"], m.plain(r["name"])), []).append(r)
    same = {k: v for k, v in pairs.items() if len(v) > 1}
    assert sum(k[0] == "T" for k in same) >= 28 and sum(k[:2] == ("L", "2020-01-11") for k in same) == 2
    assert all(len({who[id(r)] for r in v}) == len(v) for v in same.values())
    assert all(len({r["date"] for r in p}) == len(p) for p in ps)


@need_raw
def test_against_official_incumbent_mark():
    """中選會標「現任」、這裡卻沒串到上屆當選的議員候選人：上屆同縣市不能有同名的當選人（有的話就是出生年登記不同，漏串了）。"""
    rs = [r for r in m.candidates() if r["level"] == "T"]
    cycles = sorted({r["cycle"] for r in rs})
    won = {(r["cycle"], r["county"], r["key"]) for r in rs if r["won"]}
    names = {(c, k, key[0]) for c, k, key in won if key}
    miss = [r["name"] for r in rs if r["now"] and r["key"] and (n := cycles.index(r["cycle"])) and (cycles[n - 1], r["county"], r["key"]) not in won and (cycles[n - 1], r["county"], r["key"][0]) in names]
    assert miss == []


def test_council_adds_up():
    seats = [s[0] for s in load("local-power-data.js")["c"]["seats"]]
    total = D["council"][""]
    assert [t[0] for t in total] == seats
    for c, rows in D["council"].items():
        for n, (all_, again, back, tried, new, before, ran, run) in enumerate(rows):
            assert all_ == again + back + tried + new and again <= ran <= before and run >= all_ + again
            assert n == 0 or before == rows[n - 1][0], c
    with open(ROOT / FILES[2], encoding="utf-8-sig", newline="") as f:
        got = [[r["縣市"], r["屆次"], *map(int, list(r.values())[2:])] for r in csv.DictReader(f)]
    assert got == [[c, D["cycles"][n], *x] for c, rows in D["council"].items() if c for n, x in enumerate(rows) if n and x[0]]


def test_switch_effect_known_answer():
    """換黨的人少拿 20 點，要找得回來；沒換黨的人整體上升 5 點不能算進去。"""
    r = np.random.default_rng(3)
    ps = []
    for n in range(900):
        move = n % 5 == 0
        a = {**rec(name=str(n), county=f"縣{n % 22}", won=bool(n % 2)), "kind": "T1", "cycle": "2014", "share": 80 + r.normal(0, 10)}
        ps.append([a, {**a, "date": "2018-11-24", "cycle": "2018", "party": m.NONE if move else m.KMT, "share": a["share"] + 5 - 20 * move + r.normal(0, 8)}])
    out, = m.effects(ps, ["2014", "2018"])
    assert (out["f"], out["t"], out["n"]) == (0, 2, 180) and out["d"][1] < -20 < out["d"][2] and abs(out["d"][0] + 20) < 2


def test_story():
    """頁面上寫的話：離開兩大黨改無黨籍的票變少，從無黨籍進兩大黨的變多。"""
    fx = {(f["f"], f["t"]): f["d"] for f in D["fx"]}
    assert fx[0, 2][2] < 0 and fx[1, 2][2] < 0 and fx[2, 0][1] > 0 and fx[2, 1][1] > 0
    n = {(a, b): k for a, b, k, *_ in D["switch"]}
    assert max(n, key=n.get) == (0, 2) and sorted(n.values())[-2] == n[2, 0]
