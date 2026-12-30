"""女性參政頁：男女加起來等於總席次、保障名額跟地方政治頁一樣、下載檔跟頁面一樣、兩個統計用已知答案的假資料試過。"""
import csv
import json
import re

import numpy as np
import pandas as pd
import pytest

import build_gender as m
from paths import ROOT


def load(name):
    return json.loads(re.sub(r"^window\.\w+=|;\s*$", "", (ROOT / "site" / name).read_text(encoding="utf-8")))


D = load("gender-data.js")


def total(level, when):
    return np.sum(D["level"][level][when], axis=0)


def test_seats_add_up():
    """每一屆男女當選人加起來，等於那一屆應選的席次。"""
    assert {y: int(total("L", y)[2:].sum()) for y in D["level"]["L"]} == {"1995": 128, "1998": 176, "2001": 176, "2004": 176, **dict.fromkeys(("2008", "2012", "2016", "2020", "2024"), 79)}
    assert {y: int(total("C", y)[2:].sum()) for y in D["level"]["C"]} == {"1994": 2, "1997/98": 25, "2001/02": 25, "2005/06": 25, **dict.fromkeys(("2009/10", "2014", "2018", "2022", "2026"), 22)}
    for q in D["seats"]:
        assert total("T", q["y"])[2:].tolist() == [q["seats"] - q["women"], q["women"]]
    for n, y in enumerate(D["heads"]):
        assert np.sum(D["town"][n], axis=0).tolist() == [total("V", y)[3], total("V", y)[2:].sum()] == np.sum([k[n] for k in D["kind"].values()], axis=0).tolist()


def test_more_candidates_than_winners():
    """每個層級、屆次、政黨：當選人不會比候選人多。"""
    assert all(c[2] <= c[0] and c[3] <= c[1] for lv in D["level"].values() for cs in lv.values() for c in cs)


def test_quota_matches_local_power():
    """每屆的席次、女性、靠保障當選，跟地方政治頁一樣；一共 123 席。"""
    local = load("local-power-data.js")["c"]
    assert [[q["seats"], q["women"], q["up"]] for q in D["seats"]] == local["seats"] and [q["y"] for q in D["seats"]] == local["rounds"]
    assert sum(q["up"] for q in D["seats"]) == 123
    first = [0] * 8  # 區域選區的最高票是不是女性；只比不同票的選區
    for i, _, _, _, cands, *_ in local["area"]:
        first[i] += max(cands, key=lambda c: c[2])[3]
    assert first == [q["first"] for q in D["seats"]]


def test_download_matches_page():
    name = {"村里長": "V", "縣市議員": "T", "區域與原住民立委": "L", "縣市長": "C"}
    with open(ROOT / "site" / "download" / "gender_level.csv", encoding="utf-8-sig", newline="") as f:
        got = {(name[r["層級"]], r["屆次"], r["政黨"]): [int(r[c]) for c in ("男候選人", "女候選人", "男當選人", "女當選人")] for r in csv.DictReader(f)}
    assert got == {(lv, y, D["parties"][i]): c for lv, ys in D["level"].items() for y, cs in ys.items() for i, c in enumerate(cs) if any(c)}


def test_bad_sex_stops():
    t = m.Tally()
    t.add("V", "2026", m.KMT, "2", True)
    assert t["V", "2026"][m.KMT] == [0, 1, 0, 1]
    with pytest.raises(SystemExit):
        t.add("V", "2026", m.KMT, "", False)


def fake(women: float, base: float, seed: int, n: int = 600) -> pd.DataFrame:
    """女性多拿 women 點、被派到基本盤差 base 點的選區。"""
    r = np.random.default_rng(seed)
    f = r.integers(0, 2, n)
    d = pd.DataFrame({"year": r.choice([2008, 2012, 2016], n), "party": r.choice([m.KMT, m.DPP], n), "f": f, "base": r.normal(0, 6, n) + base * f, "inc": r.integers(0, 2, n), "opp": r.integers(0, 2, n), "place": [str(x) for x in r.integers(0, 73, n)]})
    d["list"] = d.base + 35
    d["share"] = 5 + .9 * d.list + 6 * d.inc - 4 * d.opp + women * f + (d.party == m.DPP) * 3 + r.normal(0, 4, n)
    return d


def test_known_answers():
    """女性多拿 3 點、選區難 4 點，兩個統計都要找得回來，而且不會互相搞混。"""
    for women, base in ((3, -4), (0, -4), (3, 0)):
        d = fake(women, base, 5)
        b, lo, hi = m.resample(d, m.bonus)
        assert lo < women < hi and abs(b - women) < 1
        g, lo, hi = m.resample(d, m.gap)
        assert lo < base < hi and abs(g - base) < 1.2


def test_story():
    """頁面上寫的話：兩黨都看不出把女性派到難選的選區；只有民進黨女性的得票差異看得出來。"""
    c = {x["p"]: x for x in D["cliff"]}
    assert all(x[k][1] <= 0 <= x[k][2] for x in c.values() for k in ("gap", "newgap"))
    assert c[m.DPP]["bonus"][1] > 0 and c[m.KMT]["bonus"][1] < 0 < c[m.KMT]["bonus"][2]
    assert c["both"]["n"] == c[m.KMT]["n"] + c[m.DPP]["n"] and c["both"]["f"] == c[m.KMT]["f"] + c[m.DPP]["f"]
    for p, b in D["bins"].items():
        assert sum(x[0] for x in b) == c[p]["newn"] and sum(x[1] for x in b) == c[p]["newf"]


def test_page_has_no_birth_year():
    """原始檔有出生年，產出的檔不能有。"""
    text = (ROOT / "site" / "gender-data.js").read_text(encoding="utf-8")
    assert "birth" not in text and not re.search(r"\b19[2-8]\d\b", text)
