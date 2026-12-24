"""第 9～12 張：消長、分裂投票、變形地圖、空間分析，以及進 git 的 site/data/*.js 彼此對得上。"""
import json

import numpy as np
import pandas as pd
import pytest

import cartogram
import spatial_econ as sp
import swing
from paths import ROOT
from prepare_demographics import split_area, weighted_median


def js(name):
    text = (ROOT / "site" / "data" / f"{name}.js").read_text(encoding="utf-8")
    return json.loads(text[text.index("=") + 1:].rstrip(";\n"))


@pytest.fixture(scope="module")
def towns():
    return {f"{c}/{t}" for c, g in js("geo")["town"].items() for t in g["t"]}


def test_pedersen_and_missing_party():
    a, b = pd.Series({"甲": 60.0, "乙": 40.0}), pd.Series({"甲": 50.0, "乙": 30.0, "丙": 20.0})
    assert swing.pedersen(a, b) == 20
    v = pd.DataFrame({"cyc": ["1", "1", "2", "2", "2"], "county": ["x"] * 5, "party": ["民主進步黨", "中國國民黨", "民主進步黨", "中國國民黨", "台灣民眾黨"], "votes": [60, 40, 50, 30, 20]})
    out = swing.swing_of(swing.shares(v, ["county"]), pd.Series(dtype=float))
    assert out == {"2": {"x": [-10.0, -10.0, None, 20.0, None]}}  # 前一屆沒參選＝null，不是 +20


def test_split_needs_both_ballots():
    a, b = pd.DataFrame({"民主進步黨": [51.0], "台灣民眾黨": [20.0]}, index=["x"]), pd.DataFrame({"民主進步黨": [46.0]}, index=["x"])
    assert swing.split_of(a, b) == {"x": [[51.0, 46.0], None, None]}


def test_split_only_same_day():
    mc = next(p for p in js("split")["pairs"] if p["a"] == "M")
    assert "嘉義市" not in mc["cycles"]["2022"]["nat"] and len(mc["cycles"]["2022"]["nat"]) == 21  # 嘉義市長延後投票
    assert "2008" not in next(p for p in js("split")["pairs"] if p["a"] == "P")["cycles"]  # 2008 總統與立委不同天


def test_circles_do_not_overlap():
    d = js("geo-cartogram")
    for name, cs in d["circle"].items():
        q = np.array(list(cs.values()))
        dist = np.hypot(*(q[:, None, :2] - q[None, :, :2]).transpose(2, 0, 1))
        np.fill_diagonal(dist, np.inf)
        assert ((q[:, 2][:, None] + q[:, 2]) - dist).max() < 0.001, name


def test_cartogram_covers_every_place(towns):
    d, geo = js("geo-cartogram"), js("geo")
    assert set(d["hex"]) == set(d["circle"][""]) == set(geo["county"]) == set(cartogram.HEX)
    assert len(set(cartogram.HEX.values())) == 22
    assert set(d["circle"]["*"]) == set(d["nation"]) == towns and len(towns) == 368
    assert all(set(d["circle"][c]) == set(g["t"]) for c, g in geo["town"].items())


def test_area_is_proportional():
    c = cartogram.circles({"a": [0, 0], "b": [9, 9]}, {"a": 400, "b": 100}, 1, 0)
    assert c["a"][2] / c["b"][2] == pytest.approx(2, rel=1e-3)


def test_queen_neighbours_and_island():
    def sq(x, y):
        return [np.array([[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1]], float)]

    centers = np.array([[0, 0], [1, 1], [2, 0], [9, 9]], float)
    near = sp.weights([sq(0, 0), sq(1, 1), sq(2, 0), sq(9, 9)], centers, k=1)
    assert [n.tolist() for n in near] == [[1], [0, 2], [1], [1]]  # 只碰一個角也算；離島取最近的


def test_moran_sign():
    n = 20
    near = [np.array([j for j in (i - 1, i + 1) if 0 <= j < n]) for i in range(n)]
    w, rng = sp.matrix(near), np.random.default_rng(1)
    i, p = sp.moran(np.arange(n, dtype=float), w, rng, 199)
    assert i > 0.8 and p <= 0.01
    i, p = sp.moran(np.array([0.0, 1.0] * 10), w, rng, 99)
    assert i < -0.9 and p <= 0.02  # 強烈的負相關也是顯著
    assert sp.moran(rng.normal(size=n), w, rng, 199)[1] > 0.05


def test_weighted_regression_matches_repeated_rows():
    rng = np.random.default_rng(2)
    x, w = rng.normal(size=(30, 2)), rng.integers(1, 5, 30)
    y = 3 + x @ [2.0, -1.0] + rng.normal(size=30)
    m = sp.regress(y, x, w.astype(float), None)
    rep = np.repeat(np.arange(30), w)
    ref = np.linalg.lstsq(np.column_stack([x[rep], np.ones(len(rep))]), y[rep], rcond=None)[0]
    assert m["beta"] == pytest.approx(ref[:2])


def test_demographics_helpers():
    assert split_area("臺北市中山區") == ("台北市", "中山")
    assert weighted_median(pd.Series({0: 10, 1: 10, 2: 20})) == 2


def test_spatial_covers_every_town(towns):
    d = js("spatial")
    assert set(d["demo"]) == towns and all(set(r) == towns for r in d["resid"].values())
    assert all(set(c) <= towns for year in d["lisa"].values() for c in year)
    assert len(d["model"]) == 8 and len(d["moran"]) == len(d["lisa"])


def test_pages_are_the_same():
    assert (ROOT / "site" / "index.html").read_text(encoding="utf-8") == (ROOT / "site" / "template.html").read_text(encoding="utf-8")


def test_county_extra_is_in_swing_and_split():
    """鄉鎮檔不完整、只有縣市層級的議員資料也要算消長與分裂投票。"""
    c, s = js("council"), js("swing")["ds"]["C"]["nat"]
    for a, b in zip(c["cycles"], c["cycles"][1:]):
        assert set(s[b]) == set(c["nat"][a]) & set(c["nat"][b]), b
    assert len(js("split")["pairs"][3]["cycles"]["2005/06"]["nat"]) == 16


def test_compare_menu_only_lists_years_with_data():
    menu, leg = js("data")["cmp"], js("legislator")
    assert menu["LP"] == ["2008", "2012", "2016", "2020", "2024"] and menu["L"] == leg["cycles"]
    assert all(menu[k] for k in "MPLCV") and "R" not in menu
