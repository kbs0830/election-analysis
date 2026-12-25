"""三十年走勢與行政區沿革：已知答案的假資料要猜得回來，沒有轉向的不能亂報；村里對照不能漏掉或重複任何一個里。"""
import csv
import json

import numpy as np
import pytest

import admin_history as ah
import trajectory as tr
import update
from paths import ROOT

SITE = ROOT / "site"
H = json.loads((SITE / "history-data.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip(";\n"))
YEARS = np.array([1996.2, 2000.2, 2004.2, 2008.2, 2012.0, 2016.0, 2020.0, 2024.0])
MODEL = tr.Model(YEARS)
SIZE = np.log(np.r_[.5, .1, .05, .6, np.full(8, .06)])


def table(name):
    return list(csv.DictReader((SITE / "history" / name).open(encoding="utf-8-sig", newline="")))


# ---------- 轉向 ----------
def test_cuts():
    assert tr.cuts(4) == [(2,)]
    assert tr.cuts(8) == [(2,), (3,), (4,), (5,), (6,), (2, 4), (2, 5), (2, 6), (3, 5), (3, 6), (4, 6)]


def test_known_turn_is_found():
    y = np.random.default_rng(0).normal(0, .05, (200, 8))
    y[:, 5:] += np.where(np.arange(200) % 2, 1, -1)[:, None]
    p = MODEL.post(y, SIZE, np.full(4, .25))[0]
    assert (p[:, 3:].sum(1) >= tr.SURE).mean() > .95 and (MODEL.where(p).argmax(1) == 5).mean() > .95


@pytest.mark.parametrize("kind", ["same", "drift", "last"])
def test_no_turn_is_not_reported(kind):
    """一直差不多、慢慢漂移、只有最後一屆不同，都不能說是轉向。"""
    y = np.random.default_rng(1).normal(0, .05, (200, 8))
    if kind == "drift":
        y += (YEARS - YEARS.mean()) / 10 * .2
    if kind == "last":
        y[:, 7] += .15
    p = MODEL.post(y, SIZE, np.full(4, .25))[0]
    assert (p[:, 3:].sum(1) >= tr.SURE).mean() < .03


def test_fit_recovers_the_mix():
    """連參數都不知道：從假資料估回來，說有轉向的九成以上真的有。"""
    w = np.array([.3, .3, .1, .3])
    y, which = MODEL.simulate(SIZE, w, 368, np.random.default_rng(2))
    h, got, _ = MODEL.fit(y, 25)
    call = MODEL.post(y, h, got)[0][:, 3:].sum(1) >= tr.SURE
    assert abs(got[3] - .3) < .12 and call.sum() > 30 and (which[call] >= 3).mean() > .9


def test_groups_are_seen_when_real():
    """真的分成三群時，分明程度要遠高於沒有分群的資料。"""
    rng = np.random.default_rng(3)
    real = rng.normal(0, .1, (150, 7)) + np.repeat(np.eye(3, 7) * 2, 50, 0)
    none = rng.normal(0, 1, (150, 7))
    assert tr.silhouette(real, tr.kmeans(real, 3, rng)) > .8 and tr.silhouette(none, tr.kmeans(none, 3, rng)) < .2


def test_direction_is_against_the_previous_segment():
    """1996 後先升、2016 再降：2016 的方向是降，不能被 1996 的低點拉成升（#48）。"""
    y = np.array([[-.6, .3, .35, .4, .4, .15, .15, .2]])
    y = np.r_[y, -y, [[0, 0, 0, 0, 0, .5, .5, .5]]]
    p = MODEL.post(y, SIZE, np.full(4, .25))[0]
    s = MODEL.step(y, SIZE, p)
    assert (np.sign(s[:, 5]) == [-1, 1, 1]).all() and s[2, 5] == pytest.approx(.5, abs=.06)


def test_published_directions():
    at = {t[0]: (d, s) for t, d, s in zip(H["towns"], H["turn"], H["share"])}
    for k in ("雲林縣/東勢", "雲林縣/褒忠", "台南市/龍崎"):
        assert at[k][0][0] == 5 and at[k][0][4] == -1, k
    nat = np.array(H["nat"])
    for k, (t, s) in at.items():
        if t and t[3]:  # 比較穩固的：跟 2000–2012 那一段比，方向要一致
            gap = np.array(s) / 100 - nat
            assert np.sign(gap[t[0]:].mean() - gap[1:t[0]].mean()) == t[4], k


@pytest.mark.parametrize("n", range(4, 10))
def test_prior_adds_up(n):
    m = tr.Model(YEARS[0] + 4 * np.arange(n))
    w = np.array([.2, .3, .1, .4])
    assert m.prior(w).sum() == pytest.approx(1)
    m.simulate(np.log(np.r_[.5, .1, .05, .6, np.full(n, .06)]), w, 5, np.random.default_rng(0))


def test_old_demographics_are_rebuilt(tmp_path):
    f = tmp_path / "demographics.csv"
    assert update.stale_demographics(f)
    f.write_text("county,tkey,pop,age_median,age65,college,income_median\n", encoding="utf-8-sig")
    assert update.stale_demographics(f)
    f.write_text("county,tkey,pop,age_median,age65,college,income_median,young,indigenous,move\n", encoding="utf-8-sig")
    assert not update.stale_demographics(f)


def test_page_data():
    assert H["dates"][0][:4] == "1996" and len(H["dates"]) == len(H["nat"]) == 8
    assert all(len(H[k]) == 368 for k in ("towns", "shape", "share", "p", "turn", "names"))
    assert H["nat"][-1] == pytest.approx(40.05, abs=.01) and H["nat"][0] == pytest.approx(21.13, abs=.01)  # 中選會公告
    assert all(abs(sum(p) - 1000) <= 2 for p in H["p"])
    for p, t in zip(H["p"], H["turn"]):
        assert bool(t) == (p[3] >= 900) or p[3] == 900
        if t:
            assert tr.MIN <= t[0] <= 6 and t[4] in (1, -1) and (not t[3] or t[2] >= 900)
    assert min(H["check"][k]["true"] for k in ("fitted", "heavy")) >= 90 and H["check"]["nojump_heavy"]["said"] <= 1


# ---------- 沿革 ----------
def roster(**size):
    return {n: (n, s) for n, s in size.items()}


BASE = dict(甲里=1000, 乙里=2000, 丙里=3000, 丁里=1500)


@pytest.mark.parametrize("change,want", [
    ({}, []),
    (dict(甲里=None, 新里=1010), [("甲里", "新里", "改名（推定）")]),
    (dict(甲里=None, 新里=1500), [("甲里", "", "不可直接比"), ("", "新里", "不可直接比")]),  # 人數差太多，不能說是改名
    (dict(甲里=None, 乙里=3000), [("甲里", "乙里", "併入（推定）")]),
    (dict(甲里=None, 乙里=3000, 丙里=4000), [("甲里", "", "不可直接比")]),  # 兩種解釋都通
    (dict(丙里=2000, 新里=1000), [("丙里", "新里", "拆出（推定）")]),
    (dict(甲里=None), [("甲里", "", "不可直接比")])])
def test_village_changes(change, want):
    after = {k: v for k, v in (BASE | change).items() if v}
    assert [x[:3] for x in ah.explain(roster(**BASE), roster(**after))] == want


def test_no_guess_without_numbers_or_when_many_change():
    a = roster(**BASE)
    assert {x[2] for x in ah.explain(a, {n: (n, None) for n in ("甲里", "乙里", "丙里", "戊里")})} == {"不可直接比"}
    big = roster(**{f"{i}里": 1000 + i * 100 for i in range(20)})
    after = {n: x for n, x in big.items() if n not in ("0里", "1里", "2里", "3里", "4里")}
    assert [x[2] for x in ah.explain(big, after)] == ["不可直接比"] * 5


def test_every_changed_village_appears_once():
    rng = np.random.default_rng(4)
    for _ in range(300):
        a = {f"{i}里": (f"{i}里", int(rng.integers(300, 5000))) for i in range(12)}
        b = {n: x for n, x in a.items() if rng.random() > .1} | {f"新{i}里": (f"新{i}里", int(rng.integers(300, 5000))) for i in range(rng.integers(0, 3))}
        got = ah.explain(a, b)
        gone = [x[0] for x in got if x[0] and "拆出" not in x[2]]
        come = [x[1] for x in got if x[1] and "併入" not in x[2]]
        assert sorted(gone) == sorted(a.keys() - b.keys()) and sorted(come) == sorted(b.keys() - a.keys())


def test_published_tables():
    towns, vs = table("towns.csv"), table("villages.csv")
    now = {(r["縣市"], r["鄉鎮市區"]) for r in towns}
    assert len(now) == 368 == len({k[0] + k[1] for k in now} & {t[1] if t[1].startswith(t[0].split("/")[0]) else t[0].split("/")[0] + t[1] for t in H["towns"]})
    assert [r["當時的名稱"] for r in towns if r["鄉鎮市區"] == "那瑪夏區"] == ["高雄縣三民鄉", "高雄縣那瑪夏鄉", "高雄市那瑪夏區"]
    assert [(r["縣市"], r["鄉鎮市區"]) for r in towns if "＋" in r["當時的名稱"]] == [("台南市", "中西區")]
    assert {r["判斷"] for r in vs} == {"改名（推定）", "併入（推定）", "拆出（推定）", "不可直接比"}
    assert all((r["縣市"], r["鄉鎮市區"]) in now and r["依據"] and (r["之前"] or r["之後"]) for r in vs)
    assert not [r for r in vs for c in r["之前"] + r["之後"] if "\ue000" <= c <= "\uf8ff"]
