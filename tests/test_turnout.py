"""投票率頁：扣掉組平均的不變量、斜率跟手算與頁面一樣、三種尺度的票數互相加得起來、選舉人不同的有標出來。"""
import csv
import json
import re
import shutil
import subprocess
from collections import defaultdict

import numpy as np
import pytest

import build_turnout as m
from paths import ROOT
from prepare_town import town_key

D = json.loads(re.sub(r"^window\.TURNOUT=|;\s*$", "", (ROOT / "site" / "turnout-data.js").read_text(encoding="utf-8")))
KEYS = [t[0] for t in D["towns"]]
COUNTY = np.array([k.split("/")[0] for k in KEYS])
FX = {(r["l"], r["a"], r["z"], r["p"]): r for r in D["fx"]}


def rows(name):
    with open(ROOT / "site" / "download" / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def test_within():
    """扣完之後每一組的加權和是 0；再扣一次不變；整組一起加一個數不影響結果。"""
    rng = np.random.default_rng(1)
    x, w, g = rng.normal(size=60), rng.uniform(1, 9, 60), rng.integers(0, 5, 60)
    y = m.within(x, w, g)
    assert np.allclose(np.bincount(g, y * w), 0) and np.allclose(m.within(y, w, g), y) and np.allclose(m.within(x + g * 100., w, g), y)


def test_effect_ignores_group_gaps():
    """每一組裡面斜率都是 0.5，組跟組之間卻是反的：組內要得到 0.5，不分組會是負的。"""
    rng = np.random.default_rng(2)
    g = np.repeat(np.arange(10), 30)
    x = rng.normal(size=300) + g
    e = m.effect(x, .5 * x - 2 * g, np.ones(300), g, g)
    assert e["b"] == pytest.approx(.5) and e["lo"] == pytest.approx(.5) and e["hi"] == pytest.approx(.5) and e["raw"] < -1


def test_interval_covers_nothing_when_there_is_nothing():
    """沒有關係的假資料，95% 區間大多要包含 0；22 組的重抽會稍微偏窄。"""
    rng, g, hit = np.random.default_rng(3), np.repeat(np.arange(22), 16), 0
    for i in range(200):
        x, y = (rng.normal(size=352) + rng.normal(size=22)[g] * .3 for _ in range(2))
        e = m.effect(x, y, np.ones(352), g, g, i)
        hit += e["lo"] <= 0 <= e["hi"]
    assert 175 <= hit <= 198


def test_town_numbers_match_public_file():
    """總統與縣市長每屆每鄉鎮的選舉人數、投票數、無效票，跟公開的 turnout_town.csv 一樣。"""
    n = 0
    for r in rows("turnout_town.csv"):
        v = D["v"].get(("P" if r["選舉"] == "總統" else "M") + r["投票日"][:4])
        if v and v["date"][:4] == r["投票日"][:4]:
            i = KEYS.index(r["縣市"] + "/" + town_key(r["縣市"], r["鄉鎮市區"]))  # 有的地方改制過，用去掉鄉鎮市區的名字對
            assert [v[c][i] for c in "ebi"] == [int(r[c]) for c in ("選舉人數", "投票數", "無效票")], r
            n += 1
    assert n == 368 * 12


def test_stations_add_up():
    """17,795 個投開票所加起來，等於 368 個鄉鎮的總統票與政黨票。"""
    text = (ROOT / "site" / "stations-data.js").read_text(encoding="utf-8")
    order = [x[0] for x in json.loads(text[text.index("=") + 1:].rstrip().rstrip(";"))["towns"]]
    total, n, same, more = defaultdict(lambda: np.zeros(5, int)), 0, 0, 0
    for f in (ROOT / "site" / "station").glob("*.js"):
        text = f.read_text(encoding="utf-8")
        for no, vs in json.loads(text[text.index("]=") + 2:].rstrip().rstrip(";")).items():
            for x in (x for boxes in vs.values() for x in boxes):
                total[order[int(no)]] += [x[1], x[2], x[3], x[7], x[8]]
                n, same, more = n + 1, same + (x[2] == x[7]), more + (x[8] * x[2] > x[3] * x[7])
    p, q, s = D["v"]["P2024"], D["v"]["L2024"], D["st"]
    assert all(total[k].tolist() == [p["e"][i], p["b"][i], p["i"][i], q["b"][i], q["i"][i]] for i, k in enumerate(KEYS))
    assert (n, same, more) == (s["n"], s["hist"][4], s["more"]) and sum(s["hist"]) == n == 17795


def test_postponed_election_is_not_same_day():
    """2022 年嘉義市的市長選舉延到 12 月 18 日，不能跟 11 月 26 日的修憲複決當成同一天。"""
    assert {k: [KEYS[i] for i in v["late"]] for k, v in D["v"].items() if v["late"]} == {"M2022": ["嘉義市/東", "嘉義市/西"]}


def test_same_day_pairs():
    """同一天的兩張票真的是同一天；年齡相同的，每個地方的選舉人數相差不到 3%；年齡不同的，公投一定比較多。"""
    for _, a, b, age in D["same"]:
        x, y = D["v"][a], D["v"][b]
        assert x["date"] == y["date"]
        r = [p / q for i, (p, q) in enumerate(zip(x["e"], y["e"])) if p and q and i not in x["late"] + y["late"]]
        assert len(r) == (366 if a == "M2022" else 368)
        assert (min(r) > .97 and max(r) < 1.03) if age else max(r) < 1, (a, b, min(r), max(r))
    assert {b for _, _, b, age in D["same"] if not age} == {"R7", "R22"}


@pytest.mark.parametrize("key", [k for k in FX if k[0] in "PM" and k[1]], ids="-".join)
def test_slopes_from_page_data(key):
    """用頁面上的數字重算一次斜率，跟公布的一樣；人口少的地方不會主導結果。"""
    kind, a, z, p = key
    ix, dx, dy, w = m.changes(D["v"][kind + a], D["v"][kind + z], p)
    g = COUNTY[ix]
    x, y = np.zeros(len(ix)), np.zeros(len(ix))
    for c in set(g):
        i = g == c
        x[i], y[i] = dx[i] - np.average(dx[i], weights=w[i]), dy[i] - np.average(dy[i], weights=w[i])
    assert (x * y * w).sum() / (x * x * w).sum() == pytest.approx(FX[key]["b"], abs=6e-4) and len(ix) == FX[key]["n"]


def test_story():
    """頁面上寫的話：總統選舉國民黨 2 次一起升、1 次相反；合起來總統為正、縣市長為負。"""
    k = [r for r in D["fx"] if r["l"] == "P" and r["p"] == "k" and r["a"]]
    assert len(k) == 7 and sum(r["lo"] > 0 for r in k) == 2 and sum(r["hi"] < 0 for r in k) == 1
    assert FX["P", "", "", "k"]["lo"] > 0 > FX["M", "", "", "k"]["hi"] and sum(bool(r["a"]) for r in D["fx"]) == 26
    assert all(r["lo"] <= r["b"] <= r["hi"] for r in D["fx"])


def test_download_matches_page():
    """下載檔的斜率跟頁面一樣。"""
    kind, party = {"總統（鄉鎮）": "P", "縣市長（鄉鎮）": "M", "總統（村里）": "V"}, {m.KMT: "k", m.DPP: "d"}
    got = {(kind[r["範圍"]], *(r[c].replace("合併", "") for c in ("前一屆", "後一屆")), party[r["政黨"]]): [float(r[c]) for c in ("斜率", "區間下", "區間上", "不分縣市斜率")] for r in rows("turnout_effect.csv")}
    assert got == {k: [r[c] for c in ("b", "lo", "hi", "raw")] for k, r in FX.items()}


@pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")
def test_page_uses_same_formula():
    """頁面自己算的斜率跟 Python 一樣；等級相關跟手算一樣（有同分）。"""
    html = (ROOT / "site" / "turnout.html").read_text(encoding="utf-8")
    code = re.search(r"<script>\s*(// 每個數減掉.*?)</script>", html, re.S)[1]
    data = (ROOT / "site" / "turnout-data.js").read_text(encoding="utf-8").replace("window.TURNOUT", "const F")
    js = data + code + """
const C=F.towns.map(t=>t[0].split("/")[0]),out={};
for(const r of F.fx){if(r.l==="V"||!r.a)continue;const d=changes(F.v[r.l+r.a],F.v[r.l+r.z],r.p),w=d.map(x=>x[3]),g=d.map(x=>C[x[0]]);out[[r.l,r.a,r.z,r.p]]=[d.length,slope(within(d.map(x=>x[1]),w,g),within(d.map(x=>x[2]),w,g),w)]}
console.log(JSON.stringify({out,s:[spearman([1,2,3,4],[10,20,30,40]),spearman([1,2,3],[3,2,1]),spearman([1,2,2,4],[1,3,2,4])]}))"""
    got = json.loads(subprocess.run(["node", "-"], input=js.encode(), capture_output=True, check=True).stdout)
    assert len(got["out"]) == 20 and got["s"] == pytest.approx([1, -1, 0.9486833])
    for k, (n, b) in got["out"].items():
        r = FX[tuple(k.split(","))]
        assert n == r["n"] and b == pytest.approx(r["b"], abs=6e-4)
