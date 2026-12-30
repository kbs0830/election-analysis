"""提名賽局頁：席次表、均衡、席次流向。網頁跟 Python 的結果要一致。"""
import json
import re
import shutil
import subprocess

import numpy as np
import pytest

import build_sntv as m
from paths import RAW, ROOT

X = json.loads((ROOT / "site" / "sntv-game-data.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";"))
HIST = {int(k): v for k, v in X["tmpl"].items()}


def test_matrix_by_hand():
    """3 席，國 600、民 500、無黨籍 210：平均分的話國 2 民 1 或國 1 民 2 都有可能，要看對手。"""
    t = m.matrix(600, 500, [210], 3, "even", HIST)
    assert tuple(t[0, 0]) == (1, 1) and tuple(t[1, 0]) == (2, 1) and tuple(t[1, 1]) == (2, 1) and tuple(t[2, 1]) == (0, 2)
    assert (2, 1) in m.balance(t) and (3, 2) not in m.balance(t)
    assert m.outcome([100], [100], [100], 1) == (0, 0)  # 同票算給其他人


def test_balance_can_be_empty():
    """猜拳那種表沒有均衡，要找得出「沒有」。"""
    a = np.array([[[1, 0], [0, 1]], [[0, 1], [1, 0]]])
    assert m.balance(a) == []


def test_side():
    assert [m.side(k, [2, 3]) for k in (1, 2, 3, 4)] == [-1, 0, 0, 1]


def test_flow_by_hand():
    """國民黨 100、90、20 選 3 席：票給兩人就好；民進黨 80、無黨籍 60。真的結果是國 2，沒有少拿。"""
    c = lambda p, v: {"party_name": p, "ticket_num": v}  # noqa: E731
    assert not any(sum(x.values()) for x in m.flows([{"n": 3, "cands": [c(m.KMT, 100), c(m.KMT, 90), c(m.KMT, 20), c(m.DPP, 80), c(m.NONE, 60)]}])["k"].values())
    # 國民黨 150、30：平均是 90、90，能拿 2 席，多的一席原本是無黨籍的
    got = m.flows([{"n": 2, "cands": [c(m.KMT, 150), c(m.KMT, 30), c(m.NONE, 60)]}])
    assert got["k"]["uneven"] == {"d": 0, "o": 0, "i": 1}


def test_every_district_has_one_result():
    for t in X["total"].values():
        assert t["n"] == len(X["game"]) == 1088 and t["none"] == 0 and t["split"] == 0
        for p in "kd":
            assert sum(t[p]) == t["n"] and np.array(t["by"][p]).sum(0).tolist() == t[p]
    assert all(abs(sum(v) - 1) < 1e-3 and v == sorted(v, reverse=True) for v in HIST.values())


@pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")
def test_page_matches_python():
    """網頁裡的席次表與均衡，跟 Python 逐格相同：每 9 個選區抽一個，兩種分法都比。"""
    html = (ROOT / "site" / "sntv-game.html").read_text(encoding="utf-8")
    core = re.search(r"// 賽局（tests.*?// 賽局結束", html, re.S)[0]
    pick = X["game"][::9]
    js = f"const add=a=>a.reduce((s,x)=>s+x,0);{core}\nconst P={json.dumps(pick)},T={json.dumps(X['tmpl'])};console.log(JSON.stringify(P.map(g=>['hist','even'].map(m=>{{const M=matrix(add(g[6]),add(g[7]),[...g[8],...g[9]],g[4],m==='even'?'e':'h',T);return[M,balance(M)]}}))))"
    out = json.loads(subprocess.run(["node", "-"], input=js.encode(), capture_output=True, check=True).stdout)
    for g, got in zip(pick, out, strict=True):
        for mode, (table, ne) in zip(("hist", "even"), got):
            t = m.matrix(sum(g[6]), sum(g[7]), g[8] + g[9], g[4], mode, HIST)
            assert t.tolist() == table and [list(x) for x in m.balance(t)] == ne, g[:4]


@pytest.mark.skipif(not (RAW / "council").exists(), reason="沒有原始檔")
def test_flow_matches_local_power():
    """少拿的席次要跟地方政治頁用的 split() 一樣多（那邊含 1 席的選區，這裡只算 2 席以上）。"""
    lost = {m.KMT: 0, m.DPP: 0}
    from build_local import split
    for d in m.districts():
        if d["n"] < 2:
            continue
        top = sorted(d["cands"], key=lambda c: -c["ticket_num"])[:d["n"]]
        for p in lost:
            mine = [c["ticket_num"] for c in d["cands"] if c["party_name"] == p]
            if mine:
                now = sum(c["party_name"] == p for c in top)
                most = split(sum(mine), [c["ticket_num"] for c in d["cands"] if c["party_name"] != p], d["n"], now, len(mine))[0]
                lost[p] += max(0, most - now)
    assert lost == {full: sum(sum(x.values()) for x in X["flow"][p].values()) for p, full in (("k", m.KMT), ("d", m.DPP))}
