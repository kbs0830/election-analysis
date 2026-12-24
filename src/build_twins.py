"""投票雙胞胎（site/twins.html）的資料 → site/twins-data.js：368 個鄉鎮市區在每一張全國性選票上的得票率，加上地圖形狀。

選票：總統（1996 起）、立委不分區政黨票（2008 起）、公投與修憲複決（2004 起）。只收全台同一張選票的，縣市長、議員、區域立委每個地方的候選人不同，不能比。
兩地在一張選票上的差距＝½Σ|得票率之差|：每 100 張有效票至少要有幾張改投，兩地的比例才會一樣（0＝完全相同，100＝完全沒有重疊）。
總平均：三類選票各自先平均，再把有勾選的類別平均（不然 23 案公投會蓋過 8 次總統）。網頁當場算，這裡的 distances() 用來核對。
格式：TWINS={races:[{k,d,t,o:[名稱…],v:[每個選項一條，每個鄉鎮的得票率（千分之幾）]}], towns:[[縣市/鍵, 名稱]…], shape:[path…], vb}
選項依全國得票由多到少排。用法：python src/build_twins.py（要先有 cartogram.py 的輸出）
"""
import json

import numpy as np
import pandas as pd

from datasets import DIST
from paths import PROCESSED, ROOT

OUT = ROOT / "site" / "twins-data.js"


def tables() -> list[tuple[str, str, str, pd.DataFrame]]:
    """[(類別, 日期, 標題, 鄉鎮 × 選項的票數)]，新的在前。"""
    out = []
    tv = pd.read_csv(PROCESSED / "town_votes.csv")
    tv = tv[tv.dataset == "P"].assign(opt=lambda d: d.cand + "（" + d.party + "）")
    pv = pd.read_csv(PROCESSED / "leg_pv.csv").rename(columns={"party": "opt"})
    for kind, title, df in (("P", "總統", tv), ("L", "立委政黨票", pv)):
        for date, g in df.groupby("date"):
            out.append((kind, date, f"{date[:4]} {title}", g.assign(u=g.county + "/" + g.tkey).pivot_table(index="u", columns="opt", values="votes", aggfunc="sum").fillna(0)))
    ref = pd.read_csv(PROCESSED / "ref_town.csv")
    topic = pd.read_csv(PROCESSED / "ref_cases.csv").set_index(["date", "case"])
    for (date, case), g in ref.groupby(["date", "case"]):
        c = topic.loc[(date, case)]
        name = "修憲複決" if c.type == "A" else f"公投第 {case} 案"
        t = g.assign(u=g.county + "/" + g.tkey).groupby("u")[["agree", "disagree"]].sum().set_axis(["同意", "不同意"], axis=1)
        out.append(("R", date, f"{date[:4]} {name}｜" + " ".join(str(c.topic).split()), t))
    return sorted(out, key=lambda x: x[1], reverse=True)


def shares(t: pd.DataFrame, towns: list[str]) -> pd.DataFrame:
    if set(t.index) != set(towns):
        raise SystemExit(f"鄉鎮對不上：{sorted(set(t.index) ^ set(towns))[:10]}")
    t = t.loc[towns, t.sum().sort_values(ascending=False, kind="stable").index]
    if (t.sum(axis=1) <= 0).any():
        raise SystemExit("有鄉鎮沒有有效票")
    return t.div(t.sum(axis=1), axis=0)


def distances(races: list[tuple[str, np.ndarray]], kinds: str = "PLR") -> np.ndarray:
    """[(類別, 鄉鎮 × 選項的得票率)] → 鄉鎮兩兩之間的平均差距。"""
    by = []
    for k in kinds:
        own = [np.abs(s[:, None] - s[None]).sum(2) * 50 for kind, s in races if kind == k]
        by.append(np.mean(own, axis=0))
    return np.mean(by, axis=0)


def build() -> dict:
    g = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))
    towns = sorted(g["nation"])
    races = []
    for kind, date, title, t in tables():
        s = shares(t, towns)
        races.append({"k": kind, "d": date, "t": title, "o": s.columns.tolist(), "v": (s * 1000).round().astype(int).T.values.tolist()})
    return {"races": races, "towns": [[u, g["nation"][u]["n"]] for u in towns], "shape": [g["nation"][u]["d"] for u in towns], "vb": g["vb"]}


def main() -> None:
    x = build()
    OUT.write_text("window.TWINS=" + json.dumps(x, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8")
    n = {k: sum(r["k"] == k for r in x["races"]) for k in "PLR"}
    print(f"{OUT.name}：{len(x['towns'])} 個鄉鎮市區、總統 {n['P']}、政黨票 {n['L']}、公投 {n['R']}，{OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
