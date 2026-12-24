"""公投資料清理：每案 × 鄉鎮 → data/processed/ref_town.csv、ref_cases.csv。

規則同總統選舉：2010 合併前的台北縣→新北市、桃園縣→桃園市、台中／台南／高雄的縣與市併入現行同名市（鄉鎮邊界不變，可加總）；
舊台南市中區＋西區→中西區。縣市層級＝鄉鎮加總，並與 C 層級官方數字交叉檢查。
"""
import json

import pandas as pd

from paths import PROCESSED, RAW
from prepare_town import OLD_TO_NEW, RENAME, norm, town_key

REF = RAW / "ref"


def to_current(county: str) -> str:
    county = norm(county)
    county = RENAME.get(county, county)
    return OLD_TO_NEW.get(county, county)


def first(path):
    return next(iter(json.loads(path.read_text(encoding="utf-8")).values()))


def main() -> None:
    cases = json.loads((REF / "cases.json").read_text(encoding="utf-8"))
    town, official = [], []
    for c in cases:
        d = REF / f"{c['vote_date']}_{c['case_no']:02d}"
        names = {(r["prv_code"], r["city_code"]): norm(r["area_name"]) for r in first(d / "tickets_C_00_000.json")}
        for r in first(d / "tickets_C_00_000.json"):
            official.append({"date": c["vote_date"], "case": c["case_no"], "county": to_current(r["area_name"]), "agree": r["agree_ticket"], "disagree": r["disagree_ticket"]})
        for f in sorted(d.glob("tickets_D_*.json")):
            prv, city = f.stem.split("_")[2:4]
            county = to_current(names[(prv, city)])
            prof = {x["dept_code"]: x for x in first(d / f"profiles_D_{prv}_{city}.json")}
            for r in first(f):
                p = prof[r["dept_code"]]
                town.append({"date": c["vote_date"], "case": c["case_no"], "county": county, "town": norm(r["area_name"]), "tkey": town_key(county, r["area_name"]),
                             "agree": r["agree_ticket"], "disagree": r["disagree_ticket"], "electors": p["votable_population"], "ballots": p["vote_ticket"], "valid": p["valid_ticket"], "invalid": p["invalid_ticket"]})
    df = pd.DataFrame(town).groupby(["date", "case", "county", "tkey"], as_index=False).agg(
        town=("town", "first"), agree=("agree", "sum"), disagree=("disagree", "sum"), electors=("electors", "sum"), ballots=("ballots", "sum"), valid=("valid", "sum"), invalid=("invalid", "sum"))
    # 交叉檢查：鄉鎮加總 = C 層級官方
    off = pd.DataFrame(official).groupby(["date", "case", "county"], as_index=False)[["agree", "disagree"]].sum()
    agg = df.groupby(["date", "case", "county"], as_index=False)[["agree", "disagree"]].sum()
    j = agg.merge(off, on=["date", "case", "county"], suffixes=("", "_off"))
    bad = j[(j.agree != j.agree_off) | (j.disagree != j.disagree_off)]
    print("county-case rows", len(j), "mismatch", len(bad))
    assert len(bad) == 0, bad.head()
    df.to_csv(PROCESSED / "ref_town.csv", index=False, encoding="utf-8-sig")
    meta = pd.DataFrame([{"date": c["vote_date"], "case": c["case_no"], "type": c["case_type"], "result": c["vote_result"], "topic": c["topic"]} for c in cases])
    meta.to_csv(PROCESSED / "ref_cases.csv", index=False, encoding="utf-8-sig")
    nat = df.groupby(["date", "case"], as_index=False)[["agree", "disagree", "electors", "ballots"]].sum()
    nat["agree_pct"] = (nat.agree / (nat.agree + nat.disagree) * 100).round(2)
    nat["turnout"] = (nat.ballots / nat.electors * 100).round(2)
    nat["agree_of_electors"] = (nat.agree / nat.electors * 100).round(2)
    nat = nat.merge(meta[["date", "case", "result"]], on=["date", "case"])
    print(nat.to_string())
    print("鄉鎮單位數/案：", df.groupby(["date", "case"]).tkey.count().describe()[["min", "max"]].to_dict())


if __name__ == "__main__":
    main()
