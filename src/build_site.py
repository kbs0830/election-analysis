"""產生互動網站（site/）：index.html ＋ data/*.js（用 <script> 載入，雙擊 index.html 就能開，不需要伺服器）。

  site/data/geo.js    縣市界、各縣市的鄉鎮界（簡化後的 SVG path）
  site/data/data.js   縣市長（1997–2026）、總統（1996–2024）的縣市／鄉鎮得票、投票率

用法：python src/build_site.py   （先跑 prepare.py、analysis.py、prepare_town.py）
"""
import json

import numpy as np
import pandas as pd

import geo
from analysis import EXTRA
from map_mayor import PARTY_COLOR, PARTY_SHORT
from paths import PROCESSED, RAW, ROOT
from prepare_town import town_key

SITE = ROOT / "site"
COS = geo.COS
INSETS = {"連江縣": (119.22, 25.45, 1.5), "金門縣": (119.22, 22.75, 2.2)}  # 離島搬到左側空白海面：目標左上角經度、緯度、放大倍率
MANUAL_CENTER = {"新北市": (121.72, 24.88), "屏東縣": (120.62, 22.6), "台中市": (120.78, 24.25)}
M_BASE = [1997, 2001, 2005, 2009, 2014, 2018, 2022, 2026]
M_KEYS = ["1997/98", "2001/02", "2005/06", "2009/10", "2014", "2018", "2022", "2026"]
M_DATES = {"1997/98": "1997-11-29", "2001/02": "2001-12-01", "2005/06": "2005-12-03", "2009/10": "2009-12-05", "2014": "2014-11-29", "2018": "2018-11-24", "2022": "2022-11-26", "2026": "2026-11-28"}


def m_cycle(date: str) -> str | None:
    """縣市長：把日期歸到同一輪（1998 的直轄市長與 1997 的縣市長是同一輪）。1994 沒有對應輪次，不放進地圖。"""
    y = int(date[:4])
    near = min(M_BASE, key=lambda b: abs(b - y))
    return M_KEYS[M_BASE.index(near)] if abs(near - y) <= 1 else None


# ---------- 地圖 ----------
def county_geo() -> dict:
    g = json.loads((RAW / "twCounty2010.geo.json").read_text(encoding="utf-8"))
    out = {}
    for f in g["features"]:
        name = geo.GEO_RENAME.get(f["properties"]["name"], f["properties"]["name"])
        rings = geo.rings_of(f["geometry"], 0.004, 0.012)
        holes = geo.hole_rings(f["geometry"], 0.004, 0.012)
        if name in INSETS:
            lon0, lat0, k = INSETS[name]
            allp = np.vstack(rings)
            mx, my = allp[:, 0].min(), allp[:, 1].max()
            move = lambda rs: [np.column_stack([lon0 + (r[:, 0] - mx) * k, lat0 + (r[:, 1] - my) * k]) for r in rs]
            rings, holes = move(rings), move(holes)
            a = geo.anchor(rings)
        elif name in MANUAL_CENTER:
            a = [round(MANUAL_CENTER[name][0] * COS, 3), round(-MANUAL_CENTER[name][1], 3)]
        else:
            a = geo.anchor(rings)
        out[name] = {"d": geo.to_path(rings + holes), "a": a}
    return out


def town_geo() -> dict:
    towns = geo.load_towns(0.0010)
    out = {}
    for county, d in towns.items():
        items, xs, ys = {}, [], []
        for name, v in d.items():
            big = max(v["rings"], key=len)
            items[town_key(county, name)] = {"n": name, "d": geo.to_path(v["rings"] + v.get("holes", [])), "a": geo.anchor(v["rings"]), "w": round(float(np.ptp(big[:, 0]) * COS), 3)}
            for r in v["rings"]:
                xs += [r[:, 0].min() * COS, r[:, 0].max() * COS]
                ys += [-r[:, 1].max(), -r[:, 1].min()]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        pad = max(x1 - x0, y1 - y0) * 0.03
        out[county] = {"vb": [round(x0 - pad, 3), round(y0 - pad, 3), round(x1 - x0 + 2 * pad, 3), round(y1 - y0 + 2 * pad, 3)], "t": items}
    return out


