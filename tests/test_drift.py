"""立委席次分配：重現現行 73 席與中選會公布的試算，席次總和、下限、單調性，推估與實際分開。"""
import json
import re

import pytest

import build_drift as m
from paths import ROOT

D = json.loads(re.sub(r"^window\.DRIFT=|;\s*$", "", (ROOT / "site" / "drift-data.js").read_text(encoding="utf-8")))
# 中選會「附件1 以 106 年 8 月底人口數為依據之試算結果」：縣市、非原住民人口、試算席次
CEC = [("台北市", 2668878, 8), ("新北市", 3929464, 12), ("桃園市", 2103445, 6), ("台中市", 2746477, 8), ("台南市", 1878478, 6), ("高雄市", 2743514, 8), ("宜蘭縣", 439958, 1), ("新竹縣", 529308, 2), ("苗栗縣", 544262, 2),
       ("彰化縣", 1277815, 4), ("南投縣", 473539, 2), ("雲林縣", 689288, 2), ("嘉義縣", 506745, 2), ("屏東縣", 772500, 2), ("台東縣", 141026, 1), ("花蓮縣", 237087, 1), ("澎湖縣", 102911, 1), ("基隆市", 362485, 1), ("新竹市", 435751, 1),
       ("嘉義市", 268360, 1), ("金門縣", 134959, 1), ("連江縣", 12564, 1)]


def test_official_worked_example():
    """兩次的基數、每縣市席次、7 席靠餘數，都跟中選會的試算表一樣。"""
    r = m.allot({c: n for c, n, _ in CEC})
    assert r["base"] == (315052, 329879) and r["seats"] == {c: s for c, _, s in CEC} and len(r["extra"]) == 7
    assert r["rest"]["新北市"] == 300795 and r["rest"]["南投縣"] == 143660


def test_reproduces_current_seats():
    """正式基準日 2017 年 11 月底的人口，算出來跟現行席次 0 席差。"""
    assert D["years"]["2017"]["seats"] == D["now"] and sum(D["now"].values()) == m.SEATS and len(D["now"]) == 22


@pytest.mark.parametrize("r", [*D["years"].values(), *D["to"].values()])
def test_totals_floor_and_edges(r):
    """總和 73、每縣市至少 1 席；人口剛好加（減）到門檻才變，少一人就不變；人口增加不會讓自己少席。"""
    assert sum(r["seats"].values()) == m.SEATS and min(r["seats"].values()) >= 1
    for c, n in r["pop"].items():
        s = r["seats"][c]
        got = lambda k, c=c, n=n: m.allot(r["pop"] | {c: n + k})["seats"][c]  # noqa: E731
        if k := r["more"][c]:
            assert got(k) == s + 1 and got(k - 1) == s
        if k := r["less"][c]:
            assert got(-k) == s - 1 and got(1 - k) == s
        steps = [got(int(n * p)) for p in (0, .01, .03, .1, .3)]
        assert steps == sorted(steps)


def test_estimates_are_marked():
    """推估才有機率，加起來約 100%；實際年份沒有。回測四次都在。"""
    assert all("odds" not in r for r in D["years"].values())
    for r in D["to"].values():
        assert all(98 <= sum(o.values()) <= 102 for o in r["odds"].values())
        assert all(str(r["seats"][c]) in r["odds"][c] for c in r["seats"])
    assert all(len(b) == 4 for b in D["back"].values())


def test_towns():
    T = D["towns"]
    assert len(T) == 368 and sum(t[2] for t in T) == 23492074 and sum(t[3] for t in T) == 23420442  # 內政部兩年的全國總數
    up, mid, down = D["groups"]  # 頁面那句「國民黨增加得比較少，其他差不多」
    assert up[7] < mid[7] < down[7] and abs(up[5] - mid[5]) < 1 and abs(up[6] - mid[6]) < 1


@pytest.mark.parametrize(("g", "y", "c", "k"), [("years", "2026", "台南市", 269591), ("years", "2021", "台南市", 291274), ("to", "trend", "台北市", 70447)])
def test_first_threshold(g, y, c, k):
    """基數取整數，門檻附近席次會變了又變回來：要寫最早的那個人數，不是二分搜尋碰到的。"""
    r = D[g][y]
    s = [m.allot(r["pop"] | {c: r["pop"][c] + j})["seats"][c] - r["seats"][c] for j in range(k - 1200, k + 6)]
    assert r["more"][c] == k and s[1200] == 1 and not any(s[:1200]) and 0 in s[1201:]
