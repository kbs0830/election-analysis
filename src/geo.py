"""地圖幾何：簡化後的縣市界與鄉鎮界 → SVG path（等距投影，經度乘 cos24°）。

縣市界：g0v/twgeojson twCounty2010（22 縣市；金門、連江另放左側當小圖）
鄉鎮界：g0v/twgeojson twTown1982（2010 縣市合併後的邊界，377 塊，之後的行政區微調不一定反映）
"""
import json
import math

import numpy as np

from paths import RAW

COS = math.cos(math.radians(24))
GEO_RENAME = {"桃園縣": "桃園市"}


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
    big = max(rings, key=len)
    return [round(float(big[:, 0].mean() * COS), 3), round(float(-big[:, 1].mean()), 3)]


def load_towns(tol: float = 0.0012, min_span: float = 0.004) -> dict[str, dict[str, dict]]:
    """縣市 → 鄉鎮名 → {rings}。縣市名已統一成「台」、桃園縣→桃園市。"""
    geo = json.loads((RAW / "twTown1982.geo.json").read_text(encoding="utf-8"))
    out: dict[str, dict[str, dict]] = {}
    for f in geo["features"]:
        county = GEO_RENAME.get(f["properties"]["COUNTYNAME"], f["properties"]["COUNTYNAME"])
        name = f["properties"]["TOWNNAME"]
        if "(" in name:  # 「…區(海)」是海域範圍，不畫
            continue
        rings = rings_of(f["geometry"], tol, min_span)
        holes = hole_rings(f["geometry"], tol, min_span)
        if county == "高雄市" and name == "三民區":  # 原始檔把 三民鄉（現那瑪夏區）併進三民區，依位置拆開
            far = [r for r in rings if r[:, 0].mean() > 120.5]
            rings = [r for r in rings if r[:, 0].mean() <= 120.5]
            if far:
                out.setdefault(county, {})["那瑪夏區"] = {"rings": far}
        if rings:
            out.setdefault(county, {})[name] = {"rings": rings, "holes": holes}
    return out


def base_name(name: str) -> str:
    """鄉鎮名去掉最後的「區鄉鎮市」，用來跨年代（鄉→鎮→區）配對。"""
    n = name.replace("臺", "台").replace("褔", "福")  # 2008-01-12 公投的原始檔把福興鄉打成「褔」興鄉
    return n[:-1] if n[-1] in "區鄉鎮市" else n
