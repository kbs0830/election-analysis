"""投開票所頁：檢定的公式、四層拆解，以及資料檔自己加得起來。"""
import json
import math

import numpy as np
import pytest

from build_station import FOLDER, OUT, bb_log, bb_tails, bh, chance, chi2_sf, chi2_table, digits, layers, lgamma, swap


def test_chi2_against_known_values():
    for x, df, p in ((3.841459, 1, .05), (5.991465, 2, .05), (16.918978, 9, .05), (18.307038, 10, .05), (21.665994, 9, .01)):
        assert chi2_sf(x, df) == pytest.approx(p, rel=1e-5)
    assert chi2_table(np.array([[10, 20, 0], [20, 40, 0]])) == pytest.approx(1)
    assert chi2_table(np.array([[90, 10], [10, 90]])) < 1e-20


def test_beta_binomial():
    p = np.exp(bb_log(np.arange(51), 50, .1, 40.0))
    assert p.sum() == pytest.approx(1) and (p * np.arange(51)).sum() == pytest.approx(5)
    [[low, high]] = bb_tails(5, 50, .1, 40.0)
    assert low + high == pytest.approx(1 + p[5])
    q = np.exp(bb_log(np.arange(3), 2, .5, 1e9))  # s 很大時就是一般的二項分布
    assert q == pytest.approx([.25, .5, .25], abs=1e-4)


def test_lgamma_and_tails_match_the_slow_way():
    x = np.r_[1e-3, .5, 1, 2, 9.999, 10, 10 ** np.linspace(-2, 9, 500)]
    want = np.array([math.lgamma(v) for v in x])
    assert (np.abs(lgamma(x) - want) <= 2e-14 * np.maximum(1, np.abs(want))).all()
    k, n, mu = np.array([0, 5, 30]), np.array([40, 50, 30]), np.array([.02, .1, .5])
    for s in (40.0, math.inf):  # inf＝一般的二項分布
        for (low, high), a, b, c in zip(bb_tails(k, n, mu, s), k, n, mu):
            p = np.exp(bb_log(np.arange(b + 1), b, c, s))
            assert p.sum() == pytest.approx(1) and low == pytest.approx(p[:a + 1].sum()) and high == pytest.approx(p[a:].sum())
    assert bb_tails(2, 3, .5, math.inf)[0] == pytest.approx([7 / 8, 1 / 2])


def test_bh():
    assert bh(np.array([.001, .5, .02, .9])).tolist() == [True, False, True, False]
    assert not bh(np.full(20, .06)).any()


def test_layers_add_up():
    r = np.random.default_rng(1)
    county = np.repeat([0, 1], 40)
    town, village = np.repeat(np.arange(8), 10), np.repeat(np.arange(40), 2)
    s, w = r.random(80), r.integers(100, 900, 80).astype(float)
    parts = layers(s, w, [county, town, village])
    m = np.average(s, weights=w)
    assert sum(parts) == pytest.approx((w * (s - m) ** 2).sum()) and min(parts) >= 0


def test_chance_matches_simulation():
    """同里每個人機率都一樣時，算出來的偶然成分要跟模擬的平均差不多。"""
    r = np.random.default_rng(2)
    v, w = np.repeat(np.arange(300), 3), r.integers(300, 900, 900)
    p = np.repeat(r.uniform(.2, .7, 300), 3)
    sim, exp = [], []
    for _ in range(30):
        s = r.binomial(w, p) / w
        sim.append(layers(s, w.astype(float), [np.zeros(900, int), np.zeros(900, int), v])[-1])
        exp.append(chance(s, w.astype(float), v))
    assert np.mean(sim) == pytest.approx(np.mean(exp), rel=.03)


def test_swap_and_digits():
    assert swap(np.array([50, 50, 0]), np.array([100, 0, 0])) == pytest.approx(50)
    votes = np.arange(100, 1100).reshape(-1, 1)
    d = digits(votes, np.zeros(1000, int))
    assert d["last"] == [[100] * 10] and d["p"][0] == pytest.approx(1) and d["bh"] == 0


def test_site_data():
    x = json.loads(OUT.read_text(encoding="utf-8").removeprefix("window.STATIONS=").removesuffix(";"))
    assert x["n"] == 17795 and sum(t[0] for t in x["per"]) == x["n"] and sum(t[1] for t in x["per"]) == x["nv"]
    assert sum(s[2] for s in x["load"]["size"]) == x["n"] and all(sum(i["hist"]) == i["n"] for i in x["inv"].values())
    assert all(sum(v[:4]) == pytest.approx(100, abs=.05) for k in x["var"].values() for v in k)
    total, boxes = np.zeros(3, int), 0
    for f in FOLDER.glob("*.js"):
        t = f.read_text(encoding="utf-8")
        for town in json.loads(t[t.index("]=") + 2:-1]).values():
            for b in (b for v in town.values() for b in v):
                assert sum(b[4:7]) + b[3] == b[2] <= b[1] and sum(b[9:12]) + b[8] <= b[7] <= b[1], (f.name, b)
                total += b[4:7]
                boxes += 1
    assert boxes == x["n"] and total.tolist() == [5586019, 4671021, 3690466]  # 中選會公告的全國得票
