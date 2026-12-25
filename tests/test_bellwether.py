"""章魚哥排行：誤差算式、前後兩段的檢查、網頁的統計，都跟另外算的一樣。"""
import json
import re
import shutil
import subprocess

import numpy as np
import pytest

import build_bellwether as bb
from paths import ROOT

SITE = ROOT / "site"
# 中選會公告的全國得票率（民進黨、國民黨、第三組）
OFFICIAL = {"2012": (45.63, 51.60, 2.77), "2016": (56.12, 31.04, 12.84), "2020": (57.13, 38.61, 4.26), "2024": (40.05, 33.49, 26.46)}


def data(name):
    return json.loads((SITE / f"bellwether-{name}.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip(";\n"))


def test_villages_match_the_votes():
    """台北市每個村里：從村里地圖的得票重算誤差、兩黨差距與第一名。"""
    base, rest, past = (bb.call(SITE / "village" / f"63000{x}.js") for x in ("", "-r", "-p"))
    out, seen = data("village"), 0
    for tk, t in base["towns"].items():
        for i, name in enumerate(t["v"]):
            row = out[f"台北市/{tk}"][i]
            assert row[0] == name
            if len(row) == 2:
                continue
            seen += 1
            for j, y in enumerate(bb.YEARS):
                v = (rest["towns"][tk]["p"] if y == "2024" else past["towns"][tk]["y"][y])[i]
                party = [base["party"][c][0] for _, c in base["cand"]] if y == "2024" else [c[1] for c in past["cand"][y]]
                here = dict(zip(party, (n / sum(v[:3]) * 100 for n in v[:3])))
                d, k = here.pop(bb.DPP), here.pop(bb.KMT)
                x = (d, k, *here.values())
                n = OFFICIAL[y]
                assert row[1 + j] / 100 == pytest.approx(sum(max(0, a - b) for a, b in zip(x, n)), abs=0.02), (tk, name, y)
                assert row[6 + j] / 100 == pytest.approx(x[0] - x[1] - n[0] + n[1], abs=0.02)
                assert (row[10][j] == "1") == (x.index(max(x)) == n.index(max(n)))
    assert seen > 400


def test_shape_of_the_data():
    b, v = data("data"), data("village")
    assert [sum(r["k"] == k for r in b["races"]) for k in "PLR"] == [8, 5, 23] and len(b["towns"]) == 368
    assert all(len(r["e"]) == len(r["h"]) == 368 and ("m" in r) == (r["k"] != "R") for r in b["races"])
    assert set(v) == {k for k, _ in b["towns"]} and sum(map(len, v.values())) == 7781
    assert b["split"]["v"]["n"] == sum(len(x) > 2 and not x[11] for own in v.values() for x in own)


def test_halves():
    """前段挑出來的，後段名次要用全部的地方排。"""
    first, second = np.arange(20.0), np.arange(20.0)[::-1]
    yes = np.arange(20) < 5
    x = bb.halves(list("abcdefghijklmnopqrst"), first, second, yes, ~yes)
    assert [r[3] for r in x["top"]] == list(range(20, 10, -1)) and x["rho"] == -1 and x["hit"] == [5, 0, 15, 15]


@pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")
def test_page_statistics():
    """網頁的平均、最大、同步跟 numpy 一樣；綜合是三類各自平均再平均。"""
    core = re.search(r"(const mean=.*?)</script>", (SITE / "bellwether.html").read_text(encoding="utf-8"), re.S)[1]
    text = (SITE / "bellwether-data.js").read_text(encoding="utf-8")
    js = f"const window={{}};{text}{core};const B=window.BELL;console.log(JSON.stringify(['P','L','R','PLR'].map(k=>B.towns.map((_,i)=>stat(townRows(B,i),k)))))"
    got = json.loads(subprocess.run(["node", "-"], input=js.encode(), capture_output=True, check=True).stdout)
    races = data("data")["races"]
    for kinds, rows in zip(["P", "L", "R", "PLR"], got):
        own = [r for r in races if r["k"] in kinds]
        e = np.mean([np.mean([r["e"] for r in own if r["k"] == k], axis=0) for k in kinds], axis=0) / 100
        assert np.allclose([r["e"] for r in rows], e) and np.allclose([r["x"] for r in rows], np.max([r["e"] for r in own], axis=0) / 100)
        assert [r["hit"] for r in rows] == [sum(r["h"][i] == "1" for r in own) for i in range(368)]
        if kinds != "R":
            m = np.array([r["m"] for r in own if "m" in r]) / 100
            assert np.allclose([r["s"] for r in rows], m.std(axis=0)) and np.allclose([r["b"] for r in rows], m.mean(axis=0))
