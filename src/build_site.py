"""把清理過的資料（data/processed/*.csv）組成網站用的資料，一次產生兩份：

  dist/election/*.json   kbs0830 網站（React 版）讀的：geo-county／geo-town、每個資料集一個 <file>.json（檔名見 config/datasets.json）
  site/data/*.js         舊的單檔靜態網站（site/index.html，雙擊就能開）讀的，內容相同、只是包成 window.X=…;

有哪些資料集、各自怎麼組，由 config/datasets.json 的 `builder` 決定（下面的 BUILDERS）。
新增一屆（總統、立委、公投、縣市長…）不用改這裡；新增「一種」資料集看 docs/ADD_ELECTION.md。

用法：python src/build_site.py   （先跑 prepare.py、analysis.py、prepare_town.py；一般用 update.py 一次跑完）
"""
import json
from collections.abc import Callable

import numpy as np
import pandas as pd

import geo
from datasets import DATASETS, DIST, PARTY_COLOR, PARTY_SHORT, of_builder
from paths import PROCESSED, ROOT
from prepare_town import town_key
from registry import M_DATES, M_KEYS, m_cycle, nominal_notes

SITE = ROOT / "site"
COS = geo.COS
INSETS = {"連江縣": (119.22, 25.45, 1.5), "金門縣": (119.22, 22.75, 2.2)}  # 離島搬到左側空白海面：目標左上角經度、緯度、放大倍率
MANUAL_CENTER = {"新北市": (121.72, 24.88), "屏東縣": (120.62, 22.6), "台中市": (120.78, 24.25)}
INDEP = "無黨籍及未經政黨推薦"


# ---------- 地圖 ----------
def county_geo() -> dict:
    out = {}
    for name, g in geo.simplify(geo.load_counties(), 0.004, 0.012).items():
        rings, holes = g["rings"], g["holes"]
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


# ---------- 各資料集共用的骨架 ----------
def cycle_fn(rule: str) -> Callable[[str], str | None]:
    """輪次怎麼分（config/datasets.json 的 cycles）：mayor＝registry.py 的 MAYOR_CYCLES；year＝投票日的年份。"""
    return m_cycle if rule == "mayor" else (lambda d: d[:4])


_index: dict[tuple[int, bool], tuple[pd.DataFrame, dict]] = {}  # 表 → (輪次, 縣市（, 鄉鎮）) 的列號；連表一起存，id 才不會被重用


def pick(df: pd.DataFrame, cy: str, county: str, tk: str | None = None) -> pd.DataFrame:
    """某輪、某縣市（、某鄉鎮）的列。先建好索引再查，不要每個鄉鎮都掃整張表（全部有上萬個鄉鎮次）。"""
    k = (id(df), tk is not None)
    if k not in _index:
        _index[k] = (df, df.groupby(["cyc", "county"] + (["tkey"] if tk is not None else [])).indices)
    rows = _index[k][1].get((cy, county) if tk is None else (cy, county, tk))
    return df.iloc[rows if rows is not None else []]


def assemble(tv: pd.DataFrame, nat_pack: Callable, town_pack: Callable, extra_nat: Callable | None = None):
    """縣市層級與鄉鎮層級的 {輪次: {單位: 記錄}} 結構。tv 要有 cyc、county、tkey、town 欄；
    nat_pack(cy, county, 該縣市的列)、town_pack(cy, county, tkey, 該鄉鎮的列) 各自決定一筆記錄的內容（各資料集真正不同的地方）。
    extra_nat(nat)：縣市層級要額外補的（立委 2004 兩縣鄉鎮資料不完整）。"""
    nat, town, tname = {}, {}, {}
    for (cy, county), g in tv.groupby(["cyc", "county"]):
        if (rec := nat_pack(cy, county, g)) is not None:
            nat.setdefault(cy, {})[county] = rec
    if extra_nat:
        extra_nat(nat)
    for (cy, county, tk), g in tv.groupby(["cyc", "county", "tkey"]):
        if (rec := town_pack(cy, county, tk, g)) is not None:
            town.setdefault(county, {}).setdefault(cy, {})[tk] = rec
        tname[f"{county}/{tk}"] = g.town.iloc[0]
    return nat, town, tname


def finish(parties: list[str], cycles: list[str], dates: dict, nat: dict, town: dict, tname: dict) -> dict:
    return {"parties": parties, "cycles": cycles, "dates": dates, "nat": nat, "town": town, "tname": tname}


