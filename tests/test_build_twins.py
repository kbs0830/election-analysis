"""投票雙胞胎：差距公式、網頁的算法跟 Python 一致。"""
import json
import re
import shutil
import subprocess

import numpy as np
import pytest

import build_twins as bt
from paths import ROOT


def test_distance_is_votes_to_move():
    s = np.array([[0.6, 0.4], [0.5, 0.5], [0.0, 1.0]])
    d = bt.distances([("P", s)], "P")
    assert d[0, 1] == pytest.approx(10) and d[0, 2] == pytest.approx(60) and d[1, 1] == 0


def test_each_kind_counts_once():
    a, b = np.array([[1.0, 0.0], [0.0, 1.0]]), np.array([[0.5, 0.5], [0.5, 0.5]])
    assert bt.distances([("P", a), ("L", b), ("R", b), ("R", b), ("R", b)])[0, 1] == pytest.approx(100 / 3)


@pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")
def test_page_uses_same_formula():
    html = (ROOT / "site" / "twins.html").read_text(encoding="utf-8")
    core = re.search(r"(function gap.*?)</script>", html, re.S)[1]
    data = (ROOT / "site" / "twins-data.js").read_text(encoding="utf-8")
    js = f"const window={{}};{data}{core};const T=window.TWINS;console.log(JSON.stringify([5,100,200].map(a=>T.towns.map((_,b)=>average(T.races,'PLR',a,b)))))"
    got = json.loads(subprocess.run(["node", "-"], input=js.encode(), capture_output=True, check=True).stdout)
    x = json.loads(data.split("=", 1)[1].rstrip(";\n"))
    want = bt.distances([(r["k"], np.array(r["v"]).T / 1000) for r in x["races"]])
    assert np.allclose(got, want[[5, 100, 200]])


def test_shares_are_complete():
    x = json.loads((ROOT / "site" / "twins-data.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip(";\n"))
    assert len(x["towns"]) == len(x["shape"]) == 368
    for r in x["races"]:
        v = np.array(r["v"])
        assert v.shape == (len(r["o"]), 368) and (abs(v.sum(0) - 1000) <= len(r["o"])).all(), r["t"]
