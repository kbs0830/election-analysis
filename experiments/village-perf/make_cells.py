"""模擬村里：把真實的鄉鎮界依 2026 年的實際村里數切開（一直從中間切最大的那塊），切出來的邊加上小彎折。**不是真的村里界**，只用來量速度。
用法：python experiments/village-perf/make_cells.py <每個村里平均幾個點> <輸出.json>
輸出：{"vb": [x, y, w, h], "t": [[縣市, 鄉鎮, [[x0, y0, dx, dy, …]（整數，1/10000 度）…]] …]}，相鄰兩塊共用同一條彎折的邊。
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import geo  # noqa: E402
import shp  # noqa: E402


def split(p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """沿著長的方向從中間切成兩塊（凹多邊形可能多出貼著切線的邊，量速度沒有影響）。"""
    ax = int(np.ptp(p[:, 1]) > np.ptp(p[:, 0]))
    m = np.median(p[:, ax]) if len(p) > 8 else (p[:, ax].min() + p[:, ax].max()) / 2
    if not p[:, ax].min() < m < p[:, ax].max():
        m = (p[:, ax].min() + p[:, ax].max()) / 2
    out = []
    for s in (1, -1):
        r = []
        for a, b in zip(p, np.roll(p, -1, 0)):
            da, db = s * (a[ax] - m), s * (b[ax] - m)
            if da >= 0:
                r.append(a)
            if da * db < 0:
                r.append(a + (b - a) * da / (da - db))
        out.append(np.array(r))
    return out[0], out[1]


def bend(a: tuple, b: tuple, n: int) -> list[tuple]:
    """a→b 中間插 n 個點；兩個方向結果相同，所以相鄰的村里不會有縫。"""
    if n < 1:
        return [a]
    lo, hi = min(a, b), max(a, b)
    rng = np.random.default_rng(abs(hash((lo, hi))) % 2**32)
    lo_, hi_ = np.array(lo), np.array(hi)
    d = hi_ - lo_
    t = np.arange(1, n + 1) / (n + 1)
    mid = lo_ + d * t[:, None] + np.array([-d[1], d[0]]) * (rng.uniform(-0.12, 0.12, n) * np.sin(np.pi * t))[:, None]
    mid = [tuple(x) for x in mid]
    return [a, *(mid if a == lo else mid[::-1])]


def main() -> None:
    want, out = int(sys.argv[1]), Path(sys.argv[2])
    n = pd.read_csv(ROOT / "data/processed/village_detail.csv")
    n = n[n.cyc == "2026"].groupby(["county", "tkey"]).size().to_dict()
    towns, pts = [], 0
    from prepare_town import town_key
    for county, ts in geo.load_towns().items():
        for name, v in ts.items():
            k = n.get((county, town_key(county, name)), 0)
            cells = [r[:-1] for r in v["rings"]]
            while len(cells) < k:
                i = max(range(len(cells)), key=lambda j: abs(shp.area2(np.vstack([cells[j], cells[j][:1]]))))
                cells += [c for c in split(cells.pop(i)) if len(c) >= 3]
            done = []
            for c in cells:
                ring = [tuple(x) for x in np.round(c, 7)]
                extra = max(0, round((want - len(ring)) / len(ring)))
                q = np.array([p for a, b in zip(ring, ring[1:] + ring[:1]) for p in bend(a, b, extra)])
                xy = np.round(np.column_stack([q[:, 0] * geo.COS, -q[:, 1]]) * 10000).astype(int)
                pts += len(xy)
                done.append(np.vstack([xy[:1], np.diff(xy, axis=0)]).ravel().tolist())
            towns.append([county, name, done])
    cells = sum(len(t[2]) for t in towns)
    out.write_text(json.dumps({"vb": [], "t": towns}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(out.name, "村里", cells, "點", pts, "平均", round(pts / cells, 1))


if __name__ == "__main__":
    main()
