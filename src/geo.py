"""地圖幾何：簡化後的縣市界與鄉鎮界 → SVG path（等距投影，經度乘 cos24°）。

縣市界、鄉鎮界都來自內政部「鄉鎮市區界線(TWD97經緯度)」（data.gov.tw 資料集 7441，OGDL v1，2025-03-18 版，368 個鄉鎮市區）；
縣市界由鄉鎮合併而成，金門、連江另放左側當小圖。
"""
import math

import numpy as np

import shp
from paths import RAW

COS = math.cos(math.radians(24))
SOURCE, LAYER = "moi_town_1140318.zip", "TOWN_MOI_1140318"
FAR = 0.35  # 度；超過的不畫：東沙、南沙（旗津區）、釣魚臺（頭城鎮）、彭佳嶼等（基隆中正區）
MOVE = {"烏坵鄉": (118.44, 24.33)}  # 移到金門旁邊的空白海面（示意位置）


def rdp(pts: np.ndarray, eps: float) -> np.ndarray:
    """Douglas-Peucker 簡化（迭代版）。"""
    n = len(pts)
    if n < 3:
        return pts
    keep = np.zeros(n, bool)
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        a, b = pts[i], pts[j]
        ab = b - a
        seg = pts[i + 1 : j] - a
        norm = np.hypot(*ab)
        d = np.hypot(*(seg - np.outer(seg @ ab / norm**2, ab)).T) if norm > 0 else np.hypot(*seg.T)
        k = int(d.argmax())
        if d[k] > eps:
            m = i + 1 + k
            keep[m] = True
            stack += [(i, m), (m, j)]
    return pts[keep]


def rings_of(geom: dict, tol: float, min_span: float) -> list[np.ndarray]:
    parts = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    out = []
    for poly in parts:
        r = np.array(poly[0])
        if max(np.ptp(r[:, 0]), np.ptp(r[:, 1])) < min_span:
            continue
        r = rdp(r, tol)
        if len(r) >= 4:
            out.append(r)
    return out


def hole_rings(geom: dict, tol: float, min_span: float) -> list[np.ndarray]:
    """多邊形中間挖掉的洞（例：新北市包著台北市、基隆市）。只存外圍會讓被選中疊到最上層的新北把台北整個蓋住。"""
    parts = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    out = []
    for poly in parts:
        for h in poly[1:]:
            r = np.array(h)
            if max(np.ptp(r[:, 0]), np.ptp(r[:, 1])) < min_span:
                continue
            r = rdp(r, tol)
            if len(r) >= 4:
                out.append(r)
    return out


def to_path(rings: list[np.ndarray], digits: int = 3) -> str:
    d = ""
    for r in rings:
        xy = np.column_stack([r[:, 0] * COS, -r[:, 1]])
        d += "M" + "L".join(f"{x:.{digits}f} {y:.{digits}f}" for x, y in xy) + "Z"
    return d


def anchor(rings: list[np.ndarray]) -> list[float]:
    x, y = shp.centroid(rings)
    return [round(x * COS, 3), round(-y, 3)]


def features() -> list[tuple[str, str, list[np.ndarray]]]:
    """[(縣市, 鄉鎮, 環)]：內政部 368 個鄉鎮市區，縣市名統一成「台」。離本區主體太遠的島（FAR）不收，不然整張圖會被撐大。"""
    out = []
    for r, rings in shp.read(RAW / SOURCE, LAYER):
        big = max(rings, key=lambda x: abs(shp.area2(x)))
        mid = (big.min(0) + big.max(0)) / 2
        near = [x for x in rings if np.hypot(*((x.min(0) + x.max(0)) / 2 - mid)) <= FAR]
        out.append((r["COUNTYNAME"].replace("臺", "台"), r["TOWNNAME"].replace("臺", "台"), near))
    return out


def load_counties() -> dict[str, dict]:
    """縣市 → GeoJSON 幾何，由鄉鎮合併而成（跟鄉鎮圖同一份來源）。烏坵離金門約 130 公里，縣市圖不畫。"""
    by: dict[str, list] = {}
    for county, town, rings in features():
        if town != "烏坵鄉":
            by.setdefault(county, []).extend(rings)
    return {c: shp.geometry(shp.dissolve(rs)) for c, rs in by.items()}


def load_towns(tol: float = 0.0012, min_span: float = 0.004) -> dict[str, dict[str, dict]]:
    """縣市 → 鄉鎮名 → {rings, holes}。"""
    out: dict[str, dict[str, dict]] = {}
    for county, name, raw in features():
        if name in MOVE:
            lo = np.vstack(raw).min(0)
            raw = [r - lo + MOVE[name] for r in raw]
        g = shp.geometry(raw)
        rings = rings_of(g, tol, min_span)
        if rings:
            out.setdefault(county, {})[name] = {"rings": rings, "holes": hole_rings(g, tol, min_span)}
    return out


def base_name(name: str) -> str:
    """鄉鎮名去掉最後的「區鄉鎮市」，用來跨年代（鄉→鎮→區）配對。"""
    n = name.replace("臺", "台").replace("褔", "福")  # 2008-01-12 公投的原始檔把福興鄉打成「褔」興鄉
    return n[:-1] if n[-1] in "區鄉鎮市" else n
