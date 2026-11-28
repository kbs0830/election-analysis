"""畫 2022 縣市長選舉台灣政治版圖：顏色＝當選人所屬政黨，越深＝領先對手越多。"""
import json

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import to_rgb
from matplotlib.patches import Patch, Polygon

from paths import FIGURES, PROCESSED, RAW

plt.rcParams["font.sans-serif"] = ["Microsoft JhengHei", "Noto Sans CJK TC", "sans-serif"]
plt.rcParams["axes.unicode_minus"] = False

PARTY_COLOR = {
    "中國國民黨": "#1d4e9e",
    "民主進步黨": "#1b8a3c",
    "台灣民眾黨": "#12a5a5",
    "無黨籍及未經政黨推薦": "#8a8a8a",
}
PARTY_SHORT = {"中國國民黨": "國民黨", "民主進步黨": "民進黨", "台灣民眾黨": "民眾黨", "無黨籍及未經政黨推薦": "無黨籍"}
MANUAL_CENTER = {"新北市": (121.72, 24.88), "屏東縣": (120.62, 22.6), "台中市": (120.78, 24.25)}  # 自動算的中心壓到邊界線時手動挪
GEO_RENAME = {"桃園縣": "桃園市"}  # 地圖資料是 2010 年版，桃園 2014 年才改制


def shade(color: str, margin: float) -> tuple:
    """領先越多顏色越深：把顏色和白色混合，margin 0 → 55% 淡，≥25 個百分點 → 原色。"""
    strength = 0.45 + 0.55 * min(margin / 25, 1)
    return tuple(1 - strength * (1 - c) for c in to_rgb(color))


def winners() -> pd.DataFrame:
    df = pd.read_csv(PROCESSED / "mayor_2022.csv")
    rows = []
    for area, g in df.groupby("area"):
        g = g.sort_values("pct", ascending=False)
        top = g.iloc[0]
        rows.append({"area": area, "cand": top.cand_name, "party": top.party_name, "pct": top.pct, "margin": top.pct - g.iloc[1].pct})
    return pd.DataFrame(rows).set_index("area")


def polygons(geom: dict):
    parts = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    for poly in parts:
        yield np.array(poly[0])  # 只畫外環，不畫洞


def draw(ax, feats, win, xlim, ylim, edge=0.6):
    for f in feats:
        name = GEO_RENAME.get(f["properties"]["name"], f["properties"]["name"])
        w = win.loc[name]
        color = shade(PARTY_COLOR[w.party], w.margin)
        for ring in polygons(f["geometry"]):
            ax.add_patch(Polygon(ring, closed=True, facecolor=color, edgecolor="white", linewidth=edge))
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_aspect(1 / np.cos(np.radians(24)))  # 緯度 24° 的比例修正
    ax.axis("off")


def main() -> None:
    FIGURES.mkdir(exist_ok=True)
    win = winners()
    geo = json.loads((RAW / "twCounty2010.geo.json").read_text(encoding="utf-8"))
    feats = geo["features"]

    fig, ax = plt.subplots(figsize=(8, 10), dpi=200)
    fig.patch.set_facecolor("#fafaf8")
    draw(ax, feats, win, (119.2, 122.6), (21.8, 25.5))

    # 金門、連江離本島很遠，放在左側空白的海面當小圖
    for (name_box, xlim, ylim, pos) in [
        ("金門縣", (118.1, 118.55), (24.3, 24.6), [0.02, 0.12, 0.20, 0.12]),
        ("連江縣", (119.85, 120.6), (25.9, 26.45), [0.02, 0.60, 0.26, 0.15]),
    ]:
        sub = fig.add_axes(pos)
        draw(sub, [f for f in feats if f["properties"]["name"] == name_box], win, xlim, ylim, edge=0.1)
        sub.set_title(name_box, fontsize=8, color="#6b6b6b", pad=2)

    # 結果標籤：放在最大一塊陸地的中心（避免離島把位置拉歪）；太小的縣市用引線標在海上
    outside = {  # 縣市: (文字位置)
        "台北市": (122.05, 24.85), "基隆市": (122.05, 25.2),
        "新竹市": (119.95, 24.95), "嘉義市": (119.85, 23.6),
    }
    for f in feats:
        name = GEO_RENAME.get(f["properties"]["name"], f["properties"]["name"])
        if name in ("金門縣", "連江縣"):
            continue
        ring = max(polygons(f["geometry"]), key=lambda r: len(r))
        cx, cy = MANUAL_CENTER.get(name, (ring[:, 0].mean(), ring[:, 1].mean()))
        w = win.loc[name]
        short = name if name in ("新竹縣", "新竹市", "嘉義縣", "嘉義市") else name[:-1]  # 縣市同名要寫全名
        text = f"{short}\n{w.pct:.0f}%"
        if name in outside:
            ax.annotate(text.replace("\n", " "), xy=(cx, cy), xytext=outside[name], fontsize=6.5, color="#222222", va="center",
                        arrowprops=dict(arrowstyle="-", color="#999999", lw=0.5))
        else:
            ax.text(cx, cy, text, ha="center", va="center", fontsize=6.5, color="white" if w.margin > 10 else "#222222", linespacing=1.1)

    ax.set_title("2022 縣市長選舉 · 台灣政治版圖", fontsize=16, pad=14, color="#1a1a1a")
    counts = win.party.value_counts()
    handles = [Patch(color=PARTY_COLOR[p], label=f"{PARTY_SHORT[p]} {n} 席") for p, n in counts.items()]
    ax.legend(handles=handles, loc="lower right", bbox_to_anchor=(1.0, 0.0), frameon=False, fontsize=10)
    fig.text(0.5, 0.025, "顏色＝當選人所屬政黨，越深＝領先第二名越多；數字＝當選人得票率\n資料：中央選舉委員會選舉資料庫、g0v/twgeojson", ha="center", fontsize=8, color="#6b6b6b")

    out = FIGURES / "map_2022_mayor.png"
    fig.savefig(out, facecolor=fig.get_facecolor(), bbox_inches="tight")
    print("saved", out)


if __name__ == "__main__":
    main()
