"""得票消長與分裂投票 → dist/election/swing.json、split.json（格式見各函式說明）。直接讀未截斷的 data/processed/*.csv。

用法：python src/swing.py   （先跑 build_site.py 用到的 prepare_*.py）
"""
import pandas as pd

from paths import PROCESSED
from publish import publish
from registry import m_cycle

PARTIES = ["民主進步黨", "中國國民黨", "台灣民眾黨"]
# 資料集 → (檔名, 篩選, 輪次)。L＝區域立委、LP＝不分區政黨票、C＝區域議員
SOURCES = {"M": ("town_votes", "M", m_cycle), "P": ("town_votes", "P", None), "L": ("leg_town", None, None), "LP": ("leg_pv", None, None), "C": ("council_town", None, m_cycle)}


EXTRA = {"L": "leg_county_extra", "C": "council_county_extra"}  # 鄉鎮檔不完整的縣市：只有縣市層級，用選區加總（跟 build_site 一樣）


def load(ds: str, county: bool = False) -> pd.DataFrame:
    """county＝True：縣市層級用的票，多併入 EXTRA（沒有 tkey，不能拿來算鄉鎮）。"""
    name, only, cyc = SOURCES[ds]
    v = pd.read_csv(PROCESSED / f"{name}.csv")
    if county and ds in EXTRA:
        v = pd.concat([v, pd.read_csv(PROCESSED / f"{EXTRA[ds]}.csv")], ignore_index=True)
    if only:
        v = v[v.dataset == only]
    v = v.assign(cyc=v.date.map(cyc or (lambda d: d[:4])))
    return v[v.cyc.notna()]


def shares(v: pd.DataFrame, level: list[str]) -> pd.DataFrame:
    """每個單位、每輪各政黨得票率（%）。列＝(cyc, 單位…)，欄＝政黨；沒有參選的是 NaN。"""
    votes = v.groupby(["cyc", *level, "party"]).votes.sum().unstack("party")
    return votes.div(votes.sum(axis=1), axis=0) * 100


def pedersen(a: pd.Series, b: pd.Series) -> float:
    """Pedersen 波動指數：各政黨得票率變化絕對值加總的一半（0＝完全沒變，100＝完全換一批）。無黨籍當成一個項目。"""
    return float(b.sub(a, fill_value=0).abs().sum() / 2)


def turnout(ds: str, level: list[str]) -> pd.Series:
    """投票率（%）；議員沒有投票率資料，回空的。"""
    name = {"M": "town_turnout", "P": "town_turnout", "L": "leg_turnout", "LP": "leg_turnout"}.get(ds)
    if not name:
        return pd.Series(dtype=float)
    t = pd.read_csv(PROCESSED / f"{name}.csv")
    if "dataset" in t:
        t = t[t.dataset == ds]
    t = t.assign(cyc=t.date.map(SOURCES[ds][2] or (lambda d: d[:4])))
    g = t[t.cyc.notna()].groupby(["cyc", *level])[["ballots", "electors"]].sum()
    return g.ballots / g.electors * 100


def swing_of(s: pd.DataFrame, to: pd.Series) -> dict:
    """{輪次: {單位: [民進黨, 國民黨, 民眾黨 增減百分點, 波動指數, 投票率增減]}}。該黨在任一屆沒有參選就是 null，不當成 0。"""
    s = s.reindex(columns=s.columns.union(PARTIES))
    cycles = sorted(s.index.unique(0))
    out = {}
    for old, new in zip(cycles, cycles[1:]):
        a, b = s.loc[old], s.loc[new]
        rec = {}
        for u in b.index.intersection(a.index):
            d = b.loc[u] - a.loc[u]
            rec["/".join(u) if isinstance(u, tuple) else u] = [None if pd.isna(d[p]) else round(float(d[p]), 1) for p in PARTIES] + [round(pedersen(a.loc[u], b.loc[u]), 1), change(to, old, new, u)]
        out[new] = rec
    return out


def change(to: pd.Series, old: str, new: str, u) -> float | None:
    key = u if isinstance(u, tuple) else (u,)
    a, b = to.get((old, *key)), to.get((new, *key))
    return None if a is None or b is None else round(float(b - a), 1)


def split_of(a: pd.DataFrame, b: pd.DataFrame) -> dict:
    """同一天兩張選票，同一政黨的得票率：{單位: [[a%, b%] 或 null × 三黨]}。"""
    a, b = (x.reindex(columns=x.columns.union(PARTIES)) for x in (a, b))
    out = {}
    for u in a.index.intersection(b.index):
        pair = [None if pd.isna(a.at[u, p]) or pd.isna(b.at[u, p]) else [round(float(a.at[u, p]), 1), round(float(b.at[u, p]), 1)] for p in PARTIES]
        if any(pair):
            out["/".join(u) if isinstance(u, tuple) else u] = pair
    return out


def nested(flat: dict) -> dict:
    """{"縣市/鄉鎮": x} → {縣市: {鄉鎮: x}}"""
    out: dict = {}
    for k, x in flat.items():
        county, tk = k.split("/")
        out.setdefault(county, {})[tk] = x
    return out


def main() -> None:
    data, by_county = {ds: load(ds) for ds in SOURCES}, {ds: load(ds, county=True) for ds in SOURCES}
    swing: dict = {"parties": PARTIES, "ds": {}}
    for ds, v in data.items():
        swing["ds"][ds] = {"nat": swing_of(shares(by_county[ds], ["county"]), turnout(ds, ["county"])), "town": {c: nested(x) for c, x in swing_of(shares(v, ["county", "tkey"]), turnout(ds, ["county", "tkey"])).items()}}
    split: dict = {"parties": PARTIES, "pairs": []}
    for a, b, label in (("P", "LP", ["總統票", "政黨票"]), ("P", "L", ["總統票", "區域立委票"]), ("L", "LP", ["區域立委票", "政黨票"]), ("M", "C", ["縣市長票", "議員票"])):
        cycles = {}
        # 只比同一個縣市、同一天投的兩張票（例：2022 嘉義市長延後投票、2008 總統與立委不同天，都不比）
        days = [set(zip(by_county[k].cyc, by_county[k].county, by_county[k].date)) for k in (a, b)]
        same = {(c, county) for c, county, _ in days[0] & days[1]}
        nat, town = ([src[k][[x in same for x in zip(src[k].cyc, src[k].county)]] for k in (a, b)] for src in (by_county, data))
        for c in sorted({c for c, _ in same}):
            cycles[c] = {"nat": split_of(*(shares(q[q.cyc == c], ["county"]).loc[c] for q in nat)), "town": nested(split_of(*(shares(q[q.cyc == c], ["county", "tkey"]).loc[c] for q in town)))}
        split["pairs"].append({"a": a, "b": b, "label": label, "cycles": cycles})
    publish("swing", "SWING", swing)
    publish("split", "SPLIT", split)
    print({ds: list(x["nat"]) for ds, x in swing["ds"].items()}, [(p["a"], p["b"], list(p["cycles"])) for p in split["pairs"]])


if __name__ == "__main__":
    main()
