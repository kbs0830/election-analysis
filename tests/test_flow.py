"""票數變化拆解與選民流向：拆解要剛好加得起來，流向要守住數學上下界，已知答案的假資料要猜得回來。"""
import itertools
import json
import re
import shutil
import subprocess

import numpy as np
import pytest

import build_flow as bf
from paths import ROOT

SITE = ROOT / "site"
FLOW = json.loads((SITE / "flow-data.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip(";\n"))
TOTALS = {"2012": (6093578, 6891139), "2016": (6894744, 3813365), "2020": (8170231, 5522119), "2024": (5586019, 4671021)}  # 中選會公告


def test_split_adds_up():
    a, b = (1000, 700, 400), (1100, 660, 300)
    got = bf.split(a, b)
    assert sum(got) == pytest.approx(-100)
    f = [(a[0], b[0]), (a[1] / a[0], b[1] / b[0]), (a[2] / a[1], b[2] / b[1])]
    want = np.zeros(3)
    for order in itertools.permutations(range(3)):  # Shapley 的定義：六種先後順序的平均
        now = [x[0] for x in f]
        for i in order:
            before = np.prod(now)
            now[i] = f[i][1]
            want[i] += (np.prod(now) - before) / 6
    assert got == pytest.approx(want.tolist())
    assert bf.split(a, (1000, 350, 200)) == pytest.approx([0, -200, 0])  # 只有投票率減半


@pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")
def test_page_uses_same_formula():
    core = re.search(r"(function split.*?)</script>", (SITE / "flow.html").read_text(encoding="utf-8"), re.S)[1]
    pairs = [[[FLOW["t"][y][j][i] for j in (0, 1, c)] for y in ("2020", "2024")] for i in range(368) for c in (2, 3)]
    js = f"{core};console.log(JSON.stringify({json.dumps(pairs)}.map(x=>split(...x))))"
    got = json.loads(subprocess.run(["node", "-"], input=js.encode(), capture_output=True, check=True).stdout)
    assert np.allclose(got, [bf.split(*p) for p in pairs])
    assert np.allclose([sum(g) for g in got], [b[2] - a[2] for a, b in pairs])


def test_town_numbers():
    assert len(FLOW["t"]) == 8 and all(len(c) == 368 for t in FLOW["t"].values() for c in t)
    for y, want in TOTALS.items():
        assert tuple(sum(c) for c in FLOW["t"][y][2:]) == want
    assert all(e > v > d and v > k and v >= d + k for t in FLOW["t"].values() for e, v, d, k in zip(*t))


def test_flows_respect_the_bounds():
    """每列加總剛好 100%；點在區間裡、區間在數學上下界裡（四捨五入差 1 個千分點以內）。"""
    for f in FLOW["flows"]:
        p, lo, hi, bl, bh = (np.array(f[k]) for k in ("p", "lo", "hi", "bl", "bh"))
        assert (p.sum(1) == 1000).all() and p.shape == (len(f["rows"]), len(f["cols"]))
        assert (bl <= lo).all() and (hi <= bh).all() and (lo - 1 <= p).all() and (p <= hi + 1).all() and (bl >= 0).all() and (bh <= 1000).all()
        few = np.array(f["n"]) / sum(f["n"]) < bf.SMALL
        assert (lo[few] == bl[few]).all() and (hi[few] == bh[few]).all()


def test_bounds_by_hand():
    """60 人投甲、40 人投乙；下一屆 70 人投甲：原本投甲的至少 30 人、最多 60 人還投甲。"""
    lo, hi = bf.bounds(np.array([[60.0, 40.0]]), np.array([[70.0, 30.0]]))
    assert lo.ravel().tolist() == pytest.approx([0.5, 0, 0.25, 0]) and hi.ravel().tolist() == pytest.approx([1, 0.5, 1, 0.75])


def test_known_flow_is_recovered():
    """沒有誤差、每個地方流向都一樣時，算得回原本的流向；人數多一倍的地方不影響。"""
    rng = np.random.default_rng(3)
    X = rng.dirichlet([4, 3, 1, 3], 400) * rng.integers(500, 5000, 400)[:, None]
    A, B = bf.moments(X, X @ bf.TRUTH[0], np.zeros(400, int))
    assert np.abs(bf.least_squares(A[0], B[0], 4000) - bf.TRUTH[0]).max() < 0.005


def test_simplex():
    p = bf.simplex(np.array([[0.2, 0.3, 0.5], [2.0, 0, 0], [-1.0, 0.4, 0.4]]))
    assert p.tolist() == [pytest.approx([0.2, 0.3, 0.5]), pytest.approx([1, 0, 0]), pytest.approx([0, 0.5, 0.5])]


def test_the_check_is_reported():
    """假資料的成績照實放：格數對、比一般做法抓得多，而且不是全對。"""
    c = FLOW["check"]
    assert len(c) == len(bf.CASES) and all(x["n"] == 16 and x["old"] <= x["hit"] <= 16 for x in c)
    assert sum(x["hit"] for x in c) >= 0.85 * 80 and FLOW["margin"] > 0
    assert not np.allclose(*bf.TRUTH)  # 量放寬幅度與驗收用不同的答案
