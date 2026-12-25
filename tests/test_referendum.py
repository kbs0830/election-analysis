"""公投專題：算法用知道答案的假資料檢查，數字跟原始票數核對。"""
import json

import numpy as np
import pandas as pd
import pytest

import build_referendum as br
from paths import PROCESSED, ROOT

text = (ROOT / "site" / "referendum-data.js").read_text(encoding="utf-8")
R = json.loads(text[text.index("{"):text.rindex("}") + 1])
BY = {c["id"]: c for c in R["cases"]}


@pytest.fixture
def fake():
    rng = np.random.default_rng(3)
    a, b = rng.normal(size=(2, 368))
    w = rng.uniform(1e3, 1e5, 368)
    a, b = a - np.average(a, weights=w), b - np.average(b, weights=w)
    b -= a * (w * a * b).sum() / (w * a * a).sum()  # 兩個方向要真的互不相關，不然轉軸本來就不會完全對上
    y = np.c_[[60 + 8 * a, 40 - 5 * a, 50 + 3 * a, 30 + 4 * b, 70 - 6 * b]].T + rng.normal(0, .4, (368, 5))
    return a, b, w, y


def test_r2_knows_the_answer(fake):
    a, b, w, _ = fake
    x = np.c_[a, b]
    assert br.r2(x, 3 + 2 * a - b, w)[0] == pytest.approx(1)
    noise = np.random.default_rng(4).normal(size=368)
    fit, e = br.r2(x, noise, w)
    assert fit < .05 and np.average(e, weights=w) == pytest.approx(0, abs=1e-9)


def test_axes_find_both_directions(fake):
    a, b, w, y = fake
    load, score = br.orient(*br.axes(y, w)[:2], a, 3, w)
    assert br.corr(score[:, 0], a, w) > .99 and br.corr(score[:, 1], b, w) > .99
    assert (np.abs(load) > .9).tolist() == [[True, False]] * 3 + [[False, True]] * 2
    assert np.sign([load[0, 0], load[1, 0], load[3, 1], load[4, 1]]).tolist() == [1, -1, 1, -1]
    assert np.average(score ** 2, axis=0, weights=w) == pytest.approx([1, 1])


def test_page_matches_the_votes():
    r = pd.read_csv(PROCESSED / "ref_town.csv") if (PROCESSED / "ref_town.csv").exists() else pytest.skip("沒有原始資料")
    keys = [t[0] for t in R["towns"]]
    for i, c in enumerate(R["cases"]):
        n = 1 if c["no"] == "修憲" else int(c["no"])
        x = r[(r.date == c["date"]) & (r.case == n)]
        assert c["agree"] == pytest.approx(x.agree.sum() / x.valid.sum() * 100, abs=.05)
        t = pd.Series((x.agree / x.valid * 1000).to_numpy(), index=x.county + "/" + x.tkey).loc[keys]
        assert np.abs(t.to_numpy() - R["y"][i]).max() <= .501, c["id"]


def test_shape_and_ranges():
    assert len(R["cases"]) == 23 and len(BY) == 23
    assert {len(R[k]) for k in ("towns", "shape", "score")} == {368} and {len(v) for k in "ye" for v in R[k]} == {368}
    for c in R["cases"]:
        assert 0 <= c["ci"][0] <= c["r2"] <= c["ci"][1] <= 1 and c["r2demo"] >= c["r2"], c["id"]


def test_sentences_on_the_page_hold():
    """頁面文字直接寫死的結論，資料變了就要改。"""
    y21, gay = ["2021-17", "2021-18", "2021-19", "2021-20"], ["2018-10", "2018-11", "2018-12", "2018-14", "2018-15"]
    late = [c for c in R["cases"] if c["date"] >= "2018"]
    assert sorted(late, key=lambda c: -c["r2"])[:4] == sorted((BY[k] for k in y21), key=lambda c: -c["r2"])
    assert {c["id"] for c in sorted(late, key=lambda c: c["r2"])[:5]} == set(gay)
    assert max(BY[k]["r2pv"] for k in gay) < .5 < .9 < min(BY[k]["r2pv"] for k in y21)
    old = [c for c in R["cases"] if c["date"] < "2018"]
    assert min(c["r2turn"] for c in old) > .8 > .5 > max(c["r2"] for c in old)
    assert R["axis"]["dpp"][0] > .95 and abs(R["axis"]["dpp"][1]) < .15 and min(R["same"]["late"] + R["same"]["day"]) > .9
    step = R["turnout"]["step"]
    assert step["2018→2021"]["mean"] < 0 < step["2021→2022"]["mean"] and step["2018→2021"]["demo"][2] > .3 and step["2021→2022"]["demo"][2] < -.3
