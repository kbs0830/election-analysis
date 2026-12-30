"""情境沙盤：網頁裡的模擬（site/scenario.html）跟 Python 分開算的結果要一致，回測的數字要跟資料檔一致。"""
import json
import re
import shutil
import subprocess

import numpy as np
import pytest

import build_scenario as bs
from paths import ROOT

node = pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")
DATA = json.loads((ROOT / "site" / "scenario-data.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";"))
ZERO = "{b:0,g:0,w:0,n:0,y:0,o:0,yl:-1,ol:-1,e:0}"
CALM = "{n:1,eps:new Float32Array(73),nation:new Float32Array(1)}"  # 沒有任何偏離


def run(expr: str):
    html = (ROOT / "site" / "scenario.html").read_text(encoding="utf-8")
    core = re.search(r"<script>\n(// 模擬（tests.*?)</script>", html, re.S)[1]
    js = f"const D={json.dumps(DATA, ensure_ascii=False)};D.tpp=D.party.findIndex(p=>p[0]==='台灣民眾黨');\n{core}\nconst Z={ZERO},CALM={CALM},seats=S=>simulate(D,{{...Z,...S}},CALM).total.map(t=>t[0]);console.log(JSON.stringify({expr}))"
    return json.loads(subprocess.run(["node", "-"], input=js.encode(), capture_output=True, check=True).stdout)


@node
def test_no_change_and_no_noise_is_the_official_result():
    assert run("seats({})") == [52, 51, 8]
    assert run("simulate(D,Z,CALM).list.seats") == {"0": 13, "1": 13, "55": 8}


@node
def test_sliders_do_what_they_say():
    got = run("[seats({b:3,g:-3}),seats({b:-3,g:3}),seats({w:-15}),seats({w:-18}),seats({y:20}),seats({y:20,yl:1}),seats({y:20,yl:0}),simulate(D,{...Z,n:6},CALM).base.map((x,i)=>x.g-x.b)]")
    up, down, less, gone, idle, green, blue, north = got
    assert up[0] > 52 > down[0] and up[1] < 51 < down[1]
    assert less[2] == 3 and gone[2] == 0  # 22.1% − 18 不到 5%，分不到不分區
    assert idle == [52, 51, 8] and green[1] >= 51 >= blue[1] and green != blue
    base = np.array(run("simulate(D,Z,CALM).base.map(x=>x.g-x.b)"))
    size = np.array([d[3] for d in DATA["d"]], float)
    move = np.array(north) - base
    assert abs(move @ size / size.sum()) < 1e-9 and np.isclose(move.max() - move.min(), 6)  # 全國合計不變，兩邊差 6 點


@node
@pytest.mark.parametrize("b,g,w", [(15, 15, 0), (15, 15, 15), (-15, -15, -15), (15, 15, -15), (0, 0, 15), (3, 0, 0), (-3, -3, 0), (5, 2, 0)])
def test_extreme_sliders_keep_the_sum(b, g, w):
    """三黨加起來不超過 100%；不變的黨不能跟著掉，下降的照設定；選區跟政黨票用同一組變化；小黨不會因為三黨下降就過 5%。"""
    r = run(f"(()=>{{const S={{...Z,b:{b},g:{g},w:{w}}},r=simulate(D,S,CALM),o=simulate(D,Z,CALM);return{{v:r.list.v,o:o.list.v,seats:r.list.seats,room:room(D,S),tpp:D.tpp,d:r.base.map((x,i)=>[x.b-o.base[i].b,r.base[i].ps[0]])}}}})()")
    main, step = ["0", "1", str(r["tpp"])], r["room"]["step"]
    assert sum(r["v"].values()) <= 100 + 1e-9 and sum(r["seats"].values()) == 34
    for p, want, got in zip(main, (b, g, w), step):
        assert got == want if want <= 0 else 0 < got <= want
        assert np.isclose(r["v"][p] - r["o"][p], got)
    assert r["room"]["cut"] == (step != [b, g, w]) == (r["o"]["0"] + r["o"]["1"] + r["o"][main[2]] + b + g + w > 100)
    assert all(np.isclose(x, step[0]) for x, p in r["d"] if p == 0)
    small = {p for p in r["v"] if p not in main}
    assert all(r["v"][p] <= r["o"][p] + 1e-9 for p in small) and not small & set(r["seats"])


@node
def test_simulation_matches_python():
    """同一個模型在 Python 用另一組亂數另外算一次：席次的平均與散布、每區勝率、第 57 席都要一樣（容許抽樣誤差）。"""
    js = run("(()=>{const r=simulate(D,{...Z,g:2,b:-1},chance(D,20000));return{k:Array.from(r.total[0]),p:Array.from(r.total[1]),w:r.wins.map(x=>x[1]/20000),t:Array.from(r.tip[1],x=>x/20000),l:r.list.seats}})()")
    rng, n = np.random.default_rng(1), 40_000
    b, s, size = np.array(DATA["B"]), np.array(DATA["s"]), np.array([d[3] for d in DATA["d"]], float)
    noise = bs.center(rng.standard_normal((n, b.shape[1])) @ b.T + rng.standard_normal((n, 73)) * s + rng.standard_t(bs.DF, (n, 73)) * DATA["c"], size / size.sum())
    tpp = [p[0] for p in DATA["party"]].index(bs.TPP)
    blue, green, rest = [], [], []
    for d, (ib, ig, _) in zip(DATA["d"], DATA["who"]):
        c = d[6]
        blue.append(c[ib][1] + (0 if c[ib][0] == tpp else -1))
        green.append(c[ig][1] + (0 if c[ig][0] == tpp else 2))
        rest.append(max([v for i, (_, v) in enumerate(c) if i not in (ib, ig)] or [-1]))
    x, y, z = np.array(blue) - noise / 2, np.array(green) + noise / 2, np.array(rest)
    own = np.array([d[6][w[1]][0] == 1 for d, w in zip(DATA["d"], DATA["who"])])
    gap = np.where(own, y - np.maximum(x, z), -np.inf)
    extra = dict(DATA["ab"])[1] + js["l"]["1"]
    total = (gap > 0).sum(1) + extra
    assert abs(total.mean() - np.mean(js["p"])) < .1 and abs(total.std() - np.std(js["p"])) < .1
    assert np.abs(((y > x) & (y > z)).mean(0) - js["w"]).max() < .02
    tip = np.bincount(np.argsort(-gap, 1)[:, 57 - extra - 1], minlength=73) / n
    assert np.abs(tip - js["t"]).max() < .01


@node
def test_fast_enough():
    """滑桿每動一次重算 5,000 次，要在 60 毫秒以內（取 9 次的中位數）。"""
    assert run("(()=>{const c=chance(D,5000),t=[];for(let i=0;i<9;i++){const a=performance.now();simulate(D,{...Z,g:i/2},c);t.push(performance.now()-a)}return t.sort((a,b)=>a-b)[4]})()") < 60


@node
def test_same_settings_same_answer():
    assert run("(()=>{const f=()=>Array.from(simulate(D,Z,chance(D,500)).total[0]);return JSON.stringify(f())===JSON.stringify(f())})()")


def test_backtest_is_reported_as_it_is():
    back = {b["year"]: b for b in DATA["back"]}
    assert list(back) == ["2012", "2016", "2020", "2024"]
    assert [y for y, b in back.items() if not b["r90"][0] <= b["real"] <= b["r90"][1]] == ["2020"]
    for b in back.values():
        assert b["called"] <= b["n"] == 73 and b["r90"][0] <= b["r50"][0] <= b["r50"][1] <= b["r90"][1]
    inside = np.mean([b["in90"] for b in back.values()])
    assert .85 < inside < .97  # 單看選區，九成範圍真的蓋到大約九成
    assert back["2012"]["swings"] == 3 and DATA["info"]["swings"] == 7  # 每屆只用以前的總統選舉


def test_covariance_pieces():
    rng = np.random.default_rng(3)
    s = rng.standard_normal((6, 20)) @ np.diag(np.linspace(1, 3, 20))
    target = np.eye(20) * (s ** 2).mean()
    cov, lam = bs.shrink(s, target)
    assert 0 < lam <= 1 and np.linalg.eigvalsh(cov).min() > 0
    b, d = bs.factor(cov, 5)
    assert np.allclose((b ** 2).sum(1) + d ** 2, np.diag(cov))  # 每區的變異不能因為壓縮而變小
    x = rng.standard_t(bs.DF, 200_000) * 5
    assert abs(bs.t_scale(x, np.zeros((2, 2))) - 5) < .1
