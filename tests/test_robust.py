"""少見但會發生的狀況（GitHub issue 7）：同額競選、整個鄉鎮同票未定、下載檔不對、圖形簡化。"""
import re
import threading

import numpy as np
import pandas as pd
import pytest

import analysis
import build_site
import fetch_geo
import http_client
import update
from geo import rdp
from paths import ROOT


def test_single_candidate_election():
    el = pd.DataFrame({"area": ["甲"], "date": pd.to_datetime(["2026-11-28"]), "cand_name": ["王"], "party_name": ["A"], "votes": [100], "pct": [100.0], "is_winner": [True]})
    r = analysis.build_results(el).iloc[0]
    assert (r.winner, r.runner_up, r.margin_pct, r.margin_votes) == ("王", "", 100.0, 100)


def test_unit_without_result_is_left_out():
    tv = pd.DataFrame({"cyc": ["2026"] * 2, "county": ["甲"] * 2, "tkey": ["一", "二"], "town": ["一鄉", "二鄉"]})
    nat, town, _ = build_site.assemble(tv, lambda *a: ["ok"], lambda cy, c, tk, g: None if tk == "一" else ["ok"])
    assert nat == {"2026": {"甲": ["ok"]}} and town == {"甲": {"2026": {"二": ["ok"]}}}


def test_download_with_wrong_hash_is_not_saved(tmp_path, monkeypatch):
    class R:
        content = b"x"

        def raise_for_status(self):
            pass

    monkeypatch.setattr(fetch_geo, "RAW", tmp_path)
    monkeypatch.setattr(fetch_geo.http_client, "get", lambda *a, **k: R())
    with pytest.raises(SystemExit):
        fetch_geo.main()
    assert not list(tmp_path.iterdir())


def test_rdp_keeps_corners_and_drops_collinear():
    pts = np.array([[0, 0], [1, 0.0001], [2, 0], [2, 2]], float)
    assert rdp(pts, 0.01).tolist() == [[0, 0], [2, 0], [2, 2]]


def test_runs():
    assert analysis.runs(list("AABA")) == [(0, 2), (2, 1), (3, 1)]


def test_requests_are_spaced_and_refusal_stops(monkeypatch):
    slept, clock = [], [100.0]
    monkeypatch.setattr(http_client, "_next", 0.0)
    monkeypatch.setattr(http_client.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(http_client.time, "sleep", slept.append)
    for _ in range(3):
        http_client._wait_turn()
    assert [round(x, 6) for x in slept] == [0, http_client.GAP, 2 * http_client.GAP]

    sent = []
    monkeypatch.setattr(http_client, "_refused", threading.Event())

    class S:
        def get(self, url, timeout):
            sent.append(url)
            return type("R", (), {"status_code": 429})()

    monkeypatch.setattr(http_client._local, "session", S(), raising=False)
    for _ in range(2):
        with pytest.raises(SystemExit):
            http_client.get("https://example.invalid")
    assert len(sent) == 1  # 被拒絕之後就不再送


def test_check_finds_a_new_case_on_a_known_date(monkeypatch):
    ref = next(d for d in update.DATASETS if d["kind"] == "referendum")
    case = {"vote_date": "2018-11-24", "case_type": "N", "theme_name": ""}
    lists = {"N": [{**case, "case_no": 16}, {**case, "case_no": 99}], "A": [{**case, "case_type": "A", "case_no": 1}]}
    monkeypatch.setattr(update, "DATASETS", [ref])
    monkeypatch.setattr(update, "get", lambda url: [{"theme_items": lists[url[-6]]}])
    assert update.check_new() == ["公投 2018-11-24 修憲複決案1", "公投 2018-11-24 案99"]


def test_place_names_use_one_character():
    for f in (ROOT / "site" / "data").glob("*.js"):
        assert not re.search("臺[東西北中南]|霧臺", f.read_text(encoding="utf-8")), f.name
