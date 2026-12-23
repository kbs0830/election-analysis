"""資料完整性的規則（GitHub issue 1）。全用合成資料，不需要 data/。"""
import pandas as pd

import build_site
import validate
from build_site import INDEP, share_rows
from cec_rows import district_rows, missing_town
from prepare_town import town_key


def test_sanmin_township_is_not_sanmin_district():
    assert town_key("高雄市", "三民鄉") == "那瑪夏"
    assert town_key("高雄市", "那瑪夏鄉") == town_key("高雄市", "那瑪夏區") == "那瑪夏"
    assert town_key("高雄市", "三民區") == "三民"


def test_typo_and_merged_names():
    assert town_key("彰化縣", "褔興鄉") == town_key("彰化縣", "福興鄉") == "福興"
    assert town_key("台南市", "西區") == town_key("台南市", "中區") == "中西"
    assert town_key("台中市", "西區") == "西"


def row(cid, area, votes):
    return {"cand_id": cid, "area_name": area, "ticket_num": votes, "party_name": "甲"}


def test_missing_town_recovered_only_when_every_candidate_matches():
    a = [row(1, "第05選舉區", 334), row(1, "台西鄉", 334), row(1, "第05選舉區", 3302), row(1, "台西鄉", 3302)]
    assert [(r["area_name"], r["ticket_num"]) for r in missing_town(a, [row(1, "麥寮鄉", 2968)])] == [("台西鄉", 334)]
    assert missing_town(a, [row(1, "麥寮鄉", 3000)]) == []  # 對不上就不猜
    assert missing_town([row(1, "第05選舉區", 10)], [row(1, "麥寮鄉", 10)]) == []  # 沒有缺鄉鎮
    assert [r["ticket_num"] for r in district_rows(a)] == [3302]  # 選區合計不重複算那個鄉鎮


def test_all_independent_unit_has_no_lead():
    rows, m, mv, total, indep = share_rows(pd.DataFrame({"party": [INDEP], "votes": [500]}), {INDEP: 0})
    assert (rows, m, mv, total, indep) == ([], 0.0, 0, 500, 500)


def test_council_and_village_agree_on_all_independent(tmp_path, monkeypatch):
    def csv(name, **cols):
        pd.DataFrame(cols).to_csv(tmp_path / name, index=False)

    monkeypatch.setattr(build_site, "PROCESSED", tmp_path)
    base = {"date": ["2022-11-26"], "county": ["連江縣"]}
    csv("council_town.csv", **base, tkey=["東引"], party=[INDEP], votes=[500], town=["東引鄉"])
    csv("council_seats.csv", **base, party=[INDEP], seats=[1])
    csv("council_county_extra.csv", date=[], county=[], party=[], votes=[])
    csv("village_town.csv", **base, town=["東引鄉"], tkey=["東引"], villages=[2], cands=[2], unopposed=[2], female=[0], winners=[2], pending=[0], electors=[900], ballots=[500])
    csv("village_party.csv", **base, town=["東引鄉"], tkey=["東引"], party=[INDEP], winners=[2])
    c = build_site.build_council([{"id": "C", "cycles": "mayor"}])["C"]["town"]["連江縣"]["2022"]["東引"]
    v = build_site.build_village([{"id": "V", "cycles": "mayor"}])["V"]["town"]["連江縣"]["2022"]["東引"]
    for r in (c, v):
        assert r[0] == [[INDEP, 0, 100.0]] and r[1] == 0.0 and r[3] == 0 and r[6] == 100.0


def test_validate_checks_every_cycle(monkeypatch):
    monkeypatch.setattr(validate, "errors", [])
    monkeypatch.setattr(validate, "warns", [])
    rec = [[["甲", 0, 100.0]], 100.0, 50.0, 10, 10]
    towns = {"甲縣": {"t": {"一": 1, "二": 1}}, "乙縣": {"t": {"三": 1}}}
    d = {"cycles": ["2012", "2016"], "dates": {"2012": "2012-01-14", "2016": "2016-01-16"},
         "nat": {"2012": {"甲縣": rec}, "2016": {"甲縣": rec, "乙縣": rec}},
         "town": {"甲縣": {"2012": {"一": rec}, "2016": {"一": rec, "二": [*rec[:4], 0]}}, "乙縣": {"2016": {"三": rec}}}}
    validate.check_party("p", d, {"甲縣", "乙縣"}, towns, exact=True, candidate=True)
    assert validate.errors == ["p 2012 甲縣: 缺鄉鎮 ['二']", "p 2012: 缺縣市 ['乙縣']"]
