"""地方政治頁：配票上限、婦女保障名額、連續沒有對手。資料檔的數字要跟自己加得起來。"""
import json
from collections import Counter

import pytest

from build_local import OUT, elect, most, split, streaks, uneven


def person(i, votes, sex):
    return {"cand_id": i, "ticket_num": votes, "cand_sex": sex}


def test_most():
    assert most(300, [90, 80, 70], 3) == 3  # 三個人各 100 票，都贏過 90
    assert most(300, [160, 120, 90], 3) == 2  # 各 150 贏過第二高的 120；三人各 100 贏不了 160
    assert most(10, [100, 90, 80], 3) == 0
    assert most(10, [], 2) == 2  # 沒有別人參選


def test_split_reasons():
    assert split(300, [90, 80, 70], 3, 1, 3) == (3, {"few": 0, "many": 0, "uneven": 2})
    assert split(300, [90, 80, 70], 3, 1, 1) == (3, {"few": 2, "many": 0, "uneven": 0})
    assert split(300, [160, 120, 90], 3, 1, 5) == (2, {"few": 0, "many": 1, "uneven": 0})


def test_uneven():
    assert uneven([50, 50]) == 0 and uneven([75, 25]) == pytest.approx(25)


def test_elect_swaps_lowest_man_for_highest_woman():
    c = [person(1, 100, "1"), person(2, 90, "1"), person(3, 80, "1"), person(4, 70, "2"), person(5, 60, "2")]
    won, up, down = elect(c, 3, 1)
    assert [r["cand_id"] for r in won] == [1, 2, 4] and [r["cand_id"] for r in up] == [4] and [r["cand_id"] for r in down] == [3]
    assert elect(c, 3, 0)[1:] == ([], [])
    with pytest.raises(ValueError):
        elect([person(1, 9, "2"), person(2, 8, "1")], 1, 0)


def test_elect_is_not_just_below_the_best_losing_man():
    """名額內靠自己當選的女性，票也可能比被擠掉的男性低，不能算成保障名額。"""
    c = [person(1, 100, "1"), person(2, 95, "1"), person(3, 90, "2"), person(4, 80, "2")]
    assert [r["cand_id"] for r in elect(c, 3, 2)[1]] == [4]


def test_streaks():
    d = ["2010-11-27", "2014-11-29", "2018-11-24", "2022-11-26", "2026-11-28"]
    assert streaks({x: (1, "甲") for x in d}) == (5, 5)
    assert streaks({**{x: (1, "甲") for x in d}, d[2]: (2, "乙")}) == (2, 2)
    assert streaks({x: (1, "甲") for x in d if x != d[3]}) == (1, 1)  # 中間缺一屆就停


def test_site_data():
    x = json.loads(OUT.read_text(encoding="utf-8").removeprefix("window.LOCAL=").removesuffix(";"))
    c, v = x["c"], x["v"]
    assert [s[2] for s in c["seats"]] == [30, 33, 26, 16, 9, 4, 4, 1]
    assert [sum(len(r[4]) for r in c["saved"] if r[0] == i) for i in range(8)] == [s[2] for s in c["seats"]]
    for s in c["saved"]:
        assert len(s[4]) == len(s[5]) and max(a[2] for a in s[4]) < min(a[2] for a in s[5])
    for i, n in enumerate(c["seats"]):
        assert c["ind"]["全國"][i][3] == n[0]
    for a in c["area"]:
        assert sum(k[4] > 0 for k in a[4]) == a[3], a[:3]
    won = Counter((a[0], c["parties"][k[1]]) for a in c["area"] for k in a[4] if k[4])
    for p, rows in zip(["民主進步黨", "中國國民黨", "台灣民眾黨"], c["party"]):
        for i, r in enumerate(rows):
            assert won[i, p] == r[2] and r[3] - r[2] == r[4] + r[5] + r[6]
    assert sum(v["run"]) == v["total"][4][0] == sum(t[0] for t in v["towns"])
    assert all(sum(t[1]) == t[0] and len(t[2]) == t[1][4] + t[1][5] for t in v["towns"])