# ---------- 資料 ----------
def build_data() -> dict:
    votes = pd.read_csv(PROCESSED / "town_votes.csv")
    turn = pd.read_csv(PROCESSED / "town_turnout.csv")
    parties = sorted(set(votes.party))
    pidx = {p: i for i, p in enumerate(parties)}
    out = {"P_": parties}
    for ds in ("M", "P"):
        v = votes[votes.dataset == ds].copy()
        t = turn[turn.dataset == ds].copy()
        cyc = m_cycle if ds == "M" else (lambda d: d[:4])
        v["cyc"], t["cyc"] = v.date.map(cyc), t.date.map(cyc)
        v, t = v[v.cyc.notna()], t[t.cyc.notna()]
        cycles = M_KEYS if ds == "M" else sorted(v.cyc.unique())
        dates = M_DATES if ds == "M" else {c: v[v.cyc == c].date.iloc[0] for c in cycles}

        def pack(g: pd.DataFrame, tg: pd.DataFrame) -> list:
            """[前三名[[姓名, 政黨序號, 得票率]], 領先率(pt), 投票率, 領先票數, 有效票合計]"""
            g = g.sort_values("votes", ascending=False)
            total = int(g.votes.sum())
            c = [[r.cand, pidx[r.party], round(r.votes / total * 100, 2)] for r in g.head(3).itertuples()]
            m = round(c[0][2] - c[1][2], 2) if len(c) > 1 else round(c[0][2], 2)
            mv = int(g.votes.iloc[0] - g.votes.iloc[1]) if len(g) > 1 else int(g.votes.iloc[0])
            to = round(float(tg.ballots.sum() / tg.electors.sum() * 100), 2) if len(tg) and tg.electors.sum() > 0 else None
            return [c, m, to, mv, total]

        nat, town, tname = {}, {}, {}
        for (cy, county), g in v.groupby(["cyc", "county"]):  # 縣市層級＝鄉鎮加總
            tg = t[(t.cyc == cy) & (t.county == county)]
            nat.setdefault(cy, {})[county] = pack(g.groupby(["cand", "party"], as_index=False).votes.sum(), tg)
        for (cy, county, tk), g in v.groupby(["cyc", "county", "tkey"]):
            tg = t[(t.cyc == cy) & (t.county == county) & (t.tkey == tk)]
            town.setdefault(county, {}).setdefault(cy, {})[tk] = pack(g, tg)
            tname[f"{county}/{tk}"] = g.town.iloc[0]
        out[ds] = {"cycles": cycles, "dates": dates, "nat": nat, "town": town, "tname": tname}
    out["nominal"] = {"新竹市": "2022 民眾黨 → 2026 登記為無黨籍（同一人連任）", "苗栗縣": "2022 無黨籍 → 2026 登記為國民黨", "金門縣": "2022 無黨籍 → 2026 登記為國民黨"}
    return out


def build_ref() -> dict:
    """公投：22 案（全國性 21 ＋ 2022 修憲複決）。每個單位 [同意票, 不同意票, 選舉人數, 投票數]。"""
    df = pd.read_csv(PROCESSED / "ref_town.csv")
    meta = pd.read_csv(PROCESSED / "ref_cases.csv")
    cases = [{"k": f"{r.date}#{r.case}", "date": r.date, "no": int(r.case), "type": r.type, "res": r.result, "topic": " ".join(str(r.topic).split())} for r in meta.itertuples()]
    df["k"] = df.date + "#" + df.case.astype(str)
    cols = ["agree", "disagree", "electors", "ballots"]
    nat = {}
    for (k, county), g in df.groupby(["k", "county"]):
        nat.setdefault(k, {})[county] = [int(g[c].sum()) for c in cols]
    town, tname = {}, {}
    for r in df.itertuples():
        town.setdefault(r.county, {}).setdefault(r.k, {})[r.tkey] = [int(r.agree), int(r.disagree), int(r.electors), int(r.ballots)]
        tname[f"{r.county}/{r.tkey}"] = r.town
    return {"cases": cases, "nat": nat, "town": town, "tname": tname}


