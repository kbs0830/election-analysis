"""區域立委 73 席在縣市之間怎麼分 → site/drift-data.js（人口與席次頁用）。

算法是中選會公告的「第七屆立法委員應選名額分配方式」（第 10 屆也照用），條文只寫依人口比例、每縣市至少 1 席、扣除原住民人口：
  1. 人口基數＝全國人口 ÷ 73，取整數；不到基數的縣市各 1 席。
  2. 剩下的席次與人口重算基數（取整數），人口 ÷ 基數的整數就是席次，剩餘名額依餘數大小補。
基準日是立委任期屆滿前二年二個月的月底（選罷法第 37 條），也就是 11 月底。
"""
import csv
import json
import re

import numpy as np
import pandas as pd

from build_causal import AGE, SUB
from paths import PROCESSED, RAW, ROOT
from prepare_town import town_key

SEATS = 73
D = RAW / "demographics"
OUT = ROOT / "site" / "drift-data.js"
YEARS = range(2017, 2027)


def allot(pop: dict[str, int], seats: int = SEATS) -> dict:
    """→ {seats: {縣市: 席}, base: (第一次, 第二次基數), rest: {縣市: 餘數}, extra: 靠餘數多 1 席的縣市（依餘數大小）}"""
    b1 = sum(pop.values()) // seats
    out = {c: 1 for c, n in pop.items() if n < b1}
    big = {c: n for c, n in pop.items() if c not in out}
    left = seats - len(out)
    b2 = sum(big.values()) // left
    out |= {c: n // b2 for c, n in big.items()}
    rest = {c: n % b2 for c, n in big.items()}
    order = sorted(big, key=lambda c: -rest[c])
    k = seats - sum(out.values())
    for c in order[:k]:
        out[c] += 1
    if min(out.values()) < 1 or sum(out.values()) != seats:  # 憲法增修條文：每縣市至少 1 席；算法沒寫這種情形，不自己補
        raise SystemExit(f"算出來有縣市 0 席或總數不對：{out}")
    return {"seats": out, "base": (b1, b2), "rest": rest, "extra": order[:k], "next": order[k] if k < len(order) else None}


def people(year: int) -> dict[str, int]:
    """該年 11 月底各縣市的非原住民人口。"""
    out: dict[str, int] = {}
    with open(D / f"indigenous_{year - 1911}11.csv", encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            r = {k.strip().replace("\u3000", ""): v for k, v in r.items() if k}
            if not (r.get("statistic_yyymm") or r.get("統計年月") or "").strip().isdigit():
                continue  # 第二列是中文欄名
            c = (r.get("site_id") or r["區域別"]).strip()[:3].replace("臺", "台")
            a = ("naborigine_total_m", "naborigine_total_f") if "site_id" in r else ("非原住民人口數_男", "非原住民人口數_女")
            out[c] = out.get(c, 0) + sum(int(r[k]) for k in a)
    if len(out) != 22:
        raise SystemExit(f"{year} 有 {len(out)} 個縣市：{list(out)}")
    return out


AGO, AHEAD, DRAWS = 3, 3, 5000  # 用前 3 年的趨勢往後推 3 年，剛好推到 2029 年 11 月底
ISLES = ("連江縣", "金門縣", "澎湖縣")  # 人口少、變動大，但一定是 1 席；回測誤差不拿來套在別的縣市
WAYS = {"trend": 1.0, "half": .5, "same": 0.0}  # 前 3 年的變化照舊、減半、每個縣市占比不變


def ahead(now: np.ndarray, before: np.ndarray, how: float) -> np.ndarray:
    """往後推 AHEAD 年。how＝縣市占全國比例的變化要延續幾成；全國總數不影響誰多誰少，照前 3 年的速度。"""
    s, b = now / now.sum(), before / before.sum()
    p = s * (s / b) ** (how * AHEAD / AGO)
    return p / p.sum() * now.sum() * (now.sum() / before.sum()) ** (AHEAD / AGO)


BACK = 1200  # 往回找幾人：基數大約每 60–70 人跳一次，這樣至少回頭看 15 次


def edge(pop: dict[str, int], c: str, step: int) -> int | None:
    """別的縣市都不變，c 要多（step=1）或少（step=-1）幾人，席次才會變；人口減到一半或加到兩倍還沒變就是 None。

    回傳最早會變的人數。基數取整數，人口每多幾十人基數就跳 1，門檻附近會「變了、又變回來、再變」，所以二分搜尋之後還要往回一個一個找。"""
    s0, lo, hi = allot(pop)["seats"][c], 0, pop[c] if step > 0 else pop[c] // 2
    moved = lambda k: (allot(pop | {c: pop[c] + step * k})["seats"][c] - s0) * step > 0  # noqa: E731
    if not moved(hi):
        return None
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (lo, mid) if moved(mid) else (mid, hi)
    while early := next((k for k in range(max(1, hi - BACK), hi) if moved(k)), None):
        hi = early
    return hi


def table(pop: dict[str, int]) -> dict:
    r = allot(pop)
    t, best = sum(pop.values()), r["seats"]
    per = {c: pop[c] / best[c] for c in pop}
    return {"base": r["base"], "extra": r["extra"], "pop": pop, "seats": best, "more": {c: edge(pop, c, 1) for c in pop}, "less": {c: edge(pop, c, -1) if best[c] > 1 else None for c in pop},
            "gap": round(max(per.values()) / min(per.values()), 1), "off": round(sum(abs(pop[c] / t - best[c] / SEATS) for c in pop) / 2 * 100, 2)}


def forecast(P: dict[int, dict[str, int]]) -> dict:
    C = list(P[2026])
    X = {y: np.array([P[y][c] for c in C], float) for y in P}
    seat = lambda v: np.array([allot(dict(zip(C, (int(round(n)) for n in v))))["seats"][c] for c in C])  # noqa: E731
    back, rng, out = {}, np.random.default_rng(20261229), {}
    for w, how in WAYS.items():
        tests, err = [], []
        for y in range(2017 + AGO, 2026 - AHEAD + 1):
            p, a = ahead(X[y], X[y - AGO], how), X[y + AHEAD]
            e = np.log(a / a.sum()) - np.log(p / p.sum())
            err += [v for v, c in zip(e, C) if c not in ISLES]
            sp, sa = seat(p), seat(a)
            tests.append([y, y + AHEAD, round(float(np.mean(np.abs(p / a - 1)) * 100), 2), int(np.abs(sp - sa).sum() // 2), [c for c, i, j in zip(C, sp, sa) if i != j]])
        back[w] = tests
        p = ahead(X[2026], X[2026 - AGO], how)
        got = np.array([seat(p * np.exp(rng.choice(err, len(C)))) for _ in range(DRAWS)])
        out[w] = {**table({c: int(round(n)) for c, n in zip(C, p)}), "odds": {c: {int(k): round(float((got[:, j] == k).mean()) * 100) for k in np.unique(got[:, j]) if (got[:, j] == k).mean() >= .005} for j, c in enumerate(C)}}
    return {"to": out, "back": back}


def towns() -> list:
    """368 個鄉鎮市區 2015 → 2023 年底：[縣市, 鄉鎮, 人口×2, 20–39 歲×2, 65 歲以上×2, 投票率 2016、2024, 民進黨、國民黨總統得票率 2016、2024]"""
    age = []
    for name in ("age_10412.csv", "age_11212.csv"):
        d = pd.read_csv(D / name, dtype=str, encoding="utf-8-sig")
        d.columns = [re.sub(r"\s", "", c) for c in d.columns]
        d = d[d.iloc[:, 0].str.strip().str.isdigit()]
        cols = {c: int(m[1] or m[2]) for c in d.columns if (m := AGE.match(c))}
        n = d[list(cols)].apply(pd.to_numeric)
        where = d["site_id" if "site_id" in d else "區域別"].str.replace(r"\s", "", regex=True).str.replace("臺", "台")
        key = [(w[:3], town_key(w[:3], SUB.sub(r"\1", w[3:].removesuffix("區")) + ("區" if w.endswith("區") else ""))) for w in where]
        g = pd.DataFrame({"pop": n.sum(axis=1), "young": n[[c for c, a in cols.items() if 20 <= a < 40]].sum(axis=1), "old": n[[c for c, a in cols.items() if a >= 65]].sum(axis=1)})
        age.append(g.groupby(pd.MultiIndex.from_tuples(key)).sum())
    if set(age[0].index) != set(age[1].index) or len(age[0]) != 368:
        raise SystemExit(f"兩年的鄉鎮對不上：{len(age[0])}、{len(age[1])}，{sorted(set(age[0].index) ^ set(age[1].index))[:6]}")
    t = pd.read_csv(PROCESSED / "town_turnout.csv", encoding="utf-8-sig")
    v = pd.read_csv(PROCESSED / "town_votes.csv", encoding="utf-8-sig")
    t, v = t[t.dataset == "P"], v[v.dataset == "P"]
    out, days = [], {y: next(d for d in t.date.unique() if d.startswith(str(y))) for y in (2016, 2024)}
    turn = {(r.date, r.county, r.tkey): (r.turnout, r.valid, r.town) for r in t.itertuples()}
    share = v.groupby(["date", "county", "tkey", "party"]).votes.sum().to_dict()
    for k in age[0].index:
        a = [turn[days[y], *k] for y in (2016, 2024)]
        s = [round(share[days[y], *k, p] / x[1] * 100, 1) for p in ("民主進步黨", "中國國民黨") for y, x in zip((2016, 2024), a)]
        out.append([k[0], a[1][2], *(int(g.at[k, c]) for c in ("pop", "young", "old") for g in age), a[0][0], a[1][0], *s])
    return out


def groups(T: list) -> list:
    """人口成長最快、最慢的各 20 個鄉鎮市區和其他：人口變化、投票率變化、兩黨得票率變化的中位數。"""
    T = sorted(T, key=lambda r: r[2] / r[3])
    med = lambda L, f: round(float(np.median([f(r) for r in L])), 1)  # noqa: E731
    return [[n, len(L), med(L, lambda r: (r[3] / r[2] - 1) * 100), med(L, lambda r: (r[5] / r[4] - 1) * 100), med(L, lambda r: (r[7] / r[6] - 1) * 100), *(med(L, lambda r, i=i: r[i + 1] - r[i]) for i in (8, 10, 12))] for n, L in (("up", T[:20]), ("mid", T[20:-20]), ("down", T[-20:]))]


def current() -> dict[str, int]:
    """現行席次：2024 年實際選出的區域立委，每縣市幾席。"""
    n: dict[str, int] = {}
    for r in csv.DictReader(open(PROCESSED / "leg_cands.csv", encoding="utf-8-sig")):
        if r["投票日"].startswith("2024") and r["當選"] == "是":
            n[r["縣市"]] = n.get(r["縣市"], 0) + 1
    return n


def main() -> None:
    P = {y: people(y) for y in YEARS}
    now = current()
    if allot(P[2017])["seats"] != now or sum(now.values()) != SEATS:  # Phase 0：對不上就不產生任何東西
        raise SystemExit("2017 年 11 月底的人口算不出現行 73 席")
    T = towns()
    t26, per = sum(P[2026].values()), {c: P[2026][c] / now[c] for c in now}
    data = {"now": now, "order": sorted(now, key=lambda c: -P[2026][c]), "years": {y: table(p) for y, p in P.items()}, **forecast(P), "stale": {"gap": round(max(per.values()) / min(per.values()), 1), "off": round(sum(abs(P[2026][c] / t26 - now[c] / SEATS) for c in now) / 2 * 100, 2)}, "towns": T, "groups": groups(T)}
    OUT.write_text("window.DRIFT=" + json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + ";\n", encoding="utf-8", newline="\n")
    with open(PROCESSED / "seat_apportionment.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["基準日", "縣市", "非原住民人口", "席次", "現行席次", "每席人口", "再多幾人多一席", "再少幾人少一席"])
        for y, r in data["years"].items():
            for c in data["order"]:
                w.writerow([f"{y}-11-30", c, r["pop"][c], r["seats"][c], now[c], round(r["pop"][c] / r["seats"][c]), r["more"][c], r["less"][c]])
    print(OUT.name, OUT.stat().st_size // 1024, "KB")
    for k in ("back", "stale", "groups"):
        print(k, json.dumps(data[k], ensure_ascii=False))
    for w, r in {"2017": data["years"][2017], "2026": data["years"][2026], **data["to"]}.items():
        print(w, r["base"], "比值", r["gap"], "失衡", r["off"], {c: r["seats"][c] - now[c] for c in now if r["seats"][c] != now[c]}, {c: o for c, o in r.get("odds", {}).items() if max(o.values()) < 98})
    print({c: (data["years"][2026]["more"][c], data["years"][2026]["less"][c]) for c in ("台北市", "嘉義縣", "新竹市", "新北市", "台中市")})


if __name__ == "__main__":
    main()
