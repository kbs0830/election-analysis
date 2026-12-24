"""讀 Shapefile 的多邊形圖層（只用標準函式庫與 numpy），以及把相鄰多邊形合併成外框。

只支援這裡用得到的部分：Polygon（類型 5／15）、UTF-8 的 dbf。外環順時針、洞逆時針是 Shapefile 的規定。
"""
import math
import struct
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np


def area2(r: np.ndarray) -> float:
    """有向面積的兩倍（逆時針為正）。"""
    x, y = (r - r[0]).T
    return float(np.sum(x[:-1] * y[1:] - x[1:] * y[:-1]))


def centroid(rings: list[np.ndarray]) -> tuple[float, float]:
    """最大一塊的面積重心（標籤位置）。不用頂點平均：頂點疏密不均會偏向海岸線。"""
    r = max(rings, key=lambda x: abs(area2(x)))
    x, y = (r - r[0]).T
    c = x[:-1] * y[1:] - x[1:] * y[:-1]
    if c.sum() == 0:  # 面積 0（退化成一條線）：沒有面積重心，用頂點平均
        return tuple(map(float, r[:-1].mean(0)))
    return float(((x[:-1] + x[1:]) * c).sum() / (3 * c.sum()) + r[0, 0]), float(((y[:-1] + y[1:]) * c).sum() / (3 * c.sum()) + r[0, 1])


def _records(dbf: bytes) -> list[dict[str, str]]:
    n, head, size = struct.unpack("<IHH", dbf[4:12])
    fields, o = [], 32
    while dbf[o] != 0x0D:
        fields.append((dbf[o : o + 11].split(b"\0")[0].decode("ascii"), dbf[o + 16]))
        o += 32
    out = []
    for i in range(n):
        p, row = head + i * size + 1, {}
        for name, w in fields:
            row[name] = dbf[p : p + w].decode("utf-8").strip()
            p += w
        out.append(row)
    return out


def _shapes(shp: bytes) -> list[list[np.ndarray]]:
    out, o = [], 100
    while o < len(shp):
        size = struct.unpack(">i", shp[o + 4 : o + 8])[0] * 2
        rec = shp[o + 8 : o + 8 + size]
        o += 8 + size
        kind = struct.unpack("<i", rec[:4])[0]
        if kind not in (5, 15):
            raise ValueError(f"不支援的圖形類型 {kind}")
        n_part, n_pt = struct.unpack("<ii", rec[36:44])
        starts = [*struct.unpack(f"<{n_part}i", rec[44 : 44 + 4 * n_part]), n_pt]
        pts = np.frombuffer(rec, "<f8", 2 * n_pt, 44 + 4 * n_part).reshape(-1, 2)
        out.append([pts[a:b] for a, b in zip(starts, starts[1:])])
    return out


def inside(p: np.ndarray, ring: np.ndarray) -> bool:
    """點在不在環裡（射線法）。"""
    (x1, y1), (x2, y2) = ring[:-1].T, ring[1:].T
    cross = (y1 > p[1]) != (y2 > p[1])
    return bool(np.sum(p[0] < (x2 - x1)[cross] * (p[1] - y1[cross]) / (y2 - y1)[cross] + x1[cross]) % 2)


def encloses(outer: np.ndarray, h: np.ndarray) -> bool:
    """外環包不包得住這個洞。先比外框，再看洞的邊中點是不是多半在外環裡（洞可能有頂點剛好碰到外環，所以不用頂點）。"""
    if (outer.min(0) > h.min(0)).any() or (outer.max(0) < h.max(0)).any():
        return False
    mid = (h[:-1] + h[1:]) / 2
    return sum(inside(p, outer) for p in mid) * 2 > len(mid)


def geometry(rings: list[np.ndarray]) -> dict:
    """外環與洞 → GeoJSON 的 MultiPolygon（洞歸給包得住它的最小外環）。"""
    outer = [r for r in rings if area2(r) < 0]
    polys = [[r] for r in outer]
    for h in (r for r in rings if area2(r) > 0):
        fit = [i for i, r in enumerate(outer) if encloses(r, h)]
        if fit:
            polys[min(fit, key=lambda i: abs(area2(outer[i])))].append(h)
    return {"type": "MultiPolygon", "coordinates": polys}


def read(path: Path, layer: str) -> list[tuple[dict[str, str], list[np.ndarray]]]:
    """zip 裡的一個圖層 → [(屬性, 環)]。"""
    with zipfile.ZipFile(path) as z:
        rows, shapes = _records(z.read(f"{layer}.dbf")), _shapes(z.read(f"{layer}.shp"))
    if len(rows) != len(shapes):
        raise ValueError(f"{layer}：屬性 {len(rows)} 筆、圖形 {len(shapes)} 筆")
    return list(zip(rows, shapes))


def dissolve(rings: list[np.ndarray]) -> list[np.ndarray]:
    """相鄰多邊形合併：兩邊共用的線段方向相反，互相抵銷，剩下的接成環。前提是共用邊界的頂點完全相同。"""
    edges: set[tuple] = set()
    for r in rings:
        pts = [tuple(p) for p in r.tolist()]
        for a, b in zip(pts, pts[1:]):
            if a == b:
                continue
            if (b, a) in edges:
                edges.remove((b, a))
            else:
                edges.add((a, b))
    nxt = defaultdict(list)
    for a, b in edges:
        nxt[a].append(b)

    def turn(u: tuple, a: tuple, b: tuple) -> float:
        """從 u 走到 a 再走到 b 的轉角（左轉為正）。"""
        (x1, y1), (x2, y2) = (a[0] - u[0], a[1] - u[1]), (b[0] - a[0], b[1] - a[1])
        return math.atan2(x1 * y2 - y1 * x2, x1 * x2 + y1 * y2)

    out = []
    while nxt:
        start = next((a for a, b in nxt.items() if len(b) == 1), next(iter(nxt)))  # 盡量不從接觸點出發，才知道是從哪裡走進去的
        path, seen = [start], {start: 0}
        while True:
            a = path[-1]
            b = min(nxt[a], key=lambda q: turn(path[-2], a, q)) if len(path) > 1 else nxt[a][0]  # 只在一點相碰的地方走最右邊（內部在右側），才不會接成交叉的環
            nxt[a].remove(b)
            if not nxt[a]:
                del nxt[a]
            if b in seen:  # 走回經過的點：切出一個環，其餘繼續走
                i = seen[b]
                out.append(np.array(path[i:] + [b]))
                for p in path[i + 1 :]:
                    del seen[p]
                path = path[: i + 1]
                if len(path) == 1:
                    break
            else:
                seen[b] = len(path)
                path.append(b)
    return out