INDEP = "無黨籍及未經政黨推薦"
COUNCIL_COLORS = {"時代力量": "#e0b100", "台灣基進": "#a8483d", "無黨團結聯盟": "#7f8c8d", "勞動黨": "#c0392b", "綠黨": "#5aa469", "社會民主黨": "#d6336c", "中華統一促進黨": "#6b4f9a"}


def build_council() -> dict:
    """議員：縣市／鄉鎮各政黨議員得票（區域議員）＋縣市當選席次。

    記錄格式與縣市長相同：[前幾名[[名稱, 政黨序號, 得票率]], 領先率(pt), None, 領先票數, 得票合計, 席次[[政黨序號, 席數]], 無黨籍占比]。
    「第一名」＝得票最多的**政黨**（無黨籍不是一個政黨，不參與排名，占比另列在最後一列與第 7 欄）。
    """
    tv = pd.read_csv(PROCESSED / "council_town.csv")
    seats = pd.read_csv(PROCESSED / "council_seats.csv")
    parties = sorted(set(tv.party) | set(seats.party))
    pidx = {p: i for i, p in enumerate(parties)}
    tv["cyc"], seats["cyc"] = tv.date.map(m_cycle), seats.date.map(m_cycle)
    tv, seats = tv[tv.cyc.notna()], seats[seats.cyc.notna()]

    def pack(g: pd.DataFrame, st: pd.DataFrame | None) -> list:
        g = g.groupby("party", as_index=False).votes.sum()
        total = int(g.votes.sum())
        indep = int(g[g.party == INDEP].votes.sum())
        reg = g[g.party != INDEP].sort_values("votes", ascending=False)
        rows = [[p, pidx[p], round(v / total * 100, 2)] for p, v in zip(reg.party.head(3), reg.votes.head(3))]
        if indep:
            rows.append([INDEP, pidx[INDEP], round(indep / total * 100, 2)])
        if not len(reg):
            rows = [[INDEP, pidx[INDEP], 100.0]]
        m = round(rows[0][2] - rows[1][2], 2) if len(reg) > 1 else round(rows[0][2], 2)
        mv = int(reg.votes.iloc[0] - reg.votes.iloc[1]) if len(reg) > 1 else (int(reg.votes.iloc[0]) if len(reg) else 0)
        sl = [[pidx[r.party], int(r.seats)] for r in st.sort_values("seats", ascending=False).itertuples()] if st is not None and len(st) else None
        return [rows, m, None, mv, total, sl, round(indep / total * 100, 2)]

    nat, town, tname = {}, {}, {}
    for (cy, county), g in tv.groupby(["cyc", "county"]):
        nat.setdefault(cy, {})[county] = pack(g, seats[(seats.cyc == cy) & (seats.county == county)])
    for (cy, county, tk), g in tv.groupby(["cyc", "county", "tkey"]):
        town.setdefault(county, {}).setdefault(cy, {})[tk] = pack(g, None)
        tname[f"{county}/{tk}"] = g.town.iloc[0]
    cycles = [c for c in M_KEYS if c in nat]
    return {"P": parties, "cycles": cycles, "dates": {c: M_DATES[c] for c in cycles}, "nat": nat, "town": town, "tname": tname, "colors": COUNCIL_COLORS}


