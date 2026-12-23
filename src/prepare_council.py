"""議員資料清理：
  data/processed/council_town.csv   每個鄉鎮每屆各政黨的議員（區域）得票
  data/processed/council_seats.csv  每個縣市每屆各政黨當選席次（區域＋山地＋平地原住民）

規則同其他資料：縣市統一成「台」；台北縣→新北市、桃園縣→桃園市；台中／台南／高雄 2010 年縣市合併前，縣議會與市議會是不同的選舉，不併入。
鄉鎮得票只算區域議員（原住民議員是另一張選票）；同一鄉鎮若被切到多個選區，各選區得票加總。
"""
import json

import pandas as pd

from paths import PROCESSED, RAW
from prepare_town import MERGED_MAYOR, RENAME, county_names, norm, town_key

COUNCIL = RAW / "council"


def code_to_county(date: str) -> dict[str, str]:
    """縣市代碼 → 縣市名。同一個代碼在不同年代可能是不同縣市（02_000 在 2006 前是舊高雄市、2010 起是新北市），
    所以只看跟這場議員選舉相隔 1 年內的縣市長／總統選舉裡的名字（議員與縣市長同年選，縣市議員早 11 個月）。"""
    m: dict[str, set] = {}
    y = int(date[:4])
    for (_, d, pc), name in county_names().items():
        if abs(int(d[:4]) - y) <= 1:
            m.setdefault(pc, set()).add(name)
    return {pc: sorted(v)[0] for pc, v in m.items()}


def current(county: str, date: str):
    county = RENAME.get(norm(county), norm(county))
    if county in MERGED_MAYOR and date < "2010-01-01":
        return None
    if county in ("台中縣", "台南縣", "高雄縣"):
        return None  # 2010 前的縣議會
    return county


def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    town, seats = [], []
    for d in sorted(COUNCIL.glob("T[12]_*_T[123]")):
        subj, date, legis = d.name.split("_")
        c2n = code_to_county(date)
        for f in sorted(d.glob("A_*.json")):
            code = f.stem[2:]
            county = current(c2n.get(code, ""), date) if code in c2n else None
            if not county:
                continue
            rows = next(iter(json.loads(f.read_text(encoding="utf-8")).values()))
            for r in rows:
                if (r["is_victor"] or "").strip() in ("*", "!"):  # ! 婦女保障名額當選（2026 對得上計票網站的 ●）
                    seats.append({"date": date, "county": county, "legis": legis, "party": r["party_name"], "seats": 1})
        if legis != "T1":
            continue
        for f in sorted(d.glob("D_*.json")):
            code = f.stem[2:]
            county = current(c2n.get(code, ""), date) if code in c2n else None
            if not county:
                continue
            for rows in json.loads(f.read_text(encoding="utf-8")).values():
                for r in rows:
                    town.append({"date": date, "county": county, "town": r["area_name"], "tkey": town_key(county, r["area_name"]),
                                 "party": r["party_name"], "votes": r["ticket_num"]})
    t = pd.DataFrame(town).groupby(["date", "county", "tkey", "party"], as_index=False).agg(votes=("votes", "sum"), town=("town", "first"))
    s = pd.DataFrame(seats).groupby(["date", "county", "party"], as_index=False).seats.sum()
    return t, s


def main() -> None:
    t, s = load()
    t.to_csv(PROCESSED / "council_town.csv", index=False, encoding="utf-8-sig")
    s.to_csv(PROCESSED / "council_seats.csv", index=False, encoding="utf-8-sig")
    print("town rows", len(t), "seat rows", len(s))
    print(t.groupby("date").agg(counties=("county", "nunique"), towns=("tkey", "count")).to_string())
    for d in sorted(s.date.unique())[-2:]:
        last = s[s.date == d].groupby("party").seats.sum().sort_values(ascending=False)
        print(d, "全國席次（合計）:\n", last.head(8).to_string(), "\n總席次", last.sum())


if __name__ == "__main__":
    main()
