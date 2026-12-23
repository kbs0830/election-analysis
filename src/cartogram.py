"""不看土地大小的地圖 → dist/election/geo-cartogram.json

  vb      跟 geo-county.json 同一個畫框
  hex     22 縣市等大六角格：{縣市: [x, y]}，hexR＝外接圓半徑、hexVb＝六角格自己的畫框
  circle  面積跟選舉人數成正比的圓：""＝縣市、"*"＝全台鄉鎮（鍵 縣市/鄉鎮）、縣市名＝該縣市的鄉鎮（另有 vb）；每個圓 [x, y, r]
  nation  全台鄉鎮的地理底圖（簡化過）：{縣市/鄉鎮: {n, d, a}}

用法：python src/cartogram.py   （先跑 build_site.py）
"""
import json

import numpy as np
import pandas as pd

import geo
from build_site import INSETS
from datasets import DIST
from paths import PROCESSED
from publish import publish
from prepare_town import town_key

# 列、欄（奇數列往右半格）：手排，盡量保留相鄰關係
HEX = {
    "連江縣": (0, 0), "台北市": (0, 5), "基隆市": (0, 6), "桃園市": (1, 4), "新北市": (1, 5), "新竹市": (2, 3), "新竹縣": (2, 4), "苗栗縣": (3, 2),
    "台中市": (3, 3), "宜蘭縣": (3, 4), "金門縣": (4, 0), "彰化縣": (4, 3), "南投縣": (4, 4), "花蓮縣": (4, 5), "澎湖縣": (5, 0), "雲林縣": (5, 2),
    "嘉義市": (5, 3), "台東縣": (5, 4), "台南市": (6, 2), "嘉義縣": (6, 3), "高雄市": (7, 2), "屏東縣": (7, 3),
}


def spread(xy: np.ndarray, r: np.ndarray, gap: float, steps: int = 500) -> np.ndarray:
    """把重疊的圓推開，同時拉住原位（Dorling）。"""
    pos = xy.copy()
    for i in range(steps):
        d = pos[:, None] - pos[None]
        dist = np.hypot(d[..., 0], d[..., 1])
        np.fill_diagonal(dist, 1)
        over = np.clip(r[:, None] + r[None] + gap - dist, 0, None)
        np.fill_diagonal(over, 0)
        pull = max(0.0, 1 - i / (steps * 0.8))  # 最後兩成步數只推開，不拉回
        pos += (d / np.maximum(dist, 1e-9)[..., None] * over[..., None]).sum(1) * 0.35 + (xy - pos) * 0.012 * pull
    return pos


def circles(anchor: dict[str, list[float]], electors: dict[str, int], area: float, gap: float) -> dict[str, list[float]]:
    """area＝所有圓的面積總和（地圖座標）。"""
    keys = [k for k in anchor if electors.get(k)]
    e = np.array([electors[k] for k in keys], float)
    r = np.sqrt(e / e.sum() * area / np.pi)
    pos = spread(np.array([anchor[k] for k in keys], float), r, gap)
    return {k: [round(float(x), 4), round(float(y), 4), round(float(q), 4)] for k, (x, y), q in zip(keys, pos, r)}


def bounds(q: np.ndarray) -> list[float]:
    """剛好包住所有圓的 viewBox（每列 [x, y, r]），四周留 3%。"""
    lo, hi = (q[:, :2] - q[:, 2:]).min(0), (q[:, :2] + q[:, 2:]).max(0)
    pad = float((hi - lo).max()) * 0.03
    return [round(float(v), 3) for v in (lo[0] - pad, lo[1] - pad, hi[0] - lo[0] + 2 * pad, hi[1] - lo[1] + 2 * pad)]


def nation() -> dict[str, dict]:
    full, low = geo.load_towns(0.001), geo.load_towns(0.003, 0.012)
    out = {}
    for county, towns in full.items():
        box = np.vstack([r for t in towns.values() for r in t["rings"]])
        for name, t in towns.items():
            part = low.get(county, {}).get(name, t)
            rings, holes = part["rings"], part["holes"]
            if county in INSETS:
                lon, lat, k = INSETS[county]
                rings, holes = ([np.column_stack([lon + (r[:, 0] - box[:, 0].min()) * k, lat + (r[:, 1] - box[:, 1].max()) * k]) for r in rs] for rs in (rings, holes))
            out[f"{county}/{town_key(county, name)}"] = {"n": name, "d": geo.to_path(rings + holes), "a": geo.anchor(rings)}
    return out


def main() -> None:
    county = json.loads((DIST / "geo-county.json").read_text(encoding="utf-8"))
    town = json.loads((DIST / "geo-town.json").read_text(encoding="utf-8"))["town"]
    t = pd.read_csv(PROCESSED / "town_turnout.csv")
    t = t[t.dataset == "P"]
    last = t.date.max()  # 最近一次總統選舉的選舉人數
    t = t[t.date == last]
    by_town = {f"{r.county}/{r.tkey}": int(r.electors) for r in t.itertuples()}
    by_county = {k: int(v) for k, v in t.groupby("county").electors.sum().items()}
    nat = nation()
    vb = county["vb"]
    circle = {"": circles({k: v["a"] for k, v in county["county"].items()}, by_county, 1.5, 0.01),
              "*": circles({k: v["a"] for k, v in nat.items()}, by_town, 1.35, 0.002)}
    boxes = {"": bounds(np.array(list(circle[""].values()))), "*": bounds(np.array(list(circle["*"].values())))}
    for c, g in town.items():
        x, y, w, h = g["vb"]
        cs = circles({k: v["a"] for k, v in g["t"].items()}, {k: by_town[f"{c}/{k}"] for k in g["t"]}, w * h * 0.35, min(w, h) * 0.005)
        circle[c] = cs
        boxes[c] = bounds(np.array(list(cs.values())))
    dy = vb[3] / 8.6
    dx = dy / 1.5 * 3**0.5
    hexes = {c: [round((q + (0.5 if r % 2 else 0)) * dx, 4), round(dy * r, 4)] for c, (r, q) in HEX.items()}
    box = bounds(np.array([[*p, dy / 1.5] for p in hexes.values()]))
    publish("geo-cartogram", "CARTO", {"vb": vb, "electors": last, "hexR": round(dy / 1.5, 4), "hexVb": box, "hex": hexes, "circle": circle, "circleVb": boxes, "nation": nat})
    print("選舉人數", last)


if __name__ == "__main__":
    main()
