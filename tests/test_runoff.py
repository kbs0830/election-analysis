"""兩輪決選：門檻公式的不變量、頁面程式跟 Python 算的一樣、資料跟公開的 CSV 對得上。"""
import csv
import json
import re
import shutil
import subprocess
from collections import Counter

import pytest

import build_runoff as m
from paths import ROOT

D = json.loads(re.sub(r"^window\.RUNOFF=|;\s*$", "", (ROOT / "site" / "runoff-data.js").read_text(encoding="utf-8")))
DOWN = ROOT / "site" / "download"


def rows(name):
    with open(DOWN / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def second(a, b, rest, share, away=0.0):
    """第二輪兩人的票。"""
    come = (1 - away) * rest
    return a + come * (1 - share), b + come * share


@pytest.mark.parametrize("r", D["races"], ids=lambda r: f"{r[1]}{r[2]}")
def test_threshold(r):
    """第一名沒過半；剛好在門檻上就平手，多一點第二名贏、少一點第一名贏；全部流向第二名一定換人。"""
    (_, _, a), (_, _, b) = r[5]
    rest = r[4] - a - b
    assert a * 2 < r[4] and a > b and rest > 0 and r[6] >= 3
    for away in (0, .2, .5):
        p = m.need(a, b, rest, away)
        x, y = second(a, b, rest, p, away)
        assert x == pytest.approx(y, abs=1e-3) and p > .5
        assert (lambda q: q[1] > q[0])(second(a, b, rest, p + .001, away)) and (lambda q: q[1] < q[0])(second(a, b, rest, p - .001, away))
    x, y = second(a, b, rest, 1)
    assert y == b + rest > x == a


def test_majority_never_changes():
    """第一名過半的話，其他人的票全給第二名也贏不了。"""
    for a, b, rest in ((501, 400, 99), (51, 25, 24), (1000, 0, 999)):
        assert m.need(a, b, rest) > 1 and second(a, b, rest, 1)[1] < a


def test_ranked_choice_final_two():
    """第三名就算拿到後面所有人的票也追不上第二名，複選制的最後兩人才一定是第一輪的前兩名。"""
    assert m.sure([40, 35, 25]) and m.sure([40, 30, 16, 13]) and not m.sure([40, 30, 16, 14])


def test_matches_public_files():
    """總統、縣市長、區域立委不過半的場次與前兩名的票，跟網站公開的三個 CSV 一樣；多出來的只有合併前的縣市。"""
    got = {(r[0], r[1], r[2]): (r[4], r[5][0][2], r[5][1][2]) for r in D["races"]}
    want = {}
    for k, name, place in (("P", "president_town.csv", lambda r: "總統"), ("C", "mayor_town.csv", lambda r: r["縣市"]), ("L", "legislator_candidates.csv", lambda r: (r["縣市"], int(r["選區"])))):
        by = {}
        for r in rows(name):
            by.setdefault((int(r["投票日"][:4]), place(r)), Counter())[r["候選人"], r["政黨"]] += int(r["得票"])
        for (y, d), c in by.items():
            v = sorted(c.values(), reverse=True)
            if v[0] * 2 < sum(v):
                want.setdefault(k, []).append((y, d, (sum(v), v[0], v[1])))
    assert {k: len(v) for k, v in want.items()} == {"P": 2, "C": 44, "L": 103}
    assert all(got["P", y, d] == n for y, d, n in want["P"])
    left = Counter(v for (k, *_), v in got.items() if k == "C") - Counter(n for *_, n in want["C"])
    old = [d for (k, y, d), v in got.items() if k == "C" and v in left]
    assert len(old) == 9 == sum(left.values()) and {d[:2] for d in old} <= {"台中", "台南", "高雄"} and all(y < 2010 for (k, y, d), v in got.items() if k == "C" and v in left)
    assert Counter((y, n) for y, _, n in want["L"]) == Counter((y, v) for (k, y, _), v in got.items() if k == "L")


def test_seats_total():
    """每一屆區域立委 73 席。"""
    assert {y: sum(s.values()) for y, s in D["seats"].items()} == dict.fromkeys(("2008", "2012", "2016", "2020", "2024"), 73)
    assert D["seats"]["2024"]["中國國民黨"] == 36 and D["seats"]["2008"]["中國國民黨"] == 57


@pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")
def test_page_uses_the_same_formula():
    """直接執行頁面裡的門檻算式，跟 Python 逐場比。"""
    page = (ROOT / "site" / "runoff.html").read_text(encoding="utf-8")
    line = re.search(r"const need=\(d,a\)=>[^,]+(?:\([^)]*\)[^,]*)*,", page).group(0).rstrip(",")
    js = f"window={{}};{(ROOT / 'site' / 'runoff-data.js').read_text(encoding='utf-8')}\n{line};console.log(JSON.stringify(window.RUNOFF.races.map(q=>[0,.2,.5].map(a=>need({{v:q[5],o:q[4]-q[5][0][2]-q[5][1][2]}},a)))))"
    out = json.loads(subprocess.run(["node", "-"], input=js, capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert len(out) == len(D["races"])
    for r, got in zip(D["races"], out, strict=True):
        a, b = r[5][0][2], r[5][1][2]
        assert got == [m.need(a, b, r[4] - a - b, w) for w in (0, .2, .5)]


def test_download_matches():
    """下載檔跟頁面同一份資料，門檻四捨五入到小數兩位。"""
    f = rows("runoff.csv")
    assert len(f) == len(D["races"])
    for r, q in zip(f, D["races"], strict=True):
        a, b, rest = int(r["第一名得票"]), int(r["第二名得票"]), int(r["其他人得票"])
        assert (r["選區"], int(r["有效票"]), a, b) == (q[2], q[4], q[5][0][2], q[5][1][2]) and a + b + rest == int(r["有效票"])
        assert float(r["第二名要拿到幾成"]) == pytest.approx(m.need(a, b, rest) * 100, abs=.0051)
