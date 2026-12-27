"""選區抽樣：小地圖驗證規則，正式結果檢查數字。"""
import itertools
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pytest

import build_redistrict as r
from paths import ROOT


def grid(w: int, h: int, town=lambda x, y: 0) -> r.Map:
    at = lambda x, y: y * w + x  # noqa: E731
    e = {(at(x, y), at(x + 1, y)) for x in range(w - 1) for y in range(h)} | {(at(x, y), at(x, y + 1)) for x in range(w) for y in range(h - 1)}
    return r.Map(np.ones(w * h), [town(x, y) for y in range(h) for x in range(w)], e, 4, .15, 99)


def test_neighbours_share_a_border():
    box = lambda x, y: [np.array([[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1]])]  # noqa: E731
    rings = [box(0, 0), box(1, 0), box(1, 1), box(5, 5)]  # 0、2 只碰到一個角；3 是島
    e = r.edges_of(rings)
    assert e == {(0, 1), (1, 2)} and [len(p) for p in r.parts(4, e)] == [3, 1]
    assert r.link(rings, e) == [(2, 3)] and len(r.parts(4, e)) == 1


def test_every_step_is_legal():
    rng = np.random.default_rng(1)
    for splits, town in ((0, lambda x, y: x // 4 + 2 * (y // 4)), (3, lambda x, y: x // 3), (99, lambda x, y: 0)):
        m = grid(8, 8, town)
        m.splits = splits
        plan = m.first(rng)
        seen = set()
        for _ in range(150):
            assert m.fine(plan)
            seen.add(plan.tobytes())
            plan = m.step(plan, rng)
        assert splits == 0 or len(seen) > 40


def test_sampler_reaches_every_plan():
    """3×2 的格子分成 2 區：合法的畫法全部列出來，抽樣要每一種都抽得到，而且不會抽到別的。"""
    e = {(0, 1), (1, 2), (3, 4), (4, 5), (0, 3), (1, 4), (2, 5)}
    m = r.Map(np.ones(6), np.zeros(6), e, 2, .15, 99)
    legal = {frozenset(c) for c in itertools.combinations(range(6), 3) if m.fine(np.array([i in c for i in range(6)], int))}
    rng, plan, seen = np.random.default_rng(2), m.first(np.random.default_rng(3)), set()
    for _ in range(600):
        plan = m.step(plan, rng)
        seen |= {frozenset(np.flatnonzero(plan == d).tolist()) for d in (0, 1)}
    assert seen == legal and len(legal) == 6


def walked(m, pool=None):
    out = r.sample(m, np.ones(36), np.ones(36), 1, 400, 400, pool=pool)
    return out["S"].tobytes(), out["cuts"].tobytes(), out["moved"]


def test_same_seed_same_plans(monkeypatch):
    """改寫抽樣時最容易不小心動到亂數順序：固定種子走 300 步，要停在原本的畫法；分到別的核心也要一樣。"""
    m = grid(6, 6, lambda x, y: x // 2)
    rng = np.random.default_rng(7)
    plan = m.first(rng)
    for _ in range(300):
        plan = m.step(plan, rng)
    assert "".join(map(str, plan.tolist())) == "311100311100331100331100332222332222" and rng.integers(10 ** 6) == 24979
    monkeypatch.setattr(r, "rhat", lambda x: 1.0)
    monkeypatch.setattr(r, "ess", lambda x: 1e9)
    with ProcessPoolExecutor(2) as pool:
        assert walked(m, pool) == walked(m)


def test_shares():
    plan, g, k = np.array([0, 0, 1]), np.array([30., 30, 20]), np.array([10., 30, 80])
    assert r.shares(plan, g, k, 2) == pytest.approx([.2, .6])


def test_convergence_numbers():
    rng = np.random.default_rng(0)
    same = rng.normal(size=(4, 4000))
    assert r.rhat(same) < 1.01 and r.ess(same) == pytest.approx(16000, rel=.15)
    assert r.rhat(same + np.arange(4)[:, None]) > 1.5
    slow = np.zeros((4, 20000))  # AR(1)，係數 0.9 → 有效樣本是 1/19
    for t in range(1, slow.shape[1]):
        slow[:, t] = .9 * slow[:, t - 1] + rng.normal(size=4)
    assert r.ess(slow) == pytest.approx(80000 / 19, rel=.2)


def test_link_inside_a_town_and_by_road():
    box = lambda x, y: [np.array([[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1]])]  # noqa: E731
    rings = [box(0, 0), box(1, 0), box(2, 0), box(9, 0)]  # 0 與 2 同一個行政區，中間隔著 1；3 是有橋的島
    e = r.edges_of(rings)
    assert r.link(rings, e, [0, 1, 0, 2], [(2, 1)]) == [(0, 2), (1, 3)] and len(r.parts(4, e)) == 1


def test_sampler_stops_when_converged():
    m = grid(6, 6)
    x = r.sample(m, np.arange(36.) + 40, 80 - np.arange(36.), 1, block=1000)
    assert x["rhat"] <= 1.01 and x["ess"] >= 1000 and x["S"].shape == (r.CHAINS, x["steps"] * 9 // 10, 4)
    with pytest.raises(SystemExit):
        r.sample(m, np.arange(36.) + 40, 80 - np.arange(36.), 1, block=20, most=40)


def test_result_file():
    t = (ROOT / "site" / "redraw-data.js").read_text(encoding="utf-8")
    d = json.loads(t[t.index("{"):-1])
    assert {n: x["seats"] for n, x in d.items()} == {"台北市": 8, "新北市": 12, "桃園市": 6, "台中市": 8, "台南市": 6, "高雄市": 8}  # 2024 區域立委席次
    for c in d.values():
        n, now = c["seats"], c["now"]
        assert not now["broken"] and now["size"] <= c["wide_slack"] * 100 and now["cuts"] + r.EXTRA == c["splits"]
        assert len(now["share"]) == n and now["share"] == sorted(now["share"])
        for name in ("main", "loose", "wide"):
            x = c[name]
            assert x["rhat"] <= 1.01 and x["ess"] >= 1000 and x["n"] == c["chains"] * x["steps"] * .9
            assert len(x["band"]) == n and all(a <= b <= z for a, b, z in x["band"])
            mean = [sum(i * p for i, p in enumerate(h)) for h in x["seats"].values()]
            assert all(len(h) == n + 1 and sum(h) == pytest.approx(1, abs=.001) for h in x["seats"].values()) and mean == sorted(mean)
            assert set(now["seats"]) == set(x["seats"])
        assert c["main"]["cuts"] <= c["splits"]


@pytest.mark.skipif(not r.DISTRICT.exists(), reason="沒有村里得票（不進 git）")
def test_districts_match_official_totals():
    """每個里歸到選區後加總，跟中選會鄉鎮檔的選區總票數一樣。"""
    for name, code in r.CITIES.items():
        town = json.loads((r.RAW / "legislator" / "L1_2024-01-13" / f"tickets_D_{code}.json").read_text(encoding="utf-8"))
        want, got = {}, {}
        for x in (x for v in town.values() for x in v):
            want[x["area_code"], x["cand_no"]] = want.get((x["area_code"], x["cand_no"]), 0) + x["ticket_num"]
        for x in r.tickets(name):
            got[x["area_code"], x["cand_no"]] = got.get((x["area_code"], x["cand_no"]), 0) + x["ticket_num"]
        assert got == want, name
