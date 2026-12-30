"""候選人個人票：總票數、個人票差的定義、選區分類，以及用知道答案的資料確認統計方法。"""
import csv
import json
from collections import defaultdict

import numpy as np
import pytest

import build_personal as m
from paths import PROCESSED, RAW, ROOT

D = json.loads((ROOT / "site" / "personal-vote-data.js").read_text(encoding="utf-8").removeprefix("window.PERSONAL=").rstrip(";\n"))
KMT, DPP = 0, 1


def test_every_district():
    """五屆 × 73 區；鄉鎮加起來等於選區，每區剛好一位當選人而且票最多。"""
    assert len(D["dist"]) == 365 and D["parties"][:2] == [m.KMT, m.DPP]
    for d in D["dist"]:
        votes = [p[2] for p in d["p"]]
        assert sum(votes) == d["v"] == sum(t[2] for t in d["t"])
        assert [sum(t[3][i] for t in d["t"]) for i in range(len(votes))] == votes
        assert [p[5] for p in d["p"]] == [1] + [0] * (len(votes) - 1) and votes == sorted(votes, reverse=True)
        assert sum({p[1]: p[3] or 0 for p in d["p"]}.values()) <= 100.01


def test_kinds_and_average():
    """有大黨沒提名、或兩張票選民差太多的選區不算同黨平均；其他選區裡，每屆每黨的平均剛好是 0。"""
    extra = defaultdict(list)
    for d in D["dist"]:
        who = [p[1] for p in d["p"]]
        assert (d["k"] == 2) == (KMT not in who or DPP not in who)
        if d["k"] == 0:  # 兩黨對決：兩人的票差總和 ＝ 其他政黨的政黨票 − 其他候選人的得票
            a, b = (next(p for p in d["p"] if p[1] == j) for j in (KMT, DPP))
            rest = d["v"] - a[2] - b[2]
            assert sum(p[2] / d["v"] * 100 - p[3] for p in (a, b)) == pytest.approx((100 - a[3] - b[3]) - rest / d["v"] * 100, abs=.02)
            assert all(p[2] / d["v"] < .1 for p in d["p"] if p is not a and p is not b)
        for p in d["p"]:
            assert (p[4] is not None) == (d["k"] != 2 and not d["u"] and p[1] in (KMT, DPP) and max(who.count(KMT), who.count(DPP)) == 1)
            if p[4] is not None:
                extra[d["y"], p[1]].append(p[4])
    assert len(extra) == 10 and all(abs(np.mean(v)) < .06 for v in extra.values())


def test_unlike_electorates_are_left_out():
    """台東、花蓮每一屆都要排除：政黨票含原住民選民，區域立委不含。"""
    out = {(d["y"], d["d"]) for d in D["dist"] if d["u"]}
    assert {(y, c) for y in m.YEARS for c in ("台東縣", "花蓮縣")} <= out and len(out) == D["stats"]["every"]["n"] < 20


