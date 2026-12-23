"""畫縣市長選舉台灣政治版圖。

用法：
    python src/map_mayor.py 2022      # 單一年度版圖
    python src/map_mayor.py 2026
    python src/map_mayor.py diff      # 2022 → 2026 換黨的縣市
顏色＝當選人所屬政黨，越深＝領先第二名越多。
"""
import json
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import to_rgb
from matplotlib.patches import Patch, PathPatch
from matplotlib.path import Path as MplPath

import charts
from datasets import PARTY_COLOR, PARTY_SHORT  # 政黨色與簡稱在 config/datasets.json（網站讀同一份）
from paths import FIGURES, PROCESSED, RAW
from registry import M_KEYS

charts.setup()

MANUAL_CENTER = {"新北市": (121.53, 24.84), "屏東縣": (120.62, 22.6), "台中市": (120.78, 24.25), "嘉義縣": (120.62, 23.43), "宜蘭縣": (121.62, 24.55), "雲林縣": (120.38, 23.74)}  # 自動算的中心壓到邊界線時手動挪
GEO_RENAME = {"桃園縣": "桃園市"}  # 地圖資料是 2010 年版，桃園 2014 年才改制
OUTSIDE = {  # 太小的縣市，標籤放海上用引線連回去
    "台北市": (122.05, 24.85), "基隆市": (122.05, 25.2), "新竹市": (119.95, 24.95), "嘉義市": (119.3, 23.98), "澎湖縣": (119.2, 22.95),
}
FULL_NAME = ("新竹縣", "新竹市", "嘉義縣", "嘉義市")  # 縣市同名，標籤要寫全名


def shade(color: str, margin: float) -> tuple:
    """領先越多顏色越深：把顏色和白色混合，margin 0 → 55% 淡，≥25 個百分點 → 原色。"""
    strength = 0.45 + 0.55 * min(margin / 25, 1)
    return tuple(1 - strength * (1 - c) for c in to_rgb(color))


def winners(year: int) -> pd.DataFrame:
    df = pd.read_csv(PROCESSED / "mayor_all.csv")
    df = df[df.year == year]
    rows = []
    for area, g in df.groupby("area"):
        g = g.sort_values("pct", ascending=False)
        top = g.iloc[0]
        rows.append({"area": area, "cand": top.cand_name, "party": top.party_name, "pct": top.pct, "margin": top.pct - g.iloc[1].pct})
    return pd.DataFrame(rows).set_index("area")


def polygons(geom: dict):
    """每塊多邊形的所有環：第一個是外環，其餘是洞（新北市包著台北市、嘉義縣包著嘉義市）。"""
    for poly in [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]:
        yield [np.array(ring) for ring in poly]


def area_path(rings: list[np.ndarray]) -> MplPath:
    """外環逆時針、洞順時針，填色時洞才會真的挖空。"""
    def turn(r, ccw):
        x, y = r[:, 0], r[:, 1]
        return r if (np.dot(x[:-1], y[1:]) - np.dot(x[1:], y[:-1]) > 0) == ccw else r[::-1]

    return MplPath.make_compound_path(*(MplPath(turn(r[:, :2], i == 0), closed=True) for i, r in enumerate(rings)))


def geo_name(f: dict) -> str:
    return GEO_RENAME.get(f["properties"]["name"], f["properties"]["name"])


def draw(ax, feats, win, xlim, ylim, edge=0.6, flipped=()):
    for f in feats:
        name = geo_name(f)
        w = win.loc[name]
        color = shade(PARTY_COLOR[w.party], w.margin)
        flip = name in flipped
        for rings in polygons(f["geometry"]):
            ax.add_patch(PathPatch(area_path(rings), facecolor=color, edgecolor="#d4a017" if flip else "white", linewidth=(2.2 if len(rings[0]) > 200 else 0.8) if flip else edge, zorder=3 if flip else 1))
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_aspect(1 / np.cos(np.radians(24)))  # 緯度 24° 的比例修正
    ax.axis("off")


