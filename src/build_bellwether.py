"""章魚哥排行（site/bellwether.html）的資料：每個地方在每一張全國性選票上，跟全國結果差多少。

誤差＝½Σ|當地得票率 − 全國得票率|：每 100 張有效票，至少要有幾張改投，當地的比例才會跟全國一樣（跟投票雙胞胎同一種算法）。
同步＝（民進黨 − 國民黨）得票率差距，當地減全國；每次都差一樣多，就是跟著全國一起擺動。
  site/bellwether-data.js     BELL={races:[{k,d,t,w,e:[每個鄉鎮的誤差×100],h:"每個鄉鎮第一名跟全國一樣嗎 0/1",m:[同步用的差×100] 或沒有}], towns:[[縣市/鍵, 名稱]], split:{t,v}}
  site/bellwether-village.js  BELL_V={縣市/鍵: [[村里, 四次總統誤差×100, 2024 政黨票誤差×100, 四次差距差×100, 命中 0/1 字串, 界線可能調整過 0/1] 或 [村里, 原因]]}
split：把歷屆切成前後兩半，前半挑出來的前 10 名，後半排第幾。檢查「準」是不是運氣。
村里的政黨票只有三黨和其他（village_history.py 只留三黨），所以其他黨合併成一項；總統三組候選人都有。
用法：python src/build_bellwether.py（要先跑 build_village_site.py 與 cartogram.py）
"""
import json

import numpy as np
import pandas as pd

from build_twins import shares, tables
from datasets import DIST
from paths import PROCESSED, ROOT
from slices import COUNTY_CODE

SITE = ROOT / "site"
DPP, KMT = "民主進步黨", "中國國民黨"
YEARS = ["2012", "2016", "2020", "2024"]
TOP = 10


def cents(x) -> list[int]:
    return [int(round(float(v) * 100)) for v in x]


def halves(names: list, first: np.ndarray, second: np.ndarray, hit1: np.ndarray, hit2: np.ndarray) -> dict:
    """first／second＝兩段的平均誤差；hit1／hit2＝兩段裡第一名每次都跟全國一樣嗎。"""
    r1, r2 = (pd.Series(x).rank(method="min").astype(int) for x in (first, second))
    top = np.argsort(first, kind="stable")[:TOP]
    return {"n": len(names), "top": [[names[i], cents([first[i]])[0], cents([second[i]])[0], int(r2[i])] for i in top], "mid": cents([np.median(second)])[0],
            "rho": round(float(r1.corr(r2)), 2), "hit": [int(hit1.sum()), int((hit1 & hit2).sum()), int((~hit1).sum()), int((~hit1 & hit2).sum())]}


def towns() -> dict:
    nation = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))["nation"]
    keys = sorted(nation)
    races, early, late = [], [], []
    for kind, date, title, t in reversed(tables()):
        s = shares(t, keys)
        whole = (t.sum() / t.sum().sum())[s.columns]
        err, hit = (s - whole).abs().sum(axis=1).to_numpy() * 50, s.to_numpy().argmax(axis=1) == whole.to_numpy().argmax()
        race = {"k": kind, "d": date, "t": title, "w": whole.idxmax(), "e": cents(err), "h": "".join("01"[int(x)] for x in hit)}
        if kind != "R":
            gap = [next(c for c in s.columns if c == p or c.endswith(f"（{p}）")) for p in (DPP, KMT)]
            race["m"] = cents((s[gap[0]] - s[gap[1]] - whole[gap[0]] + whole[gap[1]]) * 100)
        races.append(race)
        if kind == "P":
            (early if date < "2016" else late).append((err, hit))
    a, b = ([np.mean([e for e, _ in x], axis=0), np.all([h for _, h in x], axis=0)] for x in (early, late))
    return {"races": races, "towns": [[k, nation[k]["n"]] for k in keys], "split": {"t": halves(list(range(len(keys))), a[0], b[0], a[1], b[1])}}


def call(path) -> dict:
    """VILLAGES…("代碼",{…}) → {…}"""
    text = path.read_text(encoding="utf-8")
    return json.loads(text[text.index(",") + 1:text.rindex(")")])


def national() -> tuple[dict, dict]:
    tv = pd.read_csv(PROCESSED / "town_votes.csv")
    tv = tv[tv.dataset == "P"]
    pv = pd.read_csv(PROCESSED / "leg_pv.csv")
    pv = pv[pv.date.str[:4] == YEARS[-1]].groupby("party").votes.sum()
    pres = {y: g.groupby("party").votes.sum() for y, g in tv.groupby(tv.date.str[:4])}
    return {y: (v / v.sum() * 100).to_dict() for y, v in pres.items()}, (pv / pv.sum() * 100).to_dict()


def villages() -> tuple[dict, dict]:
    pres, pv = national()
    out: dict = {}
    ranked, names = [], []
    for county, code in COUNTY_CODE.items():
        base, rest, past = (call(SITE / "village" / f"{code}{x}.js") for x in ("", "-r", "-p"))
        parties = {y: [base["party"][i][0] for _, i in base["cand"]] if y == YEARS[-1] else [c[1] for c in past["cand"][y]] for y in YEARS}
        for tk, t in base["towns"].items():
            h, own = past["towns"][tk], out.setdefault(f"{county}/{tk}", [])
            cut = {i for x in h["cut"].values() for i in x}
            for i, name in enumerate(t["v"]):
                votes = [(rest["towns"][tk]["p"] if y == YEARS[-1] else h["y"][y])[i] for y in YEARS]
                q = h["pv"][i]
                if not all(votes) or not q:
                    own.append([name, "四次總統選舉的資料不齊"])
                    continue
                if any(len(v) > 6 and v[6] for v in votes):
                    own.append([name, "跟別的村里合併計票"])
                    continue
                err, gap, hit = [], [], ""
                for y, v in zip(YEARS, votes):
                    here, there = {p: v[j] / v[3] * 100 for j, p in enumerate(parties[y])}, pres[y]
                    err.append(sum(abs(here[p] - there[p]) for p in there) / 2)
                    gap.append(here[DPP] - here[KMT] - there[DPP] + there[KMT])
                    hit += "01"[max(here, key=here.get) == max(there, key=there.get)]
                here = {p: q[j] / q[3] * 100 for j, p in enumerate(parties[YEARS[-1]])}
                e = (sum(abs(here[p] - pv[p]) for p in here) + abs(sum(here.values()) - sum(pv[p] for p in here))) / 2
                own.append([name, *cents(err), *cents([e]), *cents(gap), hit, int(i in cut)])
                if i not in cut:
                    ranked.append((err, hit))
                    names.append(f"{county}/{tk}/{name}")
    e, h = np.array([x[0] for x in ranked]), np.array([[c == "1" for c in x[1]] for x in ranked])
    return out, halves(names, e[:, :2].mean(axis=1), e[:, 2:].mean(axis=1), h[:, :2].all(axis=1), h[:, 2:].all(axis=1))


def main() -> None:
    t = towns()
    v, t["split"]["v"] = villages()
    for name, var, x in (("data", "BELL", t), ("village", "BELL_V", v)):
        p = SITE / f"bellwether-{name}.js"
        p.write_text(f"window.{var}=" + json.dumps(x, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8", newline="\n")
        print(f"{p.name}：{p.stat().st_size // 1024} KB")
    print(f"村里 {sum(len(x) for x in v.values())}，可排行 {t['split']['v']['n']}")
    for k in "tv":
        print(json.dumps(t["split"][k], ensure_ascii=False))


if __name__ == "__main__":
    main()
