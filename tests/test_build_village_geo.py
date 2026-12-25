"""村里界：名稱對應、座標編碼。"""
import numpy as np

import build_village_geo as b


def test_align_bracketed_rare_character():
    assert b.align({"瓦[磘]里", "中山里"}, {"瓦磘里", "中山里"}) == {"中山里": "中山里", "瓦[磘]里": "瓦磘里"}


def test_align_known_variant():
    assert b.align({"濂新里", "濂洞里"}, {"濓新里", "濓洞里"}) == {"濂新里": "濓新里", "濂洞里": "濓洞里"}


def test_align_never_guesses():
    assert b.align({"瓦[磘]里"}, {"瓦磘里", "瓦窯里"}) == {}  # 兩個都有可能就不配
    assert b.align({"永成里"}, {"永和里"}) == {}


def test_encode_round_trip():
    r = np.array([[121.0, 25.0], [121.001, 25.0], [121.001, 25.001], [121.0, 25.0]])
    e = np.array(b.encode(r)).reshape(-1, 2).cumsum(0)
    want = np.column_stack([r[:-1, 0] * b.geo.COS, -r[:-1, 1]]) * b.UNIT
    assert abs(e - want).max() <= 0.5
