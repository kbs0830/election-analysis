"""小黨與門檻頁：席次分配、沒過門檻的票、派人參選的估計。"""
import csv
import json
import subprocess

import numpy as np
import pandas as pd
import pytest

import build_third as m
from paths import ROOT

X = json.loads((ROOT / "site" / "third-party-data.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";"))


def test_allot_by_hand():
    assert m.allot({"a": 50, "b": 46, "c": 4}, 5, 10) == {"a": 5, "b": 5}
    assert m.allot({"a": 50, "b": 46, "c": 4}, 0, 10) == {"a": 5, "b": 5}  # 0.4 席的餘數比 0.6 小
    assert m.allot({"a": 50, "b": 45, "c": 5}, 5, 20) == {"a": 10, "b": 9, "c": 1}  # 剛好 5% 有過


def test_known_totals():
    """沒過 5% 的票跟官方得票加總一樣；席次跟公告一樣。"""
    want = {"2008": (1159666, 11.86), "2012": (841483, 6.39), "2016": (1999084, 16.40), "2020": (1938487, 13.69), "2024": (989483, 7.18)}
    for y, (n, p) in want.items():
        pv = X["years"][y]["pv"]
        s = sum(v for _, v in pv)
        low = sum(v for _, v in pv if v / s < .05)
        assert low == n == sum(t[1] for t in X["town"][y]) and round(low / s * 100, 2) == p
        assert s == sum(t[0] for t in X["town"][y]) and sum(v for _, v in X["years"][y]["base"]) == 79
    assert m.allot(dict(X["years"]["2024"]["pv"])) == {m.DPP: 13, m.KMT: 13, "台灣民眾黨": 8}
    assert [X["years"][y]["bar"] for y in want] == [5, 5, 3.5, 3, 3]


def test_page_uses_the_same_allotment(tmp_path):
    """網頁的席次分配跟 Python 一樣，每個門檻都比。"""
    html = (ROOT / "site" / "third-party.html").read_text(encoding="utf-8")
    fn = next(x for x in html.splitlines() if x.startswith("function allot("))
    bars = [i / 2 for i in range(11)]
    js = f"{fn};const Y={json.dumps(X['years'])};console.log(JSON.stringify(Object.values(Y).map(y=>{bars}.map(t=>Object.fromEntries(allot(y.pv,t))))))"
    try:
        out = subprocess.run(["node", "-"], input=js.encode(), capture_output=True, check=True).stdout
    except FileNotFoundError:
        pytest.skip("沒有 node")
    assert json.loads(out) == [[m.allot(dict(y["pv"]), t) for t in bars] for y in X["years"].values()]


def world(effect: float, seed: int = 1) -> pd.DataFrame:
    """10 個縣市、每個 4 選區 × 5 鄉鎮；縣市有自己的漲跌，派人的地方多 effect。"""
    r = np.random.default_rng(seed)
    rows = []
    for c in range(10):
        up = r.normal(0, 3)
        for a in range(4):
            x = float(a < 2)
            rows += [(up + effect * x + r.normal(0, .3), x, r.integers(1000, 9000), c, (c, a)) for _ in range(5)]
    return pd.DataFrame(rows, columns=["dy", "dx", "w", "c", "a"])


def test_fit_finds_a_planted_effect_and_not_a_missing_one():
    got = m.fit(world(1), 200)
    assert abs(got["b"] - 1) < .1 and got["lo"] > .5 and got["p"] < .02 and got["counties"] == 10
    none = m.fit(world(0), 200)
    assert abs(none["b"]) < .1 and none["lo"] <= 0 <= none["hi"]
    d = world(1)
    assert m.fit(d[d.c < 4]) is None  # 能比的縣市不到 5 個


def test_control_removes_the_overlap():
    """這次有派、下次沒派：上一段的上升不能算到下一次的提名變化頭上。"""
    d = world(1)
    r = np.random.default_rng(3)
    z = d.dx
    fake = d.assign(dx=np.where(z == 1, -1.0 * r.integers(0, 2, len(d)), 0.0), z=z)
    assert abs(m.fit(fake)["b"]) < .25 < abs(m.fit(fake.drop(columns="z"))["b"])


def test_lift_is_reported_as_it_is():
    up = X["lift"]
    ok = [r for r in up["rows"] if r["fit"]]
    assert up["groups"] == len(ok) == 9 and all(r["fit"]["counties"] >= 5 for r in ok)
    assert all(r["fit"]["lo"] <= r["fit"]["b"] <= r["fit"]["hi"] for r in ok)
    assert {(r["p"], r["a"]) for r in ok if r["fit"]["hi"] < 0} == {("台灣團結聯盟", 2008)}  # 負的也要留著


def test_csv_matches_page():
    with open(ROOT / "site" / "download" / "threshold_waste.csv", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 5 * 368
    for y in X["years"]:
        assert [int(r["投給沒過 5% 政黨的票"]) for r in rows if r["年"] == y] == [t[1] for t in X["town"][y]]
