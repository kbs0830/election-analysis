"""產生 site/index.html：單檔、無外部相依的互動地圖（資料與簡化後的地圖都內嵌）。

用法：python src/build_site.py
"""
import json
import math

import numpy as np
import pandas as pd

from analysis import EXTRA
from map_mayor import GEO_RENAME, MANUAL_CENTER, PARTY_COLOR, PARTY_SHORT
from paths import PROCESSED, RAW, ROOT

COS = math.cos(math.radians(24))
TOL = 0.004  # 簡化容差（度），約 400 公尺
MIN_SPAN = 0.012  # 小於這個大小的小島不畫（度）
# 離島搬到左側空白海面：名稱 → (目標左上角經度, 目標左上角緯度, 放大倍率)
INSETS = {"連江縣": (119.22, 25.45, 1.5), "金門縣": (119.22, 22.75, 2.2)}


def rdp(pts: np.ndarray, eps: float) -> np.ndarray:
    """Douglas-Peucker 簡化（迭代版，避免遞迴過深）。"""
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


def feature_rings(f: dict) -> list[np.ndarray]:
    g = f["geometry"]
    parts = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    rings = []
    for poly in parts:
        r = np.array(poly[0])
        if max(np.ptp(r[:, 0]), np.ptp(r[:, 1])) < MIN_SPAN:
            continue
        r = rdp(r, TOL)
        if len(r) >= 4:
            rings.append(r)
    return rings


def build_paths() -> dict[str, dict]:
    geo = json.loads((RAW / "twCounty2010.geo.json").read_text(encoding="utf-8"))
    out = {}
    for f in geo["features"]:
        raw_name = f["properties"]["name"]
        name = GEO_RENAME.get(raw_name, raw_name)
        rings = feature_rings(f)
        if name in INSETS:
            lon0, lat0, k = INSETS[name]
            allp = np.vstack(rings)
            mx, my = allp[:, 0].min(), allp[:, 1].max()
            rings = [np.column_stack([lon0 + (r[:, 0] - mx) * k, lat0 + (r[:, 1] - my) * k]) for r in rings]
        big = max(rings, key=len)
        ax, ay = MANUAL_CENTER.get(name, (big[:, 0].mean(), big[:, 1].mean()))
        if name in INSETS:
            ax, ay = np.vstack(rings)[:, 0].mean(), np.vstack(rings)[:, 1].mean()
        d = ""
        for r in rings:
            xy = np.column_stack([r[:, 0] * COS, -r[:, 1]])
            d += "M" + "L".join(f"{x:.3f} {y:.3f}" for x, y in xy) + "Z"
        out[name] = {"d": d, "a": [round(ax * COS, 3), round(-ay, 3)]}
    return out


def build_data() -> dict:
    df = pd.read_csv(PROCESSED / "mayor_all.csv")
    data = {}
    for (year, area), g in df.groupby(["year", "area"]):
        g = g.sort_values("votes", ascending=False)
        cands = [{"name": r.cand_name, "party": r.party_name, "votes": int(r.votes), "pct": float(r.pct)} for r in g.head(3).itertuples()]
        data.setdefault(area, {})[str(year)] = {
            "cands": cands, "margin": round(cands[0]["pct"] - cands[1]["pct"], 2), "total": int(g.votes.sum()),
        }
    return data


def build_history() -> tuple[dict, dict]:
    """歷屆時間軸（results.csv）與連續執政摘要（tenure.csv），由 analysis.py 產生。"""
    res = pd.read_csv(PROCESSED / "results.csv")
    ten = pd.read_csv(PROCESSED / "tenure.csv").set_index("area")
    hist = {a: [{"d": r.date[:10], "w": r.winner, "p": r.party, "pct": r.pct, "m": r.margin_pct, "mv": int(r.margin_votes)} for r in g.itertuples()]
            for a, g in res.groupby("area")}
    summ = {a: {"terms": int(r.streak_terms), "years": r.streak_years, "since": r.streak_since, "flips": int(r.flips), "elections": int(r.elections),
                "avg": r.avg_terms_per_party_run, "prev": r.prev_party if isinstance(r.prev_party, str) else "", "prevTerms": int(r.prev_run_terms),
                "prevYears": r.prev_run_years, "first": str(r.first_election)}
            for a, r in ten.iterrows()}
    return hist, summ


def main() -> None:
    paths, data = build_paths(), build_data()
    hist, summ = build_history()
    assert set(paths) == set(data), set(paths) ^ set(data)
    x0, x1 = 119.1 * COS, 122.2 * COS
    view = f"{x0:.3f} {-25.6:.3f} {x1 - x0:.3f} {25.6 - 21.7:.3f}"
    svg = "".join(f'<path data-area="{a}" d="{p["d"]}"/>' for a, p in paths.items())
    html = (ROOT / "site" / "template.html").read_text(encoding="utf-8")
    html = (html.replace("__VIEWBOX__", view).replace("__PATHS__", svg)
            .replace("__ANCHORS__", json.dumps({a: p["a"] for a, p in paths.items()}, ensure_ascii=False, separators=(",", ":")))
            .replace("__HIST__", json.dumps(hist, ensure_ascii=False, separators=(",", ":")))
            .replace("__SUMM__", json.dumps(summ, ensure_ascii=False, separators=(",", ":")))
            .replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
            .replace("__COLORS__", json.dumps({**EXTRA, **PARTY_COLOR}, ensure_ascii=False))
            .replace("__SHORT__", json.dumps(PARTY_SHORT, ensure_ascii=False)))
    out = ROOT / "site" / "index.html"
    out.write_text(html, encoding="utf-8")
    print(f"saved {out} ({out.stat().st_size/1024:.0f} KB)")


if __name__ == "__main__":
    main()
