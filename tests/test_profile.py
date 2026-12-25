"""鄉鎮檔案與下載目錄：跟原始票數、其他頁的數字核對。"""
import hashlib
import io
import json

import numpy as np
import pandas as pd
import pytest

import build_profile as bp

P = bp.read("profile-data.js")
C = bp.read("catalog-data.js")
T = {t["k"]: t for t in P["towns"]}


def csv(name: str) -> pd.DataFrame:
    return pd.read_csv(bp.DOWNLOAD / name, encoding="utf-8-sig")


def test_missing_party_is_not_zero():
    t = pd.DataFrame([["甲", "一", "2020-01-01", bp.TRIO[0], 30], ["甲", "一", "2020-01-01", "其他", 70], ["甲", "一", "2024-01-01", bp.TRIO[0], 0], ["甲", "一", "2024-01-01", bp.TRIO[1], 5]], columns=["county", "tkey", "date", "party", "votes"])
    assert bp.lines(t) == {"甲/一": [["2020-01-01", 30.0, None], ["2024-01-01", 0.0, 100.0]]}


def test_percentile_and_rank():
    assert bp.percentile(np.array([1, 2, 2, 5])) == [0, 33, 33, 100] and bp.ranks([3, 1, 1, 9]) == [3, 1, 1, 4]


def test_every_town_is_complete():
    assert len(T) == 368
    for k, t in T.items():
        assert len(t["P"]) == 8 and len(t["x"]) == 6 and len(t["like"]) == len(t["far"]) == 3 and t["M"] and t["L"] and t["C"], k
        assert all(P["towns"][j]["k"].split("/")[0] != k.split("/")[0] for j, _ in t["like"] + t["far"]), k
        assert all(abs(f[0] - sum(f[1:])) <= 2 for f in t["flow"]), k
        assert all(q == sorted(q) for q in t["v"]["q"]), k


def test_president_matches_other_pages():
    h, m = bp.read("history-data.js"), bp.read("model-data.js")
    for (k, _), share in zip(h["towns"], h["share"]):
        assert np.abs(np.array([p[0] for p in T[k]["P"]]) - np.array(share) / 100).max() < .06, k
    for i, (k, _) in enumerate(m["towns"]):
        assert T[k]["P"][7][:2] == pytest.approx([m["party"][0]["y"][i], m["party"][1]["y"][i]], abs=.11), k


def test_villages_add_up_to_towns():
    """村里檔加起來要等於鄉鎮檔。村里地圖那份少了對不到村里界的里，不能拿來加總。"""
    v, t = csv("president_2024_village.csv"), csv("president_town.csv")
    assert (v[bp.CANDS].sum(axis=1) == v.有效票).all() and not v.duplicated(["縣市", "鄉鎮市區", "村里"]).any()
    v = v.groupby(["縣市", "鄉鎮市區"])[bp.CANDS].sum()
    t = t[t.投票日 == "2024-01-13"].pivot_table(index=["縣市", "鄉鎮市區"], columns="政黨", values="得票", aggfunc="sum")[bp.TRIO].loc[v.index]
    gap = np.abs(v.to_numpy() - t.to_numpy()).sum(1)
    assert len(v) == 368 and gap.max() == 0, v.index[gap > 0].tolist()


def test_catalog_describes_the_files():
    assert len(C["files"]) == 13
    for f in C["files"]:
        b = (bp.SITE / f["file"]).read_bytes()
        t = pd.read_csv(io.BytesIO(b), encoding="utf-8-sig")
        assert hashlib.sha256(b).hexdigest() == f["sha256"] and len(b) == f["bytes"] and len(t) == f["rows"], f["file"]
        assert list(t.columns) == [x["name"] for x in f["fields"]] and all(x["description"] for x in f["fields"]), f["file"]
        assert not t["鄉鎮市區"].isna().any() if "鄉鎮市區" in t else True, f["file"]
        assert b"\r\n" not in b, f["file"]
    assert json.dumps(C, ensure_ascii=False).count("SHA") == 0
