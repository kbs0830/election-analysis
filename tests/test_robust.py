"""少見但會發生的狀況（GitHub issue 7）：同額競選、整個鄉鎮同票未定、下載檔不對、圖形簡化。"""
import numpy as np
import pandas as pd
import pytest

import analysis
import build_site
import fetch_geo
from geo import rdp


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
    monkeypatch.setattr(fetch_geo.requests, "get", lambda *a, **k: R())
    with pytest.raises(SystemExit):
        fetch_geo.main()
    assert not list(tmp_path.iterdir())


def test_rdp_keeps_corners_and_drops_collinear():
    pts = np.array([[0, 0], [1, 0.0001], [2, 0], [2, 2]], float)
    assert rdp(pts, 0.01).tolist() == [[0, 0], [2, 0], [2, 2]]


def test_runs():
    assert analysis.runs(list("AABA")) == [(0, 2), (2, 1), (3, 1)]
