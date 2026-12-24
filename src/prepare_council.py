"""議員資料清理：
  data/processed/council_town.csv   每個鄉鎮每屆各政黨的議員（區域）得票
  data/processed/council_seats.csv  每個縣市每屆各政黨當選席次（區域＋山地＋平地原住民）

規則同其他資料：縣市統一成「台」；台北縣→新北市、桃園縣→桃園市；台中／台南／高雄 2010 年縣市合併前，縣議會與市議會是不同的選舉，不併入。
鄉鎮得票只算區域議員（原住民議員是另一張選票）；同一鄉鎮若被切到多個選區，各選區得票加總。
中選會有幾個縣市的鄉鎮檔（D）不完整，用選區檔（A）的加總交叉檢查（跟 prepare_legislator.py 同一條規則）：
  * 只缺一個鄉鎮（2005 雲林縣台西鄉、台東縣台東市）：從 A 檔還原，逐位候選人核對（見 cec_rows.py）
  * 缺候選人（2005 新竹市等、1998 桃園縣）：鄉鎮層級不收，縣市層級改用選區加總 → council_county_extra.csv
"""

import pandas as pd

from cec_rows import by_votes, district_rows, missing_town, rows_of, top_by_district
from paths import PROCESSED, RAW
from prepare_town import MERGED_MAYOR, RENAME, norm, town_key

COUNCIL = RAW / "council"


def official(subj: str, date: str, legis: str) -> tuple[dict[str, str], dict[str, int]]:
    """這一場選舉自己的（代碼 → 縣市名、代碼 → 官方當選人數）。代碼不能跨屆、也不能跨區域／平地／山地共用。"""
    rows = rows_of(COUNCIL / f"official_{subj}_{date}_{legis}.json")
    return {f"{r['prv_code']}_{r['city_code']}": norm(r["area_name"]) for r in rows}, {f"{r['prv_code']}_{r['city_code']}": r["elected_num"] for r in rows}


# 查過原因、跟官方縣市概況不同的席次：(投票日, 選舉別, 代碼) → 這裡算得出的席次
KNOWN_SEATS = {
    ("1998-01-24", "T1", "10_004"): 31,  # 新竹縣：概況寫 32 席，但九個選區加起來 31 席、當選註記也是 31 席
    ("2005-12-03", "T3", "10_013"): 7,  # 屏東縣山地：官方 8 席；第 16 選區（1 人參選、1 人當選）的候選人不在得票檔裡，政黨不明，不列入
}


def winners(subj: str, date: str, legis: str, names: dict[str, str], elected: dict[str, int]) -> list[tuple[str, str]]:
    """這一場的當選人 [(縣市, 政黨)]。席次跟官方當選人數不一致就停。"""
    groups: dict[str, dict] = {c: {} for c in names}
    for r in rows_of(COUNCIL / f"cands_{subj}_{date}_{legis}.json"):
        if (r["is_victor"] or "").strip() in ("*", "!"):  # ! 婦女保障名額當選
            groups[f"{r['prv_code']}_{r['city_code']}"][r["cand_id"]] = r["party_name"]  # 2005 雲林、台東同一人會重複出現
    out, bad = [], []
    for code, won in groups.items():
        county = current(names[code], date)
        if not county:
            continue
        parties = list(won.values())
        if by_votes(date, legis, code):
            parties = [r["party_name"] for r in top_by_district(rows_of(COUNCIL / f"{subj}_{date}_{legis}" / f"A_{code}.json"),
                                                               rows_of(COUNCIL / f"official_{subj}_{date}_{legis}_A_{code}.json"))]
        want = KNOWN_SEATS.get((date, legis, code), elected[code])
        if len(parties) != want:
            bad.append(f"{names[code]} 算出 {len(parties)} 席、官方 {want} 席")
        out += [(county, p) for p in parties]
    if bad:
        raise SystemExit(f"{subj} {date} {legis} 席次跟官方當選人數不一致：" + "；".join(bad))
    return out


def current(county: str, date: str):
    county = RENAME.get(norm(county), norm(county))
    if county in MERGED_MAYOR and date < "2010-01-01":
        return None
    if county in ("台中縣", "台南縣", "高雄縣"):
        return None  # 2010 前的縣議會
    return county


def load() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    town, seats, extra = [], [], []
    for f in sorted(COUNCIL.glob("cands_*.json")):
        _, subj, date, legis = f.stem.split("_")
        seats += [{"date": date, "county": c, "legis": legis, "party": p, "seats": 1} for c, p in winners(subj, date, legis, *official(subj, date, legis))]
    for d in sorted(COUNCIL.glob("T[12]_*_T1")):
        subj, date, _ = d.name.split("_")
        c2n = official(subj, date, "T1")[0]
        for c in c2n:
            if not (d / f"A_{c}.json").exists():
                raise SystemExit(f"{d.name} 缺 {c2n[c]} 的檔案，先跑 fetch_council.py")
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
            town += [{"date": date, "county": county, "town": norm(r["area_name"]), "tkey": town_key(county, r["area_name"]),
                      "party": r["party_name"], "votes": r["ticket_num"]} for r in rd]
    t = pd.DataFrame(town).groupby(["date", "county", "tkey", "party"], as_index=False).agg(votes=("votes", "sum"), town=("town", "first"))
    s = pd.DataFrame(seats).groupby(["date", "county", "party"], as_index=False).seats.sum()
    e = pd.DataFrame(extra, columns=["date", "county", "party", "votes"]).groupby(["date", "county", "party"], as_index=False).votes.sum()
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
