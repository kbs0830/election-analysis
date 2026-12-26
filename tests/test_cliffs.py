"""政治斷崖：共用邊界、置換檢定、相鄰才能合併的分區，都用手算得出答案的小例子核對；再檢查產生好的資料守住門檻。"""
import itertools
import json
import re

import numpy as np
import pytest

import build_cliffs as bc
from paths import ROOT

F = json.loads((ROOT / "site" / "cliffs-data.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";"))


def square(x, y, s=0.01):
    """順時針（Shapefile 的外環方向）的正方形。"""
    return np.array([(x, y), (x, y + s), (x + s, y + s), (x + s, y), (x, y)])


def test_borders_need_a_shared_line():
    a, right, corner = square(121, 24), square(121.01, 24), square(121.01, 24.01)
    got, bad = bc.borders([[a], [right], [corner]])
    assert set(got) == {(0, 1), (1, 2)} and bad == {"broken": 0, "twice": 0}  # 0 與 2 只碰到一個角
    (p, q), = got[0, 1]
    assert bc.metres(np.array(p), np.array(q)) == pytest.approx(1107.8, abs=1)  # 北緯 24 度，緯度 0.01 度約 1,108 公尺
    assert bc.metres(np.array([121., 24]), np.array([121.01, 24])) == pytest.approx(1017.5, abs=1)
    assert bc.borders([[a], [a]])[1]["twice"] == 4  # 重疊的圖形抓得到


def test_chain_joins_segments():
    line = [(0, 0), (1, 0), (2, 1), (3, 1)]
    segs = list(zip(line, line[1:]))
    assert [x.tolist() for x in bc.chain([segs[2], segs[0], segs[1]])] == [[list(p) for p in line]]


def test_strength_takes_the_smallest_and_needs_one_direction():
    d = np.array([[.5, .3, .4], [-.5, -.2, -.9], [.5, -.3, .4], [.5, 0, .4]])
    assert bc.strength(d).tolist() == [.3, .2, 0, 0]
    assert bc.mix(np.array([.3, -.1, -.2])) == pytest.approx(.3)


def test_chance_counts_every_pair():
    """小例子把所有配對列出來數，要跟程式一樣。"""
    rng = np.random.default_rng(3)
    x, group = rng.random((9, 3)) - .5, np.array([0, 0, 0, 0, 0, 1, 1, 1, 1])
    u, v = np.array([0, 1, 4, 6]), np.array([1, 3, 5, 8])
    got = bc.strength(x[u] - x[v])
    p = bc.chance(got, u, v, x, group, bc.strength)
    for k, (i, j) in enumerate(zip(u, v)):
        a, b = np.flatnonzero(group == group[i]), np.flatnonzero(group == group[j])
        every = list(itertools.combinations(a, 2)) if group[i] == group[j] else list(itertools.product(a, b))
        assert p[k] == pytest.approx(np.mean([bc.strength(x[s] - x[t]) >= got[k] - 1e-12 for s, t in every]))


def test_regions_only_merge_neighbours():
    """一條線上 0-1-2-…：值一樣但不相鄰的兩端不能合在一起。"""
    n = 30
    x = np.r_[np.zeros(10), np.ones(10), np.zeros(10)][:, None]
    pairs = [(i, i + 1) for i in range(n - 1)]
    got = bc.regions(x, pairs)
    assert got[3].tolist() == [0] * 10 + [1] * 10 + [2] * 10
    for k, g in got.items():
        assert len(set(g.tolist())) == k == len(set(bc.pieces(n, [(a, b) for a, b in pairs if g[a] == g[b]]).tolist()))
    assert all(a.tolist() == b.tolist() for a, b in zip(got.values(), bc.regions(x, pairs).values()))


def test_agreement_scores():
    a, b = np.array([0, 0, 0, 1, 1, 1]), np.array([0, 0, 1, 1, 2, 2])
    assert bc.agree(a, a) == pytest.approx((1, 1)) and bc.agree(a, 1 - a) == pytest.approx((1, 1))
    ari, nmi = bc.agree(a, b)
    assert ari == pytest.approx(0.242424, abs=1e-5) and nmi == pytest.approx(0.515804, abs=1e-5)  # 跟定義手算相同
    assert bc.explained(np.array([[0.], [0], [1], [1]]), np.array([0, 0, 1, 1])) == 1


def test_phase0():
    p = F["phase0"]
    assert p["villages"] == 7781 and 20_000 <= p["edges"] <= 24_000 and p["main"] + p["island"] == p["villages"] and p["main"] == 7594


@pytest.mark.parametrize("name", ["three", "four", "mix"])
def test_ranking(name):
    m = F["metric"][name]
    gaps = [s for _, s, _ in m["list"]]
    assert len(gaps) == 200 and gaps == sorted(gaps, reverse=True) and sum(m["kind"]) == 200
    for e, s, p in m["list"]:  # 強度可以從頁面上顯示的得票率重算出來
        a, b, km, _, path = F["edges"][e]
        x, y = (F["villages"][i][2] for i in (a, b))
        d = [(x[k][0] - x[k][1]) - (y[k][0] - y[k][1]) for k in {"three": (1, 2, 3), "four": range(4)}.get(name, ())]
        want = min(map(abs, d)) if d else sum(abs(q - r) for q, r in zip(x[3], y[3])) / 2
        assert abs(want - s) <= 2.1 and km >= 50 and path.startswith("M") and 0 <= p <= 1
        assert not d or all(q > 0 for q in d) or all(q < 0 for q in d)


@pytest.mark.parametrize("name", ["long", "mix", "same"])
def test_nested_regions(name):
    r = F["regions"][name]
    assert list(r["label"]) == [str(k) for k in range(4, 23)]
    last = None
    for k, text in r["label"].items():
        assert len(text) == 368 and text.count("-") == 20 and len(set(text) - {"-"}) == int(k)
        if last:  # 多一區就是把其中一區切成兩塊，其他不動
            assert len(set(zip(last, text))) == int(k) + 1
        last = text
    colours = r["colour"]["22"]
    assert set(re.sub("-", "", colours)) <= set("01234567")
    assert r["stat"]["22"][2] > r["county"][1]