def build_village() -> dict:
    """村里長：每個鄉鎮／縣市每屆的村里數、候選人數、無競爭里數、女性當選數、各政黨當選里長數、投票率。

    記錄：[前幾名政黨[[名稱, 政黨序號, 占里數%]], 領先(pt), 投票率, 領先里數, 村里數, [村里數, 候選人數, 女性當選, 無競爭里數], 無黨籍占比%]
    「最多里長的政黨」不含無黨籍（無黨籍不是一個政黨）。
    """
    st = pd.read_csv(PROCESSED / "village_town.csv")
    pt = pd.read_csv(PROCESSED / "village_party.csv")
    parties = sorted(set(pt.party))
    pidx = {p: i for i, p in enumerate(parties)}
    st["cyc"], pt["cyc"] = st.date.map(m_cycle), pt.date.map(m_cycle)

    def pack(sg: pd.DataFrame, pg: pd.DataFrame) -> list:
        n, c, f, u, pend = (int(sg[k].sum()) for k in ("villages", "cands", "female", "unopposed", "pending"))
        win = pg.groupby("party").winners.sum()
        indep = int(win.get(INDEP, 0))
        reg = win[win.index != INDEP].sort_values(ascending=False)
        rows = [[p, pidx[p], round(k / n * 100, 2)] for p, k in reg.head(3).items()]
        if indep:
            rows.append([INDEP, pidx[INDEP], round(indep / n * 100, 2)])
        m = round(rows[0][2] - rows[1][2], 2) if len(reg) > 1 else (round(rows[0][2], 2) if len(reg) else 0.0)
        mv = int(reg.iloc[0] - reg.iloc[1]) if len(reg) > 1 else (int(reg.iloc[0]) if len(reg) else 0)
        el = sg.electors.sum(min_count=1)
        to = round(float(sg.ballots.sum() / el * 100), 2) if el and el > 0 else None
        return [rows, m, to, mv, n, [n, c, f, u, pend], round(indep / n * 100, 2)]

    nat, town, tname = {}, {}, {}
    for (cy, county), sg in st.groupby(["cyc", "county"]):
        nat.setdefault(cy, {})[county] = pack(sg, pt[(pt.cyc == cy) & (pt.county == county)])
    for (cy, county, tk), sg in st.groupby(["cyc", "county", "tkey"]):
        town.setdefault(county, {}).setdefault(cy, {})[tk] = pack(sg, pt[(pt.cyc == cy) & (pt.county == county) & (pt.tkey == tk)])
        tname[f"{county}/{tk}"] = sg.town.iloc[0]
    cycles = [c for c in M_KEYS if c in nat]
    return {"P": parties, "cycles": cycles, "dates": {c: M_DATES[c] for c in cycles}, "nat": nat, "town": town, "tname": tname, "colors": COUNCIL_COLORS}


