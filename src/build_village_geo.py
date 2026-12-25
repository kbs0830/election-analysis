"""村里界 → 每個縣市一個檔 dist/village-geo/<縣市代碼>.json（村里地圖用），以及對名報告。

來源：內政部國土測繪中心「村里界圖(TWD97經緯度)」（2026-11-30 版，src/fetch_village_map.py）。「未編定村里」的 206 塊不收。
三和村（屏東縣瑪家鄉）不在主圖層，單獨放在 Village_Sanhe。
格式：{towns: {鄉鎮: {村里名: [環…]}}}，環＝[x0, y0, dx, dy, …]，單位 1/100000 度，經度已乘 cos24°、緯度取負，洞也是一個環（畫的時候用 evenodd）。
名稱以中選會 2026 年的寫法為準：圖資把罕用字寫成 [磘]，同一個鄉鎮裡其他字都相同、而且只有一個可能時才算同一個村里（align）。
用法：python src/build_village_geo.py [容許誤差（度），預設 0.0002，約 20 公尺]
"""
import re
import sys

import numpy as np
import pandas as pd

import geo
import shp
import slices
from fetch_village_map import GEO
from paths import PROCESSED, ROOT
from prepare_town import norm, town_key

OUT = ROOT / "dist" / "village-geo"
LAYERS = ("VILLAGE_NLSC_1151126", "Village_Sanhe")
VARIANT = {"濂": "濓"}  # 圖資用「濂」、中選會用「濓」（新北市瑞芳區濓新里、濓洞里）
UNIT = 100_000


def align(names: set[str], official: set[str]) -> dict[str, str]:
    """同一個鄉鎮裡，圖資村里名 → 中選會村里名；對不到的不列。"""
    out = {n: n for n in names & official}
    left = official - names
    for n in sorted(names - official):
        pat = re.sub(r"\\\[.\\\]", ".", re.escape("".join(VARIANT.get(c, c) for c in n)))
        hit = [o for o in left if re.fullmatch(pat, o)]
        if len(hit) == 1:
            out[n] = hit[0]
            left.discard(hit[0])
    return out


def features() -> dict[tuple[str, str, str], list[np.ndarray]]:
    """{(縣市, 鄉鎮鍵, 村里名): 環}，離村里主體太遠的島不收（同 geo.py 的 FAR）。"""
    raw = {}
    for layer in LAYERS:
        for r, rings in shp.read(GEO, layer):
            if not r["VILLNAME"]:
                continue
            c, t = norm(r["COUNTYNAME"]), norm(r["TOWNNAME"])
            big = max(rings, key=lambda x: abs(shp.area2(x)))
            mid = (big.min(0) + big.max(0)) / 2
            raw[c, town_key(c, t), norm(r["VILLNAME"])] = [x for x in rings if np.hypot(*((x.min(0) + x.max(0)) / 2 - mid)) <= geo.FAR]
    return raw


def rename(raw: dict, official: set[tuple[str, str, str]]) -> dict:
    by, want = {}, {}
    for c, t, v in raw:
        by.setdefault((c, t), set()).add(v)
    for c, t, v in official:
        want.setdefault((c, t), set()).add(v)
    to = {k: align(v, want.get(k, set())) for k, v in by.items()}
    return {(c, t, to[c, t].get(v, v)): x for (c, t, v), x in raw.items()}


def encode(r: np.ndarray) -> list[int]:
    xy = np.round(np.column_stack([r[:, 0] * geo.COS, -r[:, 1]]) * UNIT).astype(int)[:-1]
    xy = xy[np.r_[True, (np.diff(xy, axis=0) != 0).any(1)]]
    return np.vstack([xy[:1], np.diff(xy, axis=0)]).ravel().tolist()


def main() -> None:
    tol = float(sys.argv[1]) if len(sys.argv) > 1 else 0.0002
    d = pd.read_csv(PROCESSED / "village_detail.csv")
    official = {cy: set(zip(g.county, g.tkey, g.village)) for cy, g in d.groupby("cyc")}
    shapes = rename(features(), official["2026"])
    for cy, keys in official.items():
        miss = sorted(keys - set(shapes))
        print(f"{cy}：{len(keys)} 個村里，對到 {(1 - len(miss) / len(keys)) * 100:.2f}%，對不到 {len(miss)}", ["".join(m) for m in miss] if len(miss) < 20 else "")
    print("有界線、2026 沒有選舉資料：", ["".join(k) for k in sorted(set(shapes) - official["2026"])])
    small = geo.simplify({k: shp.geometry(r) for k, r in shapes.items()}, tol, 0.0004)
    out: dict = {}
    points = 0
    for (c, t, v), x in small.items():
        rings = [encode(r) for r in x["rings"] + x["holes"]]
        rings = [r for r in rings if len(r) >= 6]
        if not rings:
            raise SystemExit(f"{c}{t}{v} 簡化後沒有形狀，容許誤差太大")
        points += sum(len(r) // 2 for r in rings)
        out.setdefault(c, {}).setdefault(t, {})[v] = rings
    for c, towns in out.items():
        slices.dump(OUT / f"{slices.COUNTY_CODE[c]}.json", {"towns": towns})
    print(f"{len(small)} 個村里，{points:,} 個點，平均 {points / len(small):.1f}")


if __name__ == "__main__":
    main()