def party_index(*sets) -> tuple[list[str], dict[str, int]]:
    parties = sorted(set().union(*sets))
    return parties, {p: i for i, p in enumerate(parties)}


def mayor_axis(nat: dict) -> tuple[list[str], dict[str, str]]:
    cycles = [c for c in M_KEYS if c in nat]
    return cycles, {c: M_DATES[c] for c in cycles}


# ---------- 各資料集（builder） ----------
def build_candidates(cfgs: list[dict]) -> dict[str, dict]:
    """縣市長、總統：每個單位 [前三名[[姓名, 政黨序號, 得票率]], 領先率(pt), 投票率, 領先票數, 有效票合計]。
    同一份 town_votes.csv（欄位 dataset 區分），政黨序號在這幾個資料集之間共用。"""
    votes = pd.read_csv(PROCESSED / "town_votes.csv")
    turn = pd.read_csv(PROCESSED / "town_turnout.csv")
    parties, pidx = party_index(votes.party)

    def pack(g: pd.DataFrame, tg: pd.DataFrame) -> list:
        g = g.sort_values("votes", ascending=False)
        total = int(g.votes.sum())
        c = [[r.cand, pidx[r.party], round(r.votes / total * 100, 2)] for r in g.head(3).itertuples()]
        m = round(c[0][2] - c[1][2], 2) if len(c) > 1 else round(c[0][2], 2)
        mv = int(g.votes.iloc[0] - g.votes.iloc[1]) if len(g) > 1 else int(g.votes.iloc[0])
        to = round(float(tg.ballots.sum() / tg.electors.sum() * 100), 2) if len(tg) and tg.electors.sum() > 0 else None
        return [c, m, to, mv, total]

    out = {}
    for cfg in cfgs:
        cyc = cycle_fn(cfg["cycles"])
        v = votes[votes.dataset == cfg["id"]].copy()
        t = turn[turn.dataset == cfg["id"]].copy()
        v["cyc"], t["cyc"] = v.date.map(cyc), t.date.map(cyc)
        v, t = v[v.cyc.notna()], t[t.cyc.notna()]
        if cfg["cycles"] == "mayor":
            cycles, dates = M_KEYS, M_DATES
        else:
            cycles = sorted(v.cyc.unique())
            dates = {c: v[v.cyc == c].date.iloc[0] for c in cycles}
        nat, town, tname = assemble(
            v,
            lambda cy, county, g: pack(g.groupby(["cand", "party"], as_index=False).votes.sum(), pick(t, cy, county)),  # 縣市層級＝鄉鎮加總
            lambda cy, county, tk, g: pack(g, pick(t, cy, county, tk)),
        )
        out[cfg["id"]] = finish(parties, cycles, dates, nat, town, tname)
    return out


def ref_rule(date: str, kind: str) -> str:
    """這一案適用哪一種法定通過門檻：
    const50  憲法修正案複決：有效同意票過選舉人總額的半數（憲法增修條文第 12 條）
    double50 2018 年以前：投票人數達投票權人的一半，且有效票過半數同意（修正前的公民投票法）
    q25      2018-01-03 修正公布起：同意多於不同意，且同意票達投票權人的四分之一（公民投票法第 29 條）"""
    return "const50" if kind == "A" else "double50" if date < "2018-01-03" else "q25"


def ref_passed(rule: str, agree: int, disagree: int, electors: int, ballots: int) -> bool:
    if rule == "const50":
        return agree * 2 > electors
    return agree > disagree and (ballots * 2 >= electors if rule == "double50" else agree * 4 >= electors)


def build_referendum(cfgs: list[dict]) -> dict[str, dict]:
    """公投：每案一輪（全國性＋2022 修憲複決）。每個單位 [同意票, 不同意票, 選舉人數, 投票數]。"""
    df = pd.read_csv(PROCESSED / "ref_town.csv")
    meta = pd.read_csv(PROCESSED / "ref_cases.csv")
    cases = [{"k": f"{r.date}#{r.case}", "date": r.date, "no": int(r.case), "type": r.type, "rule": ref_rule(r.date, r.type), "res": r.result, "topic": " ".join(str(r.topic).split())} for r in meta.itertuples()]
    df["k"] = df.date + "#" + df.case.astype(str)
    cols = ["agree", "disagree", "electors", "ballots"]
    nat = {}
    for (k, county), g in df.groupby(["k", "county"]):
        nat.setdefault(k, {})[county] = [int(g[c].sum()) for c in cols]
    town, tname = {}, {}
    for r in df.itertuples():
        town.setdefault(r.county, {}).setdefault(r.k, {})[r.tkey] = [int(r.agree), int(r.disagree), int(r.electors), int(r.ballots)]
        tname[f"{r.county}/{r.tkey}"] = r.town
    return {cfgs[0]["id"]: {"cases": cases, "nat": nat, "town": town, "tname": tname}}


