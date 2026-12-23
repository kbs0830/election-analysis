"""議員席次：每一場選舉（區域／平地／山地）用自己的縣市代碼表，席次要等於官方當選人數。"""
import json

import pytest

import prepare_council as pc
from cec_rows import top_by_district


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"x": rows}, ensure_ascii=False), encoding="utf-8")


def cand(i, votes, win):
    return {"cand_id": i, "party_name": "A", "ticket_num": votes, "is_victor": "*" if win else " ", "area_name": "第1選舉區", "area_code": "01"}


def win(code, name, i):
    return {**cand(i, 1, True), "prv_code": "01", "city_code": code, "area_name": name}


def county(code, name, n):
    return {"prv_code": "01", "city_code": code, "area_name": name, "elected_num": n}


@pytest.fixture
def raw(tmp_path, monkeypatch):
    monkeypatch.setattr(pc, "COUNCIL", tmp_path)
    monkeypatch.setattr(pc, "district_rows", lambda rows: rows)
    monkeypatch.setattr(pc, "missing_town", lambda a, d: [])
    # 同一個代碼 01_002：區域是宜蘭縣、平地原住民是桃園縣
    write(tmp_path / "official_T2_2002-01-26_T1.json", [county("002", "宜蘭縣", 1)])
    write(tmp_path / "official_T2_2002-01-26_T2.json", [county("002", "桃園縣", 1)])
    write(tmp_path / "T2_2002-01-26_T1" / "A_01_002.json", [cand("a", 100, True), cand("b", 50, False)])
    write(tmp_path / "T2_2002-01-26_T1" / "D_01_002.json", [{**cand("a", 100, True), "area_name": "宜蘭市"}, {**cand("b", 50, False), "area_name": "宜蘭市"}])
    write(tmp_path / "cands_T2_2002-01-26_T1.json", [win("002", "宜蘭縣", "a")])
    write(tmp_path / "cands_T2_2002-01-26_T2.json", [win("002", "桃園縣", "c")])
    return tmp_path


def test_same_code_is_a_different_county_in_each_contest(raw):
    _, seats, _ = pc.load()
    assert seats.groupby("county").seats.sum().to_dict() == {"宜蘭縣": 1, "桃園市": 1}


def test_seats_that_differ_from_official_stop_the_build(raw):
    write(raw / "official_T2_2002-01-26_T2.json", [county("002", "桃園縣", 2)])
    with pytest.raises(SystemExit, match="席次"):
        pc.load()


def test_missing_county_file_stops_the_build(raw):
    write(raw / "official_T2_2002-01-26_T1.json", [county("002", "宜蘭縣", 1), county("003", "苗栗縣", 0)])
    with pytest.raises(SystemExit, match="苗栗縣"):
        pc.load()


def test_winners_from_votes_follow_the_official_number_and_women_quota():
    def c(i, area, votes, sex):
        return {"cand_id": i, "area_code": area, "ticket_num": votes, "cand_sex": sex, "party_name": i}

    def d(area, n, women):
        return {"area_code": area, "area_name": area, "elected_num": n, "elected_female_num": women}

    cands = [c("a", "1", 90, "1"), c("b", "1", 80, "1"), c("c", "1", 10, "2"), c("a", "1", 5, "1"), c("x", "2", 7, "1"), c("y", "2", 8, "1")]
    assert [r["cand_id"] for r in top_by_district(cands, [d("1", 2, 1), d("1", 1, 0), d("2", 1, 0)])] == ["a", "c", "y"]
    with pytest.raises(SystemExit):
        top_by_district(cands, [d("2", 1, 1)])
