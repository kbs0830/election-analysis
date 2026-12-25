"""村里歷屆總統與 2024 政黨票：票數守恆、名稱寫法、界線調整的判斷。"""
import json
import math

import pytest

import slices
import village_history as h
from paths import ROOT

# 中選會公布的全國有效票
VALID = {"2012": 13_354_305, "2016": 12_284_970, "2020": 14_300_940, "pv": 13_776_736}


@pytest.fixture(scope="module")
def data():
    def read(name):
        t = (ROOT / "site" / "village" / name).read_text(encoding="utf-8")
        return json.loads(t[t.index(",") + 1:-2])
    return {c: (read(f"{code}.js"), read(f"{code}-p.js")) for c, code in slices.COUNTY_CODE.items()}


def test_no_vote_is_lost(data):
    """畫得出來的（合併計票只算一次）＋畫不出來的＝全國有效票。"""
    total = dict.fromkeys(VALID, 0)
    for _, x in data.values():
        for k, left in x["left"].items():
            total[k] += sum(m[2] for m in left)
        for t in x["towns"].values():
            for k, rows, at, size in [*((y, r, 3, 6) for y, r in t["y"].items()), ("pv", t["pv"], 3, 4)]:
                total[k] += sum(r[at] for r in rows if r and len(r) == size) + sum({r[size]: r[at] for r in rows if r and len(r) > size}.values())
    assert total == VALID


def test_rows_line_up_with_villages(data):
    for main, x in data.values():
        assert main["towns"].keys() == x["towns"].keys()
        for k, t in x["towns"].items():
            n = len(main["towns"][k]["v"])
            assert all(len(r) == n for r in [*t["y"].values(), t["pv"]]) and all(0 <= i < n for c in t["cut"].values() for i in c)
            assert all(sum(r[:3]) == r[3] <= r[4] <= r[5] for rows in t["y"].values() for r in rows if r)


def test_same_name_different_writing():
    assert h.rename("公館里", "新北市", "2012-01-14", ["公舘里", "大安里"]) == "公舘里"
    assert h.rename("大竹村", "桃園市", "2012-01-14", ["大竹里"]) == "大竹里"
    assert h.rename("大竹村", "桃園市", "2016-01-16", ["大竹里"]) == "大竹村"  # 改制後就不該再有村
    assert h.rename("大竹村", "彰化縣", "2012-01-14", ["大竹里"]) == "大竹村"  # 別的縣市不換
    assert h.rename("乙村、甲村", "連江縣", "2020-01-11", ["甲村", "乙村"]) == "甲村、乙村"
    assert h.rename("大埤里", "台南市", "2016-01-16", ["大吉里"]) == "大埤里"  # 差一個字是別的里，不硬配


def test_moved_borders():
    a = {"甲里": [1000], "乙里": [1000], "丙里": [1000], "丁里": [300]}
    assert h.moved_borders(a, {"甲里": [1000], "乙里": [1010], "丙里": [1300]}) == {"丙里"}
    assert h.moved_borders(a, {k: [v[0] * (2 if k == "丙里" else 1)] for k, v in a.items()}) == set()  # 沒有整併，只是人變多
    assert h.moved_borders({"甲里": [1000], "乙里": [500]}, {"甲里、乙里": [1500]}) == set()  # 合併計票不是整併
    assert h.CUT == math.log(1.15)