def share_rows(g: pd.DataFrame, pidx: dict, drop_indep: bool = True):
    """政黨得票表 → (前三名[[政黨, 序號, %]], 領先 pt, 領先票數, 合計, 無黨籍票)。無黨籍不是一個政黨，預設不參與排名。
    整個單位只有無黨籍時沒有政黨可比：領先一律 0（議員、立委、村里長同一規則），呼叫端再把無黨籍補在最後一列。"""
    votes: dict[str, int] = {}
    for p, v in zip(g.party.tolist(), g.votes.tolist()):
        votes[p] = votes.get(p, 0) + int(v)
    total, indep = sum(votes.values()), votes.get(INDEP, 0)
    reg = sorted(((p, v) for p, v in votes.items() if not (drop_indep and p == INDEP)), key=lambda x: (-x[1], x[0]))  # 同票照政黨名稱排
    rows = [[p, pidx[p], round(v / total * 100, 2)] for p, v in reg[:3]]
    m = round(rows[0][2] - rows[1][2], 2) if len(reg) > 1 else (round(rows[0][2], 2) if reg else 0.0)
    mv = reg[0][1] - reg[1][1] if len(reg) > 1 else (reg[0][1] if reg else 0)
    return rows, m, mv, total, indep


def seat_list(st: pd.DataFrame | None, pidx: dict):
    return [[pidx[r.party], int(r.seats)] for r in st.sort_values("seats", ascending=False).itertuples()] if st is not None and len(st) else None


def build_council(cfgs: list[dict]) -> dict[str, dict]:
    """議員：縣市／鄉鎮各政黨議員得票（區域議員）＋縣市當選席次。

    記錄：[前幾名[[名稱, 政黨序號, 得票率]], 領先率(pt), None, 領先票數, 得票合計, 席次[[政黨序號, 席數]], 無黨籍占比]。
    「第一名」＝得票最多的**政黨**（無黨籍不是一個政黨，不參與排名，占比另列在最後一列與第 7 欄）。
    """
    cfg = cfgs[0]
    cyc = cycle_fn(cfg["cycles"])
    tv = pd.read_csv(PROCESSED / "council_town.csv")
    seats = pd.read_csv(PROCESSED / "council_seats.csv")
    ex = pd.read_csv(PROCESSED / "council_county_extra.csv")  # 鄉鎮資料不完整的縣市：縣市層級改用選區加總
    parties, pidx = party_index(tv.party, seats.party, ex.party)
    for df in (tv, seats, ex):
        df["cyc"] = df.date.map(cyc)
    tv, seats, ex = (df[df.cyc.notna()] for df in (tv, seats, ex))

    def pack(g: pd.DataFrame, st: pd.DataFrame | None) -> list:
        rows, m, mv, total, indep = share_rows(g, pidx)
        if indep:
            rows.append([INDEP, pidx[INDEP], round(indep / total * 100, 2)])
        return [rows, m, None, mv, total, seat_list(st, pidx), round(indep / total * 100, 2)]

    def county_pack(cy, county, g):
        return pack(g, pick(seats, cy, county))

    def add_extra(nat: dict) -> None:
        for (cy, county), g in ex.groupby(["cyc", "county"]):
            nat.setdefault(cy, {})[county] = county_pack(cy, county, g)

    nat, town, tname = assemble(tv, county_pack, lambda cy, county, tk, g: pack(g, None), add_extra)
    cycles, dates = mayor_axis(nat)
    return {cfg["id"]: finish(parties, cycles, dates, nat, town, tname)}


