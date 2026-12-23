"""議員資料清理：
  data/processed/council_town.csv   每個鄉鎮每屆各政黨的議員（區域）得票
  data/processed/council_seats.csv  每個縣市每屆各政黨當選席次（區域＋山地＋平地原住民）

規則同其他資料：縣市統一成「台」；台北縣→新北市、桃園縣→桃園市；台中／台南／高雄 2010 年縣市合併前，縣議會與市議會是不同的選舉，不併入。
鄉鎮得票只算區域議員（原住民議員是另一張選票）；同一鄉鎮若被切到多個選區，各選區得票加總。
中選會有幾個縣市的鄉鎮檔（D）不完整，用選區檔（A）的加總交叉檢查（跟 prepare_legislator.py 同一條規則）：
  * 只缺一個鄉鎮（2005 雲林縣台西鄉、台東縣台東市）：從 A 檔還原，逐位候選人核對（見 cec_rows.py）
  * 缺候選人（2005 新竹市等、1998 桃園縣）：鄉鎮層級不收，縣市層級改用選區加總 → council_county_extra.csv
"""
import json

import pandas as pd

from cec_rows import district_rows, missing_town, rows_of
from paths import PROCESSED, RAW
from prepare_town import MERGED_MAYOR, RENAME, county_names, norm, town_key

COUNCIL = RAW / "council"


def code_to_county(date: str, subj: str) -> dict[str, str]:
    """縣市代碼 → 縣市名。有 fetch_council.py 存的該屆代碼表就用它，沒有才從鄰近的縣市長／總統選舉推：
    縣市代碼 → 縣市名。同一個代碼在不同年代可能是不同縣市（02_000 在 2006 前是舊高雄市、2010 起是新北市），
    所以只看跟這場議員選舉相隔 1 年內的縣市長／總統選舉裡的名字（議員與縣市長同年選，縣市議員早 11 個月）。"""
    f = COUNCIL / f"names_{subj}_{date}.json"
    if f.exists():
        return {pc: norm(n) for pc, n in json.loads(f.read_text(encoding="utf-8")).items()}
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


def load() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    town, seats, extra = [], [], []
    for d in sorted(COUNCIL.glob("T[12]_*_T[123]")):
        subj, date, legis = d.name.split("_")
        c2n = code_to_county(date, subj)
        for f in sorted(d.glob("A_*.json")):
            code = f.stem[2:]
            county = current(c2n.get(code, ""), date) if code in c2n else None
            if not county:
                continue
            won = {}
            for r in rows_of(f):  # 2005 年雲林、台東的 A 檔同一位候選人會重複出現，用 cand_id 去重
                if (r["is_victor"] or "").strip() in ("*", "!"):  # ! 婦女保障名額當選（2026 對得上計票網站的 ●）
                    won[r["cand_id"]] = r["party_name"]
            seats += [{"date": date, "county": county, "legis": legis, "party": p, "seats": 1} for p in won.values()]
        if legis != "T1":
            continue
        for f in sorted(d.glob("D_*.json")):
            code = f.stem[2:]
            county = current(c2n.get(code, ""), date) if code in c2n else None
            if not county:
                continue
            rd, ra = rows_of(f), rows_of(d / f"A_{code}.json")
            districts = district_rows(ra)
            rd += missing_town(ra, rd)
            a_sum, d_sum = (sum(r["ticket_num"] for r in x) for x in (districts, rd))
            if abs(a_sum - d_sum) > max(50, 0.002 * a_sum):
                print(f"鄉鎮層級略過 {date} {county}：鄉鎮加總 {d_sum:,} ≠ 選區加總 {a_sum:,}（中選會鄉鎮資料不完整），改用選區加總")
                extra += [{"date": date, "county": county, "party": r["party_name"], "votes": r["ticket_num"]} for r in districts]
                continue
            town += [{"date": date, "county": county, "town": r["area_name"], "tkey": town_key(county, r["area_name"]),
                      "party": r["party_name"], "votes": r["ticket_num"]} for r in rd]
    t = pd.DataFrame(town).groupby(["date", "county", "tkey", "party"], as_index=False).agg(votes=("votes", "sum"), town=("town", "first"))
    s = pd.DataFrame(seats).groupby(["date", "county", "party"], as_index=False).seats.sum()
    e = pd.DataFrame(extra).groupby(["date", "county", "party"], as_index=False).votes.sum()
    return t, s, e


def main() -> None:
    t, s, e = load()
    e.to_csv(PROCESSED / "council_county_extra.csv", index=False, encoding="utf-8-sig")
    t.to_csv(PROCESSED / "council_town.csv", index=False, encoding="utf-8-sig")
    s.to_csv(PROCESSED / "council_seats.csv", index=False, encoding="utf-8-sig")
    print("town rows", len(t), "seat rows", len(s))
    print(t.groupby("date").agg(counties=("county", "nunique"), towns=("tkey", "count")).to_string())
    for d in sorted(s.date.unique())[-2:]:
        last = s[s.date == d].groupby("party").seats.sum().sort_values(ascending=False)
        print(d, "全國席次（合計）:\n", last.head(8).to_string(), "\n總席次", last.sum())


if __name__ == "__main__":
    main()