def build_legislator() -> dict:
    """立委：區域立委（1995–2024）各政黨得票、縣市席次；不分區政黨票（2008 起）；投票率（政黨票那張票，2008 起）。

    記錄：[區域前幾名政黨[[名稱, 政黨序號, 得票率]], 領先, 投票率, 領先票數, 區域得票合計, 席次[[政黨序號, 席數]], 無黨籍占比, 政黨票[[前三名], 領先, 領先票數, 合計]]
    """
    tv = pd.read_csv(PROCESSED / "leg_town.csv")
    pv = pd.read_csv(PROCESSED / "leg_pv.csv")
    seats = pd.read_csv(PROCESSED / "leg_seats.csv")
    tu = pd.read_csv(PROCESSED / "leg_turnout.csv")
    parties = sorted(set(tv.party) | set(pv.party) | set(seats.party))
    pidx = {p: i for i, p in enumerate(parties)}
    dates = sorted(set(tv.date))
    cyc = {d: d[:4] for d in dates}
    for df in (tv, pv, seats, tu):
        df["cyc"] = df.date.map(cyc)

    def rank(g: pd.DataFrame, drop_indep: bool):
        g = g.groupby("party", as_index=False).votes.sum()
        total = int(g.votes.sum())
        indep = int(g[g.party == INDEP].votes.sum())
        reg = (g[g.party != INDEP] if drop_indep else g).sort_values("votes", ascending=False)
        rows = [[p, pidx[p], round(v / total * 100, 2)] for p, v in zip(reg.party.head(3), reg.votes.head(3))]
        m = round(rows[0][2] - rows[1][2], 2) if len(reg) > 1 else (round(rows[0][2], 2) if len(reg) else 0.0)
        mv = int(reg.votes.iloc[0] - reg.votes.iloc[1]) if len(reg) > 1 else (int(reg.votes.iloc[0]) if len(reg) else 0)
        return rows, m, mv, total, indep

    def pack(g, pg, st, tg):
        rows, m, mv, total, indep = rank(g, True)
        if indep:
            rows.append([INDEP, pidx[INDEP], round(indep / total * 100, 2)])
        sl = [[pidx[r.party], int(r.seats)] for r in st.sort_values("seats", ascending=False).itertuples()] if st is not None and len(st) else None
        to = round(float(tg.ballots.sum() / tg.electors.sum() * 100), 2) if tg is not None and len(tg) and tg.electors.sum() > 0 else None
        pvr = None
        if pg is not None and len(pg):
            r2, m2, mv2, t2, _ = rank(pg, False)
            pvr = [r2, m2, mv2, t2]
        return [rows, m, to, mv, total, sl, round(indep / total * 100, 2), pvr]

    nat, town, tname = {}, {}, {}
    for (cy, county), g in tv.groupby(["cyc", "county"]):
        nat.setdefault(cy, {})[county] = pack(g, pv[(pv.cyc == cy) & (pv.county == county)], seats[(seats.cyc == cy) & (seats.county == county)], tu[(tu.cyc == cy) & (tu.county == county)])
    ex = pd.read_csv(PROCESSED / "leg_county_extra.csv")  # 鄉鎮資料不完整的縣市（2004 雲林、台東）：縣市層級改用選區加總
    ex["cyc"] = ex.date.map(cyc)
    for (cy, county), g in ex.groupby(["cyc", "county"]):
        nat.setdefault(cy, {})[county] = pack(g, pv[(pv.cyc == cy) & (pv.county == county)], seats[(seats.cyc == cy) & (seats.county == county)], tu[(tu.cyc == cy) & (tu.county == county)])
    for (cy, county, tk), g in tv.groupby(["cyc", "county", "tkey"]):
        town.setdefault(county, {}).setdefault(cy, {})[tk] = pack(g, pv[(pv.cyc == cy) & (pv.county == county) & (pv.tkey == tk)], None, tu[(tu.cyc == cy) & (tu.county == county) & (tu.tkey == tk)])
        tname[f"{county}/{tk}"] = g.town.iloc[0]
    cycles = sorted(nat)
    return {"P": parties, "cycles": cycles, "dates": {cyc[d]: d for d in dates}, "nat": nat, "town": town, "tname": tname, "colors": COUNCIL_COLORS}


def main() -> None:
    (SITE / "data").mkdir(parents=True, exist_ok=True)
    x0, x1 = 119.1 * COS, 122.2 * COS
    geo_js = {"vb": [round(x0, 3), -25.6, round(x1 - x0, 3), 3.9], "county": county_geo(), "town": town_geo()}
    (SITE / "data" / "geo.js").write_text("window.GEO=" + json.dumps(geo_js, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8")
    data = build_data()
    data["colors"] = {**EXTRA, **PARTY_COLOR}
    data["short"] = PARTY_SHORT
    (SITE / "data" / "data.js").write_text("window.DATA=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8")
    (SITE / "data" / "council.js").write_text("window.COUNCIL=" + json.dumps(build_council(), ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8")
    if (PROCESSED / "leg_town.csv").exists():
        (SITE / "data" / "legislator.js").write_text("window.LEGIS=" + json.dumps(build_legislator(), ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8")
    if (PROCESSED / "village_town.csv").exists():
        (SITE / "data" / "village.js").write_text("window.VILLAGE=" + json.dumps(build_village(), ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8")
    (SITE / "data" / "ref.js").write_text("window.REF=" + json.dumps(build_ref(), ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8")
    (SITE / "index.html").write_text((SITE / "template.html").read_text(encoding="utf-8"), encoding="utf-8")
    for f in ("index.html", "data/geo.js", "data/data.js", "data/ref.js", "data/council.js", "data/village.js", "data/legislator.js"):
        if (SITE / f).exists():
            print(f, f"{(SITE / f).stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
