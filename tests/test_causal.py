"""軌道通車頁：用知道答案的合成資料確認估計方法，再核對產出的資料檔。"""
import json

import numpy as np
import pytest

import build_causal as m
from paths import ROOT


def world(seed: int, tau: float):
    """40 × 40 個村里（間隔 700 公尺）、4 個縣市、每 5 × 5 里一個鄉鎮；同鄉鎮一起起伏，通車附近在最後兩屆加 tau。"""
    rng = np.random.default_rng(seed)
    gx, gy = (q.ravel() for q in np.meshgrid(np.arange(40), np.arange(40)))
    at = np.column_stack([gx, gy]) * 700.0
    town, county = gx // 5 + gy // 5 * 8, gx // 20 + gy // 20 * 2
    y = np.empty((1600, 4, 6))
    y[:] = 40 + rng.normal(0, 6, (64, 6))[town][:, None] + rng.normal(0, 4, (1600, 1, 6)) + rng.normal(0, 3, (4, 6)) + rng.normal(0, 2, (4, 4, 6))[county]
    y += rng.normal(0, 1, (64, 4, 6))[town] + rng.normal(0, 1, (1600, 4, 6))
    s = np.array([[3000.0 + 1100 * i, 3500 + 500 * i] for i in range(6)])
    y[m.nearest(at, s) <= 1000, 2:] += tau
    x = np.concatenate([y[:, :, [0, 1, 3, 5]], rng.normal(9, .5, (1600, 1, 1)).repeat(4, 1)], 2)
    lonlat = np.column_stack([np.zeros(6), 24 + s[:, 1] / 110850])
    lonlat[:, 0] = 121 + s[:, 0] / (111320 * np.cos(np.radians(lonlat[:, 1])))
    e = {"stations": [["x", *q] for q in lonlat], "base": 1, "home": county == 0}
    return e, y, np.ones(1600, bool), at, x, county, town, m.nearest(at, s) <= m.FAR, np.zeros(1600, bool), rng


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(m, "TRY", 260)
    monkeypatch.setattr(m, "PLACEBO", 120)


def test_did_recovers_three_points(quick):
    got = [m.study(a[0], (0, 1000), *a[1:]) for a in (world(i, 3) for i in range(12))]
    v = [m.verdict(g["real"], g["fake"], 1) for g in got]
    assert abs(np.mean([q["post"][:4] for q in v]) - 3) < .25
    assert np.mean([q["p"][:4] <= .05 for q in v]) > .8


def test_did_no_systematic_false_positive(quick):
    got = [m.study(a[0], (0, 1000), *a[1:]) for a in (world(100 + i, 0) for i in range(40))]
    v = [m.verdict(g["real"], g["fake"], 1) for g in got]
    assert abs(np.mean([q["post"] for q in v])) < .15
    assert np.mean([q["p"] <= .05 for q in v]) < .11   # 240 個檢定，理論上 5%


def test_synthetic_control_recovers_and_stays_quiet():
    hit = {}
    for tau in (0, 3):
        gaps, p = [], []
        for seed in range(12):
            _, y, _, at, *_, town, near, _, _ = world(200 + seed, tau)
            own = y[m.nearest(at, np.array([[3000.0 + 1100 * i, 3500 + 500 * i] for i in range(6)])) <= 1000].mean(0)
            donor = np.array([y[(town == t) & ~near].mean(0) for t in range(64) if ((town == t) & ~near).sum() == 25])
            q = m.in_space(own, donor, 1)
            assert q["w"].min() >= 0 and abs(q["w"].sum() - 1) < 1e-9
            gaps.append(q["gap"][2:, :4].mean())
            p += q["p"].tolist()
        hit[tau] = np.mean(gaps)
        if not tau:
            assert np.mean(np.array(p) <= .05) < .15   # 48 個檢定，理論上 5%
    assert abs(hit[0]) < .5 and abs(hit[3] - 3) < .5


def test_adjusted_removes_a_pure_population_effect():
    """選票只跟著年輕人口變：一般估計看得到差距，控制人口後應該接近 0。"""
    rng = np.random.default_rng(3)
    y = np.zeros((400, 4, 6))
    young = rng.normal(0, 1, 400) + 4 * (np.arange(400) < 80)
    y[:, 2, 5], y[:, 2, 0] = young, .8 * young + rng.normal(0, .3, 400)
    near, pool, w = np.arange(80), np.arange(80, 400), np.full(320, 1 / 320)
    assert m.effect(y, near, pool, w, 1)[2, 0] > 2.5
    assert abs(m.adjusted(y, near, pool, w, 1, 2, 0)) < .4


def test_simplex_and_bh():
    rng = np.random.default_rng(1)
    a = rng.normal(size=(30, 6))
    want = np.array([.5, .3, .2, 0, 0, 0])
    assert np.allclose(m.simplex(a, a @ want), want, atol=1e-3)
    assert np.allclose(m.bh([.01, .04, .03, .5]), [.04, .16 / 3, .16 / 3, .5])


def test_moving_stations_keeps_their_spacing():
    s = np.array([[0, 0], [1000, 0], [1000, 2000.0]])
    f = m.shifted(s, np.array([5e4, 6e4]), 1.1)
    d = lambda q: np.sqrt(((q[:, None] - q[None]) ** 2).sum(2))  # noqa: E731
    assert np.allclose(d(f), d(s)) and np.allclose(f.mean(0), [5e4, 6e4])


def test_published_data():
    d = json.loads((ROOT / "site" / "causal-data.js").read_text(encoding="utf-8").removeprefix("window.CAUSAL=").rstrip(";\n"))
    assert len(d["events"]) == 5
    ps, qs = [], []
    for e in d["events"]:
        assert m.VOTE_DAY[e["base"]] < e["open"]
        assert e["base"] == {"airport": 1, "khh": 1, "circular": 2, "green": 2, "lrt": 2}[e["id"]]
        r = e["r"]["1000"]
        assert r["n"] >= 5 and r["fakes"] >= m.ENOUGH
        ps += r["p"][:4]
        qs += r["q"]
        for g in (g for g in e["r"].values() if "est" in g):
            for c in range(6):
                assert g["est"][c][e["base"]] == 0
                for t in range(4):
                    if g["est"][c][t] is not None:   # 差距＝（附近 − 配對）相對基準年的變化
                        want = (g["near"][c][t] - g["like"][c][t]) - (g["near"][c][e["base"]] - g["like"][c][e["base"]])
                        assert abs(g["est"][c][t] - want) < .025
            assert all(abs(sum(g["est"][c][t] for c in range(3))) < .035 for t in range(4))   # 三塊得票率加起來 100%
    assert np.allclose(m.bh(ps), qs, atol=2e-4)
