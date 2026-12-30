"""得票集中度：集中度、重疊的定義，選民範圍的檢查，輸出跟原始票數一致。"""
import csv
import json
import re

import numpy as np
import pytest

import build_turf as m
import electorate
from paths import ROOT

D = json.loads(re.sub(r"^window\.TURF=|;\s*$", "", (ROOT / "site" / "turf-data.js").read_text(encoding="utf-8")))


def test_even_and_single_place():
    """到處一樣是 0；全部集中在一個地方，等於 1 減那裡的占比（最小的地方就是上限）。"""
    w = np.array([500, 300, 200])
    assert m.spread(w * 3, w) == 0 and m.kl(w * 3, w) == pytest.approx(0)
    assert m.spread([0, 0, 7], w) == pytest.approx(.8) and m.kl([0, 0, 7], w) == pytest.approx(np.log(5))


def test_overlap_ends():
    assert m.overlap([5, 0, 0], [0, 2, 9]) == pytest.approx(0) and m.overlap([1, 2, 3], [10, 20, 30]) == pytest.approx(1)


def test_electorate_blocks_unlike_ballots():
    """台東那種政黨票多四成的地方一定要擋下來，兩個方向都擋；沒有東西可以比也算失敗。"""
    assert electorate.require([("甲里", 1000, 1020), ("乙里", 1000, 950)]) == 2
    for bad in ([("甲里", 1000, 1020), ("台東", 1000, 1440)], [("丙", 1440, 1000)], [("丁", 0, 10)], []):
        with pytest.raises(SystemExit):
            electorate.require(bad)


def test_every_cross_ballot_script_uses_the_check():
    """同時讀區域立委與政黨票的得票檔、拿來相減的程式，都要用 electorate。新的程式沒用就會失敗。"""
    ok = {"build_seats.py", "build_site.py", "build_profile.py", "prepare_legislator.py", "fetch_legislator.py", "fetch_village_map.py"}  # 只下載、分開列或加總，沒有把兩張票相減
    for f in (ROOT / "src").glob("*.py"):
        s = f.read_text(encoding="utf-8")
        both = re.search(r"\bL1\b|village_district", s) and re.search(r"\bL4\b|village_pv", s)
        assert not both or f.name in ok or "electorate." in s, f"{f.name} 用到兩張票，要先過 electorate"


def test_rows_add_up():
    P = D["parties"]
    for _k, _y, c, no, seats, units, total, cands, name in D["dist"]:
        assert len(units) == len(total) >= 3 and name == f"{c}第{no}選區"
        assert (sum(np.array(x[2]) for x in cands) <= np.array(total)).all()
        for _who, p, v, share, d, _won, _inc in cands:
            assert share >= m.LEAST - .05 and abs(sum(v) / sum(total) * 100 - share) < .06 and abs(m.spread(v, total) * 100 - d) < .06 and P[p]
        assert sum(x[5] for x in cands) <= seats


def test_all_rounds_present():
    """兩種選舉各五屆都在，選區數跟統計一致。"""
    seen = {(d[0], d[1]) for d in D["dist"]}
    assert seen == {("T", y) for y in (2010, 2014, 2018, 2022, 2026)} | {("L", y) for y in m.LEG}
    assert D["stats"]["n"]["T1"][0] + D["stats"]["n"]["S"][0] + D["stats"]["n"]["L"][0] == len(D["dist"])


def test_near_pairs_are_mirrored():
    """同一區的兩位互減，每個里剛好一正一負；台南第 5 選區兩張票選民不同，不能出現。"""
    by = {}
    for c in D["near"]:
        by.setdefault(c[0], []).append({v: e for v, _, e in c[5]})
    assert all(len(p) == 2 and all(abs(p[0][v] + p[1][v]) < .11 for v in p[0]) for p in by.values())
    assert "台南市第5選區" in D["stats"]["left"] and "台南市第5選區" not in by


def test_csv_matches_page():
    rows = list(csv.DictReader((ROOT / "site" / "download" / "candidate_concentration.csv").open(encoding="utf-8-sig")))
    assert len(rows) == sum(len(d[7]) for d in D["dist"]) and sum(int(r["得票"]) for r in rows) == sum(sum(c[2]) for d in D["dist"] for c in d[7])


def test_comeback_keeps_the_badly_beaten_and_splits_same_names():
    """四年後跌破 3% 的人仍然算落選；同名但出生年不同的人不能配對。"""
    a, b, c = ("甲", "1960", "1"), ("乙", "1961", "1"), ("丙", "1962", "2")
    ds = [{"kind": "T", "y": 2018, "now": "某縣", "cands": [{"who": a, "won": True, "d": .1}, {"who": b, "won": True, "d": .2}, {"who": c, "won": True, "d": .3}, {"who": ("丁", "1963", "1"), "won": False, "d": .4}]}]
    later = {(2022, "某縣"): {a: False, b: True, ("丙", "1980", "2"): True, ("丁", "1963", "1"): True}}  # 甲這屆得票太少，不在 ds 裡
    got = m.comeback(ds, later)
    assert np.allclose(got[False], [10]) and np.allclose(got[True], [20])
    assert m.comeback(ds, {}) == {True: [], False: []}


@pytest.mark.skipif(not (m.RAW / "council").exists(), reason="沒有原始檔")
def test_everyone_includes_small_candidates():
    """追蹤四年後用的名單，要有得票不到 3% 的人，人數等於那一屆的全部區域議員候選人。"""
    who = m.everyone()
    rs = [(m.ROUND[d["date"]], d["now"], m.person(r)) for d in m.districts() if d["kind"] == "T1" and d["date"] in m.ROUND for r in d["cands"]]
    assert sum(map(len, who.values())) == len(set(rs)) > sum(len(d["cands"]) for d in m.council())


def test_no_birth_year_in_output():
    text = (ROOT / "site" / "turf-data.js").read_text(encoding="utf-8")
    assert "birth" not in text and '"who"' not in text