def test_csv_matches_page():
    with open(ROOT / "site" / "download" / "legislator_candidates.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == sum(len(d["p"]) for d in D["dist"]) and sum(int(r["得票"]) for r in rows) == sum(d["v"] for d in D["dist"])
    for r in rows:
        assert (r["政黨票得票率"] == "") == (r["個人票差"] == "")
        assert r["個人票差"] == "" or float(r["得票率"]) - float(r["政黨票得票率"]) == pytest.approx(float(r["個人票差"]), abs=.011)


def world(rng, inc, n=600):
    """現任多 inc 點的假資料：(年, 得票差, 政黨票差, 現任方向, 分類)。"""
    out = []
    for i in range(n):
        x, z = rng.normal(0, 12), int(rng.integers(-1, 2))
        out.append((2008 + i % 5 * 4, 3 + x + inc * z + rng.normal(0, 5), x, z, "duel"))
    return out


def test_incumbent_effect_is_recovered():
    rng = np.random.default_rng(3)
    assert m.fit_incumbent(world(rng, 7)) == pytest.approx(7, abs=.8)
    assert m.fit_incumbent(world(rng, 0)) == pytest.approx(0, abs=.8)


def test_shuffle_finds_a_real_pattern_only():
    rng = np.random.default_rng(5)

    def cands(slope):
        return [{"year": 2008 + i % 5 * 4, "margin": (g := rng.uniform(0, 30)), "list_share": 10.0, "share": 8 + slope * g + rng.normal(0, 2)} for i in range(75)]
    assert m.shuffle_p(cands(.2), rng)[1] < .01
    assert np.mean([m.shuffle_p(cands(0), rng)[1] <= .05 for _ in range(12)]) <= .25


def test_summary_is_consistent():
    s = D["stats"]
    assert [y["y"] for y in s["years"]] == list(m.YEARS) and sum(y["n"] for y in s["years"]) == s["n"]
    assert s["inc_ci"][0] < s["inc"] < s["inc_ci"][1] and sum(b[2] for b in s["keep"]["bins"]) == s["keep"]["n"]
    assert all(y["ci"][0] < y["r2"] < y["ci"][1] for y in s["years"])


@pytest.mark.skipif(not (RAW / "legislator").exists() or not (PROCESSED / "leg_town.csv").exists(), reason="需要中選會原始檔")
def test_totals_match_the_published_files():
    """跟另一支腳本整理的各黨得票（leg_town.csv）和政黨票（leg_pv.csv）逐屆逐黨比。"""
    want = defaultdict(int)
    with open(PROCESSED / "leg_town.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            want[r["date"], r["party"]] += int(r["votes"])
    got = defaultdict(int)
    for d in D["dist"]:
        for p in d["p"]:
            got[m.YEARS[d["y"]], D["parties"][p[1]]] += p[2]
    assert dict(got) == {k: v for k, v in want.items() if k[0] in m.YEARS.values()}


def test_town_names_match_the_rest_of_the_site():
    """鄉鎮名用「台」，不然跟其他頁對不上，英文版也查不到。"""
    towns = {t[0] for d in D["dist"] for t in d["t"]}
    assert {"台東市", "霧台鄉", "台西鄉"} <= towns and not any("臺" in t for t in towns)


def test_places_split_by_number():
    """同一屆有兩個選區的鄉鎮完全一樣就加區號；分不開要停。不用原始檔，CI 上也會跑。"""
    row = lambda y, no, towns, dist=None: {"year": y, "county": "新北市", "no": no, "dist": dist or f"新北市{no}", "towns": towns}  # noqa: E731
    key = m.places([row(2020, 6, "板橋區"), row(2020, 7, "板橋區"), row(2024, 6, "板橋區"), row(2024, 7, "板橋區"), row(2024, 1, "淡水區")])
    assert key[2020, "新北市6"] == key[2024, "新北市6"] != key[2024, "新北市7"] == key[2020, "新北市7"]
    assert key[2024, "新北市1"][-1] == 0
    with pytest.raises(ValueError, match="分不開"):
        m.places([row(2024, 6, "板橋區"), row(2024, 6, "板橋區", "另一個")])


@pytest.mark.skipif(not (RAW / "legislator").exists() or not (PROCESSED / "leg_town.csv").exists(), reason="需要中選會原始檔")
def test_same_place_across_terms():
    """板橋區分成第 6、第 7 選區，跨屆要配對到同一區；連任的人都要算在「同一人」那組。"""
    t = m.table()
    m.add_extra(t)
    key = m.places(t)
    ban = {(r["year"], r["no"]): key[r["year"], r["dist"]] for r in t if r["towns"] == "板橋區" or r["towns"] == "板橋市"}
    assert len(ban) == 10 and len(set(ban.values())) == 2 and all(k[-1] == no for (_, no), k in ban.items())
    same, other = m.follow(t)
    assert {("林鴻池", 2012), ("林國春", 2020), ("林國春", 2024), ("張宏陸", 2020), ("張宏陸", 2024)} <= {x[2:] for x in same}
    assert not {x[2:] for x in same} & {x[2:] for x in other} and "何智輝" not in {x[2] for x in other}
    assert [(r["name"], r["extra"]) for r in t if r["split"] and r["party"] == m.KMT] == [("徐耀昌", None), ("何智輝", None)]
