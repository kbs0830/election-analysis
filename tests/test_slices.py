import json

import slices
import update


def make(dist):
    x = {"cycles": ["a"], "dates": {"a": "2024-01-01"}, "nat": {"a": {"台北市": 1}}, "town": {"台北市": {"a": {"中山": 1}}, "嘉義市": {"a": {"東": 2}}}, "tname": {"台北市/中山": "中山區", "嘉義市/東": "東區"}}
    for name in slices.FILES:
        slices.dump(dist / f"{name}.json", x)
    slices.dump(dist / "geo-town.json", {"town": {c: {"vb": [0], "t": {}} for c in slices.COUNTY_CODE}})
    slices.dump(dist / "meta.json", {})
    slices.write_slices(dist)
    slices.write_sums(dist)
    return x


def test_cut_and_merge_round_trip(tmp_path):
    x = make(tmp_path)
    assert slices.merge(*slices.cut(x)) == x
    assert slices.read(tmp_path / "by-county/63000/m.json") == {"town": {"a": {"中山": 1}}, "tname": {"台北市/中山": "中山區"}}
    assert "town" not in slices.read(tmp_path / "summary/m.json")
    assert slices.problems(tmp_path) == []


def test_tampering_is_caught(tmp_path):
    make(tmp_path)
    slices.dump(tmp_path / "by-county/63000/m.json", {"town": {"a": {"中山": 9}}, "tname": {"台北市/中山": "中山區"}})
    assert slices.problems(tmp_path) == ["m: 切片拼回去跟整包不同", "SHA256SUMS 不符：by-county/63000/m.json"]


def test_missing_and_extra_files_are_caught(tmp_path):
    make(tmp_path)
    slices.dump(tmp_path / "extra.json", {})
    (tmp_path / "meta.json").unlink()
    assert slices.problems(tmp_path) == ["SHA256SUMS 不符：extra.json", "SHA256SUMS 不符：meta.json"]


def test_county_codes_match_map():
    text = (slices.ROOT / "site" / "data" / "geo.js").read_text(encoding="utf-8")
    assert set(slices.COUNTY_CODE) == set(json.loads(text[text.index("=") + 1:].rstrip(";\n"))["county"])
    assert len(set(slices.COUNTY_CODE.values())) == 22


def test_known_dates_without_dist(tmp_path, monkeypatch):
    """GitHub Actions 沒有 dist，要能從進 git 的網頁資料知道已有哪些屆次。"""
    monkeypatch.setattr(update, "DIST", tmp_path)
    have = {d["id"]: update.have(d) for d in update.DATASETS}
    assert "2024-01-13" in have["P"] & have["L"]
    assert all("2026-11-28" in have[i] for i in "MCV")
    assert {("2026-11-28", 22, "N"), ("2022-11-26", 1, "A")} <= have["R"]
