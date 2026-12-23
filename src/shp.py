"""讀 Shapefile 的多邊形圖層（只用標準函式庫與 numpy），以及把相鄰多邊形合併成外框。

只支援這裡用得到的部分：Polygon（類型 5／15）、UTF-8 的 dbf。外環順時針、洞逆時針是 Shapefile 的規定。
"""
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


def geometry(rings: list[np.ndarray]) -> dict:
    """外環與洞 → GeoJSON 的 MultiPolygon（洞歸給外框包得住它的最小外環）。"""
    outer = [r for r in rings if area2(r) < 0]
    polys = [[r] for r in outer]
    for h in (r for r in rings if area2(r) > 0):
        fit = [i for i, r in enumerate(outer) if (r.min(0) <= h.min(0)).all() and (r.max(0) >= h.max(0)).all()]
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
    out = []
    while nxt:
        start = next(iter(nxt))
        path, seen = [start], {start: 0}
        while True:
            a = path[-1]
            b = nxt[a].pop()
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
