"""村里長資料清理：每個鄉鎮每屆一列（村里數、候選人數、女性當選、無競爭里數、各政黨當選里長數、選舉人數與投票數）
→ data/processed/village_town.csv、village_party.csv

規則同其他資料：縣市統一成「台」；台北縣→新北市、桃園縣→桃園市；台中／台南／高雄的舊縣、舊市不併入。
2010 年有兩次（2010-06 縣市、2010-11 五都），同一縣市同一輪只保留日期最晚的那次。
「無競爭」＝該村里只有 1 位候選人。
同票：官方檔在同票的候選人標「?」，沒有註記抽籤後誰當選。每一屆都不計入「村里數」，另記在 pending 欄
（2018 年 10 個、2022 年 8 個、2026 年 9 個；官方概況檔的當選人數 elected_num 同樣不含它們，load 會檢查）。
"""
import json

import pandas as pd

from paths import PROCESSED, RAW
from prepare_council import current
from prepare_town import county_names, norm, town_key

V = RAW / "village"


def first(path):
    return next(iter(json.loads(path.read_text(encoding="utf-8")).values()))


def code_to_county(date: str) -> dict[str, str]:
    """縣市代碼 → 縣市名。同一個代碼在不同年代可能是不同縣市（02_000 在 2006 前是舊高雄市、2010 起是新北市），
    所以只看相隔 1 年內的縣市長／總統選舉裡的名字。"""
    m: dict[str, set] = {}
    y = int(date[:4])
    for (_, d, pc), name in county_names().items():
        if abs(int(d[:4]) - y) <= 1:
            m.setdefault(pc, set()).add(name)
    return {pc: sorted(v)[0] for pc, v in m.items()}


def load() -> tuple[pd.DataFrame, pd.DataFrame]:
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
                town = norm(p.get("area_name", dept))
                tied = set(g[g.is_victor.fillna("").str.strip() == "?"].li_code)
                g = g[~g.li_code.isin(tied)]
                villages = g.groupby("li_code")
                n_c = villages.size()
                w = g[g.win]
                assert "elected_num" not in p or p["elected_num"] == len(w), f"{date} {county}{town}：當選人數跟官方概況檔不一致"
                stats.append({"date": date, "county": county, "town": town, "tkey": town_key(county, town), "villages": len(n_c), "cands": len(g),
                              "unopposed": int((n_c == 1).sum()), "female": int((w.cand_sex == "2").sum()), "winners": len(w), "pending": len(tied),
                              "electors": p.get("votable_population"), "ballots": p.get("vote_ticket")})
                for pn, k in w.groupby("party_name").size().items():
                    party.append({"date": date, "county": county, "town": town, "tkey": town_key(county, town), "party": pn, "winners": int(k)})
    return pd.DataFrame(stats), pd.DataFrame(party)


def main() -> None:
    stats, party = load()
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