def render(win: pd.DataFrame, title: str, footnote: str, out_name: str, flipped=(), labels=None) -> None:
    """labels：縣市 → 標籤文字（預設「縣名＋得票率」）。"""
    FIGURES.mkdir(exist_ok=True)
    feats = json.loads((RAW / "twCounty2010.geo.json").read_text(encoding="utf-8"))["features"]

    fig, ax = plt.subplots(figsize=(8, 10), dpi=200)
    fig.patch.set_facecolor("#fafaf8")
    draw(ax, feats, win, (119.2, 122.6), (21.8, 25.5), flipped=flipped)

    # 金門、連江離本島很遠，放在左側空白的海面當小圖
    for name_box, xlim, ylim, pos in [
        ("金門縣", (118.1, 118.55), (24.3, 24.6), [0.02, 0.12, 0.20, 0.12]),
        ("連江縣", (119.85, 120.6), (25.9, 26.45), [0.02, 0.60, 0.26, 0.15]),
    ]:
        sub = fig.add_axes(pos)
        draw(sub, [f for f in feats if f["properties"]["name"] == name_box], win, xlim, ylim, edge=0.1, flipped=flipped)
        note = "".join(labels[name_box].split("\n")[1:]) if labels and name_box in labels else f"{win.loc[name_box].pct:.0f}%"
        sub.set_title(f"{name_box} {note}", fontsize=8, color="#6b6b6b", pad=2)

    # 標籤放在最大一塊陸地的中心（避免離島把位置拉歪）；太小的縣市用引線標在海上
    for f in feats:
        name = geo_name(f)
        if name in ("金門縣", "連江縣"):
            continue
        ring = max((rings[0] for rings in polygons(f["geometry"])), key=len)
        cx, cy = MANUAL_CENTER.get(name, (ring[:, 0].mean(), ring[:, 1].mean()))
        w = win.loc[name]
        short = name if name in FULL_NAME else name[:-1]
        text = labels[name] if labels and name in labels else f"{short}\n{w.pct:.0f}%"
        if name in OUTSIDE:
            ax.annotate(text.replace("\n→", "→").replace("\n", " "), xy=(cx, cy), xytext=OUTSIDE[name], fontsize=6.5, color="#222222", va="center",
                        arrowprops=dict(arrowstyle="-", color="#999999", lw=0.5))
        else:
            ax.text(cx, cy, text, ha="center", va="center", fontsize=6.5, color=charts.text_on(shade(PARTY_COLOR[w.party], w.margin)), linespacing=1.1, zorder=5)

    ax.set_title(title, fontsize=16, pad=14, color="#1a1a1a")
    counts = win.party.value_counts()
    handles = [Patch(color=PARTY_COLOR[p], label=f"{PARTY_SHORT[p]} {n} 席") for p, n in counts.items()]
    if flipped:
        handles.append(Patch(facecolor="white", edgecolor="#d4a017", linewidth=2, label="金框＝換黨"))
    ax.legend(handles=handles, loc="lower right", bbox_to_anchor=(1.0, 0.0), frameon=False, fontsize=10)
    fig.text(0.5, 0.0, footnote, ha="center", fontsize=8, color="#6b6b6b")

    out = FIGURES / out_name
    fig.savefig(out, facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close(fig)
    print("saved", out)


NOTE = "顏色＝當選人所屬政黨，越深＝領先第二名越多"
SRC = "金門、連江為示意位置，與本島比例不同。縣市界：g0v/twgeojson（CC0）\n" + charts.SOURCE


def year_map(year: int) -> None:
    render(winners(year), f"{year} 縣市長選舉 · 台灣政治版圖", f"{NOTE}；數字＝當選人得票率\n{SRC}", f"map_{year}_mayor.png")


def diff_map() -> None:
    y0, y1 = (int(k[:4]) for k in M_KEYS[-2:])
    old, new = winners(y0), winners(y1)
    changed = [a for a in new.index if new.party[a] != old.party[a]]
    labels = {a: f"{(a if a in FULL_NAME else a[:-1])}\n{PARTY_SHORT[old.party[a]]}\n→{PARTY_SHORT[new.party[a]]}" for a in changed}
    print("換黨：", {a: f"{PARTY_SHORT[old.party[a]]}→{PARTY_SHORT[new.party[a]]}" for a in changed})
    render(new, f"{y1} 縣市長選舉 · 哪些縣市換了黨", f"{NOTE}（{y1} 結果）；金框＝與 {y0} 當選人所屬政黨不同，標籤為 {y0}→{y1}\n{SRC}",
           f"map_{y1}_vs_{y0}_flips.png", flipped=changed, labels=labels)


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else M_KEYS[-1]
    diff_map() if arg == "diff" else year_map(int(arg))