def build_village(cfgs: list[dict]) -> dict[str, dict]:
    """村里長：每個鄉鎮／縣市每屆的村里數、候選人數、無競爭里數、女性當選數、各政黨當選里長數、投票率。

    記錄：[前幾名政黨[[名稱, 政黨序號, 占里數%]], 領先(pt), 投票率, 領先里數, 村里數, [村里數, 候選人數, 女性當選, 無競爭里數, 未決定里數], 無黨籍占比%]
    「最多里長的政黨」不含無黨籍（無黨籍不是一個政黨）。
    """
    cfg = cfgs[0]
    cyc = cycle_fn(cfg["cycles"])
    st = pd.read_csv(PROCESSED / "village_town.csv")
    pt = pd.read_csv(PROCESSED / "village_party.csv")
    parties, pidx = party_index(pt.party)
    st["cyc"], pt["cyc"] = st.date.map(cyc), pt.date.map(cyc)

    def pack(sg: pd.DataFrame, pg: pd.DataFrame) -> list:
        n, c, f, u, pend = (int(sg[k].sum()) for k in ("villages", "cands", "female", "unopposed", "pending"))
        if not n:  # 全部村里都同票未定：沒有可算的占比，當成沒有資料
            return None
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

    nat, town, tname = assemble(
        st,
        lambda cy, county, g: pack(g, pick(pt, cy, county)),
        lambda cy, county, tk, g: pack(g, pick(pt, cy, county, tk)),
    )
    cycles, dates = mayor_axis(nat)
    return {cfg["id"]: finish(parties, cycles, dates, nat, town, tname)}


def build_legislator(cfgs: list[dict]) -> dict[str, dict]:
    """立委：區域立委各政黨得票、縣市席次；不分區政黨票（2008 起）；投票率（政黨票那張票，2008 起）。

    記錄：[區域前幾名政黨[[名稱, 政黨序號, 得票率]], 領先, 投票率, 領先票數, 區域得票合計, 席次[[政黨序號, 席數]], 無黨籍占比, 政黨票[[前三名], 領先, 領先票數, 合計]]
    """
    cfg = cfgs[0]
    cyc = cycle_fn(cfg["cycles"])
    tv = pd.read_csv(PROCESSED / "leg_town.csv")
    pv = pd.read_csv(PROCESSED / "leg_pv.csv")
    seats = pd.read_csv(PROCESSED / "leg_seats.csv")
    tu = pd.read_csv(PROCESSED / "leg_turnout.csv")
    ex = pd.read_csv(PROCESSED / "leg_county_extra.csv")  # 鄉鎮資料不完整的縣市（2004 雲林、台東）：縣市層級改用選區加總；可能有只出現在這裡的政黨
    parties, pidx = party_index(tv.party, pv.party, seats.party, ex.party)
    dates = sorted(set(tv.date))
    for df in (tv, pv, seats, tu, ex):
        df["cyc"] = df.date.map(cyc)

    def pack(g, pg, st, tg):
        rows, m, mv, total, indep = share_rows(g, pidx)
        if indep:
            rows.append([INDEP, pidx[INDEP], round(indep / total * 100, 2)])
        to = round(float(tg.ballots.sum() / tg.electors.sum() * 100), 2) if tg is not None and len(tg) and tg.electors.sum() > 0 else None
        pvr = None
        if pg is not None and len(pg):
            r2, m2, mv2, t2, _ = share_rows(pg, pidx, drop_indep=False)
            pvr = [r2, m2, mv2, t2]
        return [rows, m, to, mv, total, seat_list(st, pidx), round(indep / total * 100, 2), pvr]

    def county_pack(cy, county, g):
        return pack(g, pick(pv, cy, county), pick(seats, cy, county), pick(tu, cy, county))

    def add_extra(nat: dict) -> None:
        for (cy, county), g in ex.groupby(["cyc", "county"]):
            nat.setdefault(cy, {})[county] = county_pack(cy, county, g)

    nat, town, tname = assemble(tv, county_pack, lambda cy, county, tk, g: pack(g, pick(pv, cy, county, tk), None, pick(tu, cy, county, tk)), add_extra)
    return {cfg["id"]: finish(parties, sorted(nat), {cyc(d): d for d in dates}, nat, town, tname)}


# builder 名稱 → (函式, 需要的清理後檔案；缺檔就略過這個資料集)。config/datasets.json 的 `builder` 對這裡。
BUILDERS: dict[str, tuple[Callable[[list[dict]], dict[str, dict]], str]] = {
    "candidate": (build_candidates, "town_votes.csv"),
    "referendum": (build_referendum, "ref_town.csv"),
    "council": (build_council, "council_town.csv"),
    "village": (build_village, "village_town.csv"),
    "legislator": (build_legislator, "leg_town.csv"),
}


