"""村里明細：自造字還原、切片格式。"""
import pandas as pd
import pytest

import prepare_village_detail as pvd


def test_restore_uses_same_code_in_other_years():
    k = ("10_009", "010", "0001")
    got = pvd.restore({"2018-11-24": {k: "下廍里"}, "2022-11-26": {k: "下\ue02d里"}})
    assert got["2022-11-26"][k] == "下廍里"


def test_restore_same_private_char_differs_by_year():
    a, b = ("x", "1", "1"), ("x", "1", "2")
    got = pvd.restore({"2014": {a: "下\ue01d里", b: "磚\ue008里"}, "2018": {a: "下廍里", b: "磚磘里"}, "2022": {a: "下\ue02d里", b: "磚\ue008里"}})
    assert got["2014"] == got["2022"] == {a: "下廍里", b: "磚磘里"}


def test_restore_stops_when_unknown():
    with pytest.raises(SystemExit):
        pvd.restore({"2022": {("x", "1", "1"): "\ue099里"}})


def test_pack_marks_missing_and_tie():
    row = {"date": "d", "county": "甲縣", "town": "乙鄉", "tkey": "甲縣|乙鄉", "votes": 10, "cands": 2, "female": 0, "margin": 1}
    df = pd.DataFrame([
        {**row, "cyc": "2018", "village": "一村", "party": "A", "pct": 60.0, "status": "win"},
        {**row, "cyc": "2022", "village": "一村", "party": None, "pct": 50.0, "status": "tie"},
        {**row, "cyc": "2022", "village": "二村", "party": "A", "pct": 100.0, "cands": 1, "margin": None, "status": "win"},
    ])
    x = pvd.pack(df)["甲縣"]
    t = x["towns"]["甲縣|乙鄉"]
    assert t["v"] == ["一村", "二村"]
    assert t["r"] == {"2018": [[0, 60.0, 2, 0, 1], 0], "2022": [1, [0, 100.0, 1, 0, None]]}
