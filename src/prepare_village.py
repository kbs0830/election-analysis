"""村里長資料清理：每個鄉鎮每屆一列（村里數、候選人數、女性當選、無競爭里數、各政黨當選里長數、選舉人數與投票數）
→ data/processed/village_town.csv、village_party.csv

規則同其他資料：縣市統一成「台」；台北縣→新北市、桃園縣→桃園市；台中／台南／高雄的舊縣、舊市不併入。
2010 年有兩次（2010-06 縣市、2010-11 五都），同一縣市同一輪只保留日期最晚的那次。
「無競爭」＝該村里只有 1 位候選人。2026 沒有各村里的選舉人數，投票率留空。
"""
import json

import pandas as pd

from paths import PROCESSED, RAW
from prepare_council import code_to_county, current
from prepare_town import town_key

V = RAW / "village"


def first(path):
    return next(iter(json.loads(path.read_text(encoding="utf-8")).values()))


def load_hist() -> tuple[pd.DataFrame, pd.DataFrame]:
    stats, party = [], []
    for d in sorted(V.glob("hist_*")):
        date = d.name[5:]
        c2n = code_to_county(date)
        for f in sorted(d.glob("tickets_*.json")):
            code = f.stem[len("tickets_"):]
            county = current(c2n[code], date) if code in c2n else None
            if not county:
                continue
            pf = d / f"profiles_{code}.json"
            prof = {r["dept_code"]: r for r in first(pf)} if pf.exists() else {}
            raw = json.loads(f.read_text(encoding="utf-8"))
            rows = [r for rs in raw.values() for r in rs]
            df = pd.DataFrame(rows)
            df["win"] = df.is_victor.fillna("").str.strip().isin(["*", "!"])
            for dept, g in df.groupby("dept_code"):
                p = prof.get(dept, {})
                town = p.get("area_name", dept)
                villages = g.groupby("li_code")
                n_c = villages.size()
                w = g[g.win]
                stats.append({"date": date, "county": county, "town": town, "tkey": town_key(county, town), "villages": len(n_c), "cands": len(g),
                              "unopposed": int((n_c == 1).sum()), "female": int((w.cand_sex == "2").sum()), "winners": len(w), "pending": 0,
                              "electors": p.get("votable_population"), "ballots": p.get("vote_ticket")})
                for pn, k in w.groupby("party_name").size().items():
                    party.append({"date": date, "county": county, "town": town, "tkey": town_key(county, town), "party": pn, "winners": int(k)})
    return pd.DataFrame(stats), pd.DataFrame(party)


def load_2026() -> tuple[pd.DataFrame, pd.DataFrame]:
    """2026：每個村里一頁。尚未決定的村里（同票待抽籤、或投開票所尚未送完）不計入「村里數」，另記在 pending 欄。"""
    data = json.loads((V / "2026.json").read_text(encoding="utf-8"))
    assert not [r for r in data if "error" in r], "有頁面抓取失敗"
    stats, party = {}, {}
    for r in data:
        county = current(r["county"], "2026-11-28")
        s = stats.setdefault((county, r["town"]), {"date": "2026-11-28", "county": county, "town": r["town"], "tkey": town_key(county, r["town"]), "villages": 0, "cands": 0,
                                                   "unopposed": 0, "female": 0, "winners": 0, "pending": 0, "electors": None, "ballots": None})
        if r["done"] != r["stations"] or len(r["winners"]) != 1:
            s["pending"] += 1  # 同票待抽籤，或還沒開完票
            continue
        w = r["winners"][0]
        s["villages"] += 1
        s["cands"] += r["n_cand"]
        s["unopposed"] += int(r["n_cand"] == 1)
        s["female"] += int(w["sex"] == "女")
        s["winners"] += 1
        party[(county, r["town"], w["party"])] = party.get((county, r["town"], w["party"]), 0) + 1
    ps = [{"date": "2026-11-28", "county": c, "town": t, "tkey": town_key(c, t), "party": p, "winners": n} for (c, t, p), n in party.items()]
    return pd.DataFrame(stats.values()), pd.DataFrame(ps)


def main() -> None:
    s1, p1 = load_hist()
    s2, p2 = load_2026()
    stats, party = pd.concat([s1, s2], ignore_index=True), pd.concat([p1, p2], ignore_index=True)
    # 同一縣市同一輪（2010-06 與 2010-11）只留最晚的一次
    stats["cyc"] = stats.date.str[:4].map(lambda y: "2009/10" if y == "2010" else y)
    keep = stats.groupby(["cyc", "county"]).date.transform("max") == stats.date
    stats = stats[keep].drop(columns="cyc")
    party = party.merge(stats[["date", "county", "tkey"]].drop_duplicates(), on=["date", "county", "tkey"])
    stats.to_csv(PROCESSED / "village_town.csv", index=False, encoding="utf-8-sig")
    party.to_csv(PROCESSED / "village_party.csv", index=False, encoding="utf-8-sig")
    print(stats.groupby("date").agg(counties=("county", "nunique"), towns=("tkey", "count"), villages=("villages", "sum"), female=("female", "sum"), unopposed=("unopposed", "sum"), pending=("pending", "sum")).to_string())
    for d in ("2022-11-26", "2026-11-28"):
        print(d, party[party.date == d].groupby("party").winners.sum().sort_values(ascending=False).head(6).to_dict())


if __name__ == "__main__":
    main()