def build_all() -> dict[str, dict]:
    """每個資料集代號 → 網站格式的資料（依 config/datasets.json 的順序）。"""
    done: dict[str, dict] = {}
    for name, (fn, needs) in BUILDERS.items():
        cfgs = of_builder(name)
        if not cfgs:
            continue
        if not (PROCESSED / needs).exists():
            print(f"略過 {name}：沒有 {needs}")
            continue
        done.update(fn(cfgs))
    missing = [d["id"] for d in DATASETS if d["builder"] not in BUILDERS]
    if missing:
        raise SystemExit(f"config/datasets.json 的 builder 不認得：{missing}（可用：{sorted(BUILDERS)}）")
    return {d["id"]: done[d["id"]] for d in DATASETS if d["id"] in done}


# ---------- 輸出 ----------
def dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


# 舊的單檔靜態網站（site/index.html）讀的檔案：資料集代號 → (檔名, window 變數)。M、P 合在 data.js；沒列在這裡的資料集只出現在 dist/。
LEGACY_JS = {"C": ("council.js", "COUNCIL"), "V": ("village.js", "VILLAGE"), "L": ("legislator.js", "LEGIS"), "R": ("ref.js", "REF")}


def write_legacy_site(geo_js: dict, all_ds: dict[str, dict]) -> None:
    out = SITE / "data"
    out.mkdir(parents=True, exist_ok=True)
    (out / "geo.js").write_text("window.GEO=" + dump(geo_js) + ";", encoding="utf-8")
    main_ds = {k: all_ds[k] for k in ("M", "P") if k in all_ds}
    data = {"P_": next(iter(main_ds.values()))["parties"]}
    data.update({k: {x: y for x, y in v.items() if x != "parties"} for k, v in main_ds.items()})
    data.update({"nominal": nominal_notes(), "colors": PARTY_COLOR, "short": PARTY_SHORT})
    data["breaks"] = {d["id"]: d["ui"]["systemBreak"] for d in DATASETS if "systemBreak" in d.get("ui", {})}  # 選制改變的分界
    data["cmp"] = {k: v["cycles"] for k, v in all_ds.items() if "cycles" in v}  # 對照選單的屆次：不用先載入各資料集
    if "L" in all_ds:
        data["cmp"]["LP"] = [c for c in all_ds["L"]["cycles"] if any(r[7] for r in all_ds["L"]["nat"][c].values())]  # 有政黨票的屆次
    (out / "data.js").write_text("window.DATA=" + dump(data) + ";", encoding="utf-8")
    for ds_id, (name, var) in LEGACY_JS.items():
        if ds_id not in all_ds:
            continue
        x = dict(all_ds[ds_id])
        if "parties" in x:  # 舊格式：陣列叫 P，另外帶政黨色
            x = {"P": x.pop("parties"), **x, "colors": PARTY_COLOR}
        (out / name).write_text(f"window.{var}=" + dump(x) + ";", encoding="utf-8")
    (SITE / "index.html").write_text((SITE / "template.html").read_text(encoding="utf-8"), encoding="utf-8")


def write_dist(geo_js: dict, all_ds: dict[str, dict]) -> None:
    DIST.mkdir(parents=True, exist_ok=True)
    files = {"geo-county": {"vb": geo_js["vb"], "county": geo_js["county"]}, "geo-town": {"town": geo_js["town"]}}
    files.update({d["file"]: all_ds[d["id"]] for d in DATASETS if d["id"] in all_ds})
    for name, obj in files.items():
        (DIST / f"{name}.json").write_text(dump(obj), encoding="utf-8")
        print(f"{name + '.json':16s} {(DIST / (name + '.json')).stat().st_size / 1024:7.0f} KB")


def main() -> None:
    x0, x1 = 119.1 * COS, 122.2 * COS
    geo_js = {"vb": [round(x0, 3), -25.6, round(x1 - x0, 3), 3.9], "county": county_geo(), "town": town_geo()}
    all_ds = build_all()
    write_dist(geo_js, all_ds)
    write_legacy_site(geo_js, all_ds)


if __name__ == "__main__":
    main()
