"""村里頁資料：合併計票、票數守恆、每個檔的形狀與得票同長度。"""
import json

import pytest

import build_village_geo
import build_village_site as b
import slices
from paths import ROOT

VALID_2024 = 13_947_506  # 中選會 2024 總統有效票


def test_joint_count_goes_to_every_member():
    got, left = b.place({"甲村、乙村": [1, 2, 3, 6, 7, 9], "丙村": [1, 1, 1, 3, 3, 4]}, ["丙村", "乙村", "甲村"])
    assert got == [[1, 1, 1, 3, 3, 4], [1, 2, 3, 6, 7, 9, "甲村、乙村"], [1, 2, 3, 6, 7, 9, "甲村、乙村"]] and not left


def test_extra_station_is_not_added_to_villages():
    """成員自己有票時，合併的那一列另外算，不加進任何一個村里。"""
    got, left = b.place({"甲村、乙村": [1, 2, 3, 6, 7, 9], "甲村": [1, 1, 1, 3, 3, 4]}, ["甲村", "乙村"])
    assert got == [[1, 1, 1, 3, 3, 4], 0] and left == [("甲村、乙村", 6)]


@pytest.fixture(scope="module")
def data():
    out = {}
    for county, code in slices.COUNTY_CODE.items():
        a, r = (json.loads(t[t.index(",") + 1:-2]) for t in ((ROOT / "site" / "village" / f"{code}{x}.js").read_text(encoding="utf-8") for x in ("", "-r")))
        assert a["towns"].keys() == r["towns"].keys()
        a["left"] = r["left"]
        for k, t in r["towns"].items():
            a["towns"][k] |= {"p": t["p"], "r": a["towns"][k]["r"] | t["r"]}
        out[county] = a
    return out


def numbers(s: str) -> list[int]:
    out, v, k = [], 0, 0
    for c in s:
        n = ord(c) - 63
        v |= (n & 31) << k
        k += 5
        if n < 32:
            out.append(-(v + 1) // 2 if v & 1 else v // 2)
            v = k = 0
    return out


def unpack(arcs: str, rings: str) -> list[list[list[tuple[int, int]]]]:
    it, lines, x, y = iter(numbers(arcs)), [], 0, 0
    for n in it:
        line = []
        for _ in range(n):
            x, y = x + next(it), y + next(it)
            line.append((x, y))
        lines.append(line)
    it, new, out = iter(numbers(rings)), 0, []
    for n in it:
        rs = []
        for _ in range(n):
            ring = []
            for _ in range(next(it)):
                k = next(it)
                line = lines[new] if k == 0 else lines[new - k][::-1] if k > 0 else lines[new + k]
                new += k == 0
                ring += line[:-1]
            rs.append(ring)
        out.append(rs)
    return out


def test_borders_survive_packing(data):
    """拆成共用邊再拼回來，跟取整後的界線逐點相同（起點可以不同）。"""
    def turn(p):
        i = p.index(min(p))
        return p[i:] + p[:i]

    for county, x in data.items():
        src = slices.read(build_village_geo.OUT / f"{slices.COUNTY_CODE[county]}.json")["towns"]
        want = [[p for p in map(b.snap, src[k][n]) if len(p) > 2] for k, t in x["towns"].items() for n in t["v"]]
        got = unpack(x["arcs"], x["rings"])
        assert [[turn(p) for p in s] for s in got] == [[turn(p) for p in s] for s in want], county


def test_no_vote_is_lost(data):
    total = 0
    for x in data.values():
        total += sum(m[2] for m in x["left"]["P"])
        for t in x["towns"].values():
            total += sum(p[3] for p in t["p"] if p and len(p) == 6) + sum({p[6]: p[3] for p in t["p"] if p and len(p) == 7}.values())
    assert total == VALID_2024


def test_every_village_has_shape_and_rows(data):
    n = 0
    for x in data.values():
        for t in x["towns"].values():
            n += len(t["v"])
            assert len(t["v"]) == len(set(t["v"])) == len(t["p"])
            assert all(len(r) == len(t["v"]) for r in t["r"].values())
            assert not any("\ue000" <= c <= "\uf8ff" for v in t["v"] for c in v)
    assert n == 7781
