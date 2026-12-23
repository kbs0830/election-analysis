"""票數核對、名義換黨、執政年數的口徑（GitHub issue 2）。"""
import pandas as pd
import pytest

import analysis
import validate


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(validate, "errors", [])
    monkeypatch.setattr(validate, "warns", [])


def test_ballots_must_add_up():
    df = pd.DataFrame({"key": ["好", "得票錯", "無效票錯"], "votes": [90, 89, 90], "valid": [90, 90, 90], "invalid": [10, 10, 9], "ballots": [100, 100, 100]})
    validate.check_ballots("x", df)
    assert [w.split(":")[0] for w in validate.warns] == ["x 得票錯", "x 無效票錯"]


def test_nominal_needs_same_person():
    def rec(name, party):
        return [[[name, party, 50.0]], 1.0]

    m = {"cycles": ["2022", "2026"], "nat": {"2022": {"甲": rec("王", 1), "乙": rec("李", 1)}, "2026": {"甲": rec("王", 2), "乙": rec("陳", 2)}}}
    validate.check_nominal({"2026": {"甲": "同一人", "乙": "換了人"}}, m, {"甲", "乙"})
    assert len(validate.errors) == 1 and "乙" in validate.errors[0]


def test_runs_split_finished_from_ongoing(monkeypatch):
    monkeypatch.setattr(analysis, "END", pd.Timestamp("2026-11-28"))
    d = pd.to_datetime(["2014-11-28", "2018-11-28", "2022-11-28", "2026-11-28"])
    res = pd.concat([pd.DataFrame({"area": a, "date": d, "party": list(p)}) for a, p in (("甲", "AABB"), ("乙", "AAAB"))])
    r = analysis.run_table(res)
    assert list(zip(r.area, r.party, r.terms, r.status, r.years.round())) == [
        ("乙", "A", 3, "已結束", 12), ("乙", "B", 1, "新當選", 0), ("甲", "A", 2, "已結束", 8), ("甲", "B", 2, "進行中", 4)]
