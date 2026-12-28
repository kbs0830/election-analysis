"""開票之夜：網頁裡的推估（site/needle.html）跟 Python 直接解整個矩陣的答案要一樣；資料跟官方總數、校準結果跟頁面說的一致。"""
import base64
import json
import shutil
import subprocess

import numpy as np
import pytest

import build_needle as bn
from paths import ROOT

node = pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")
F = json.loads((ROOT / "site" / "needle-data.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";"))


def u16(s):
    return np.frombuffer(base64.b64decode(s), "<u2").astype(float)


EL, COUNT = u16(F["el"]), np.array(F["count"])
V = np.repeat(np.arange(len(COUNT)), COUNT)
VT = np.repeat(np.arange(len(F["towns"])), [len(n.split("、") if isinstance(n, str) else n) for n in F["names"]])
TC = np.array([t[0] for t in F["towns"]])
VOTES = {k: np.array([u16(x) for x in r["votes"]]) for k, r in F["race"].items()}


def run(mode, data):
    return json.loads(subprocess.run(["node", str(bn.CHECK), mode], input=json.dumps(data).encode(), capture_output=True, check=True).stdout)


def dense(race, order):
    """不分層消去，直接把全部已開的所寫成一個大矩陣來解。"""
    nv, h = len(COUNT), F["H"]
    d, k, t = (u16(x) / 60000 for x in F["base"])
    base = np.column_stack([d, k, 1 - d - k])
    z = lambda x: (x - x.mean()) / x.std()
    logs = np.bincount(V, np.log(EL)) / COUNT
    size = z(logs)
    town = np.array([t[2] for t in F["towns"]])[VT]
    x = np.column_stack([np.ones(nv), z(d), z(k), size, *[z(c) for c in town.T], (size ** 2 - 1) / np.sqrt(((size ** 2 - 1) ** 2).mean())])
    dz = (np.log(EL) - logs[V]) / .13
    want = EL * t[V]
    each = np.bincount(V, want) / COUNT
    votes = VOTES[race]
    valid, seen = votes[:-1].sum(0), np.zeros(len(EL), bool)
    seen[order] = True
    i = np.asarray(order)

    def design(v, dev):  # 人口條件、縣市、鄉鎮、村里
        n = len(v)
        out = np.zeros((n, x.shape[1] + 1 + len(F["counties"]) + len(TC) + nv))
        p = x.shape[1] + 1
        out[:, :p - 1], out[:, p - 1] = x[v], dev
        for col in (p + TC[VT[v]], p + len(F["counties"]) + VT[v], p + len(F["counties"]) + len(TC) + v):
            out[np.arange(n), col] = 1
        return out

    left = np.bincount(V[~seen], want[~seen], nv)
    dev = np.divide(np.bincount(V[~seen], (want * dz)[~seen], nv), left, out=np.zeros(nv), where=left > 0)
    new = design(np.arange(nv), dev)

    def solve(y, chance, h):
        q, df, room = 0., 0, 0.
        for v in np.unique(V[i]):
            m = V[i] == v
            if m.sum() > 1:
                w = valid[i][m]
                q += (w[:, None] * (y[m] - w @ y[m] / w.sum()) ** 2).sum()
                df += m.sum() - 1
                room += w.sum() - (w ** 2).sum() / w.sum()
        e = h["n"] * max(0, (q / chance - df + 16) / (room + 16000))
        p = x.shape[1] + 1
        prior = np.r_[100, np.full(p - 1, h["b"]), np.full(len(F["counties"]), h["c"]), np.full(len(TC), h["t"]), np.full(nv, h["v"])]
        a = design(V[i], dz[i])
        cov = (a * prior) @ a.T + np.diag(e + h["n"] / valid[i])
        inv = np.linalg.inv(cov)
        gain = (new * prior) @ a.T
        scale = (5 * np.eye(y.shape[1]) + y.T @ inv @ y) / (5 + len(i))

        def spread(w, noise):  # 兩個大數相減會丟掉精度，所以寫成平方和（Joseph 形式）
            g = new.T @ w
            k = np.linalg.solve(cov, (a * prior) @ g)
            r = g - a.T @ k
            return (r.T * prior) @ r + (k.T * (e + h["n"] / valid[i])) @ k + (w.T * noise) @ w
        return gain @ inv @ y, scale, e, spread

    share = votes[:3].T / valid[:, None]
    now = votes[:3][:, i].sum(1) / valid[i].sum()
    ys, ss, es, vs = solve(share[i] - base[V[i]], (now * (1 - now)).sum(), h["s"])
    yu, su, eu, vu = solve(np.log(valid[i] / want[i])[:, None], .28, h["u"])
    w = left * np.exp(yu[:, 0])
    out = []
    for where in (np.ones(nv, bool), TC[VT] == 0):
        part = np.where(where, w, 0)
        got = votes[:3][:, i[where[V[i]]]].sum(1)
        total = valid[i[where[V[i]]]].sum() + part.sum()
        y = (got + part @ (base + ys)) / total
        noise = lambda e, n: np.divide(each * e + n, w, out=np.zeros(nv), where=w > 0)
        cov = ss * vs(part[:, None], noise(es, h["s"]["n"])) + su[0, 0] * vu(part[:, None] * (base + ys - y), noise(eu, h["u"]["n"]))
        out.append((y, cov / total ** 2 * F["widen"] ** 2))
    return out


@node
@pytest.mark.parametrize("race,seed", [("P", 1), ("L", 2)])
def test_layers_equal_solving_everything_at_once(race, seed):
    rng = np.random.default_rng(seed)
    some = rng.choice(len(COUNT), 220, replace=False)
    order = np.flatnonzero(np.isin(V, some) & (rng.random(len(V)) < .8)).tolist()  # 同里有好幾個所，也有只開一部分的
    js = run("estimate", {"F": F, "race": race, "order": order})
    for got, (share, cov) in zip((js["all"], js["county"][0]), dense(race, order)):
        assert np.allclose(got["share"], share, atol=1e-7)
        assert np.allclose(np.reshape(got["cov"], (3, 3)), cov, rtol=1e-5, atol=1e-12)


@node
def test_radar_when_everyone_nearby_voted():
    """同鄉鎮其他已開的所投票率都是 100%（讀進來的檔案才會有）：投票率特別低的那個所還是要列出來。"""
    votes = VOTES["P"].copy()
    town = np.flatnonzero(VT[V] == VT[V[0]])
    odd = int(town[np.argmax(EL[town])])
    full = town[town != odd]
    votes[0, full] += EL[full] - votes[:, full].sum(0)
    votes[:, odd] = np.floor(votes[:, odd] * .5)
    order = np.unique(np.r_[town, np.arange(0, len(EL), 40)]).tolist()
    found = [r for r in run("radar", {"F": F, "race": "P", "order": order, "votes": votes.tolist()}) if r["i"] == odd and r["kind"] == "turnout"]
    assert len(found) == 1 and found[0]["ref"] == pytest.approx(1) and found[0]["x"] < .6 and found[0]["z"] < -4


@node
def test_everything_counted_is_the_official_result():
    js = run("estimate", {"F": F, "race": "P", "order": list(range(len(EL)))})
    assert VOTES["P"][:3].sum(1).tolist() == [5586019, 4671021, 3690466]  # 中選會公告
    assert np.allclose(js["all"]["share"], VOTES["P"][:3].sum(1) / 13947506) and np.allclose(js["all"]["cov"], 0)
    assert js["all"]["done"] == 1


def test_phase0_and_size():
    p = F["phase0"]
    assert p["boxes"] == len(EL) == 17795 and p["villages"] == len(COUNT) == 7738 and p["same"] / p["boxes"] >= .99 and p["voters"] >= .99
    import gzip
    assert len(gzip.compress((ROOT / "site" / "needle-data.js").read_bytes())) < 1.5e6


def test_calibration_is_inside_the_limits():
    """500 組順序（小所先、隨機各半）合起來，95% 範圍要包住 90–99%；每一種順序都要比直接累計準，而且沒有判錯勝負。"""
    for race in "PL":
        for at in (.05, .1, .2, .5):
            rows = [r for r in F["check"] if r["race"] == race and r["at"] == at]
            main = [r for r in rows if r["order"] != "region"]
            assert sum(r["tracks"] for r in main) == 500
            assert .9 <= np.mean([r["c95"] for r in main]) <= .99
            assert all(r["rmse"] < r["naive"] / 2 + .01 and r["wrong"] == 0 for r in rows)
