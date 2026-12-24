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


def simplify(geoms: dict, tol: float, min_span: float) -> dict:
    """一起簡化相鄰的多邊形，共用的邊界簡化後仍然完全相同（各自簡化會出現裂縫與重疊）：{鍵: MultiPolygon} → {鍵: {rings, holes}}。

    先把每個環從交會點（接到三個以上不同頂點的地方）切成弧段，同一條弧段不論從哪一邊走都用同一個方向簡化一次，再接回去。
    太小的環（min_span，度）與簡化後不成面的環不要。holes＝中間挖掉的洞（例：新北市包著台北市、基隆市），
    不存的話，被選中疊到最上層的新北會把台北整個蓋住。前提是共用邊界的頂點完全相同。
    """
    near: dict[tuple, set] = {}
    rings = []
    for k, g in geoms.items():
        for poly in g["coordinates"]:
            for i, r in enumerate(poly):
                pts = [tuple(p) for p in np.asarray(r).tolist()]
                pts = [p for p, q in zip(pts, pts[1:]) if p != q]  # 去掉收尾的重複點與連續重複點
                for a, b in zip(pts, pts[1:] + pts[:1]):
                    near.setdefault(a, set()).add(b)
                    near.setdefault(b, set()).add(a)
                rings.append((k, "holes" if i else "rings", pts, max(np.ptp(r[:, 0]), np.ptp(r[:, 1]))))
    done: dict[tuple, list] = {}

    def arc(pts: list[tuple]) -> list[tuple]:
        flip = (pts[-1], pts[-2]) < (pts[0], pts[1])
        key = tuple(reversed(pts)) if flip else tuple(pts)
        if key not in done:
            done[key] = [tuple(p) for p in rdp(np.array(key), tol).tolist()]
        return done[key][::-1] if flip else done[key]

    out: dict = {k: {"rings": [], "holes": []} for k in geoms}
    for k, kind, pts, span in rings:
        if span < min_span:
            continue
        cut = [i for i, p in enumerate(pts) if len(near[p]) != 2]
        if not cut:  # 整圈都沒有交會點（離島、被一個縣市包住的縣市）：從最小的頂點與離它最遠的頂點切成兩段
            a = pts.index(min(pts))
            d = np.hypot(*(np.array(pts) - pts[a]).T)
            cut = sorted({a, pts.index(min(p for p, x in zip(pts, d) if x == d.max()))})
        ends = cut[1:] + [cut[0] + len(pts)]
        path = [p for i, j in zip(cut, ends) for p in arc([pts[n % len(pts)] for n in range(i, j + 1)])[:-1]]
        if len(path) >= 3:
            out[k][kind].append(np.array(path + path[:1]))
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
    geoms = {}
    for county, name, raw in features():
        if name in MOVE:
            lo = np.vstack(raw).min(0)
            raw = [r - lo + MOVE[name] for r in raw]
        geoms[county, name] = shp.geometry(raw)
    out: dict[str, dict[str, dict]] = {}
    for (county, name), v in simplify(geoms, tol, min_span).items():
        if v["rings"]:
            out.setdefault(county, {})[name] = v
    return out


def base_name(name: str) -> str:
    """鄉鎮名去掉最後的「區鄉鎮市」，用來跨年代（鄉→鎮→區）配對。"""
    n = name.replace("臺", "台").replace("褔", "福")  # 2008-01-12 公投的原始檔把福興鄉打成「褔」興鄉
    return n[:-1] if n[-1] in "區鄉鎮市" else n
