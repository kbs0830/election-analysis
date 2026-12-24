"""立委資料清理（1995–2024）：
  data/processed/leg_town.csv   區域立委：鄉鎮 × 政黨 的得票（同一鄉鎮被切進多個選區時加總）
  data/processed/leg_seats.csv  區域立委：縣市 × 政黨 的當選席次（A 層級當選標記 * 或 !）
  data/processed/leg_pv.csv     不分區政黨票（2008 起）：鄉鎮 × 政黨 的得票
  data/processed/leg_turnout.csv 投票率（不分區政黨票那張票的選舉概況，2008 起）

規則同總統／公投：立委是跨縣市的選區制，不受縣市合併影響，所以 2010 年前的台北縣→新北市、桃園縣→桃園市，台中／台南／高雄的舊縣與舊市加總併入現行同名市。
原住民立委（平地／山地）是全國單一選區的另一張選票，不收。
"""
import json

import pandas as pd

from cec_rows import district_rows, missing_town, rows_of
from paths import PROCESSED, RAW
from prepare_ref import to_current
from prepare_town import norm, town_key

L = RAW / "legislator"


def main() -> None:
    names = json.loads((L / "county_names.json").read_text(encoding="utf-8"))  # 各屆自己的縣市代碼→名稱
    town, seats, pv, turn, extra = [], [], [], [], []
    for d in sorted(L.glob("L1_*")):
        date = d.name[3:]
        c2n = names[d.name]
        for f in sorted(d.glob("tickets_D_*.json")):
            code = f.stem[len("tickets_D_"):]
            county = to_current(c2n[code])
            rd = rows_of(f)
            # 交叉檢查：鄉鎮層級加總要等於選區層級（A）加總；不等代表中選會該縣市的鄉鎮資料不完整，整個縣市不收；只漏一個鄉鎮的（2004 雲林縣、台東縣）先從 A 檔還原
            ra = rows_of(d / f"tickets_A_{code}.json")
            rd += missing_town(ra, rd)
            districts = district_rows(ra)
            a_sum = sum(r["ticket_num"] for r in districts)
            d_sum = sum(r["ticket_num"] for r in rd)
            if abs(a_sum - d_sum) > max(50, 0.002 * a_sum):
                print(f"鄉鎮層級略過 {date} {county}：鄉鎮加總 {d_sum:,} ≠ 選區加總 {a_sum:,}（中選會鄉鎮資料不完整），改用選區層級的縣市加總")
                for r in districts:
                    extra.append({"date": date, "county": county, "party": r["party_name"], "votes": r["ticket_num"]})
                continue
            for r in rd:
                town.append({"date": date, "county": county, "town": norm(r["area_name"]), "tkey": town_key(county, r["area_name"]), "party": r["party_name"], "votes": r["ticket_num"]})
        for f in sorted(d.glob("tickets_A_*.json")):
            code = f.stem[len("tickets_A_"):]
            county = to_current(c2n[code])
            won = {}
            for r in rows_of(f):  # 2004 年雲林、台東的 A 檔同一位候選人會重複出現（選區列＋鄉鎮列），用 cand_id 去重
                if (r["is_victor"] or "").strip() in ("*", "!"):
                    won[r["cand_id"]] = r["party_name"]
            seats += [{"date": date, "county": county, "party": pn, "seats": 1} for pn in won.values()]
    for d in sorted(L.glob("L4_*")):
        date = d.name[3:]
        c2n = names[d.name]
        for f in sorted(d.glob("tickets_D_*.json")):
            code = f.stem[len("tickets_D_"):]
            county = to_current(c2n[code])
            for r in rows_of(f):
                pv.append({"date": date, "county": county, "town": norm(r["area_name"]), "tkey": town_key(county, r["area_name"]), "party": r["party_name"], "votes": r["ticket_num"]})
            pf = d / f"profiles_D_{code}.json"
            for r in rows_of(pf):
                turn.append({"date": date, "county": county, "town": norm(r["area_name"]), "tkey": town_key(county, r["area_name"]), "electors": r["votable_population"], "ballots": r["vote_ticket"], "valid": r["valid_ticket"], "invalid": r["invalid_ticket"]})
    keys = ["date", "county", "tkey"]
    t = pd.DataFrame(town).groupby(keys + ["party"], as_index=False).agg(votes=("votes", "sum"), town=("town", "first"))
    s = pd.DataFrame(seats).groupby(["date", "county", "party"], as_index=False).seats.sum()
    p = pd.DataFrame(pv).groupby(keys + ["party"], as_index=False).agg(votes=("votes", "sum"), town=("town", "first"))
    u = pd.DataFrame(turn).groupby(keys, as_index=False).agg(electors=("electors", "sum"), ballots=("ballots", "sum"), valid=("valid", "sum"), invalid=("invalid", "sum"), town=("town", "first"))
    e = pd.DataFrame(extra, columns=["date", "county", "party", "votes"]).groupby(["date", "county", "party"], as_index=False).votes.sum()
    for name, df in [("leg_town", t), ("leg_seats", s), ("leg_pv", p), ("leg_turnout", u), ("leg_county_extra", e)]:
        df.to_csv(PROCESSED / f"{name}.csv", index=False, encoding="utf-8-sig")
    print("區域票 鄉鎮數／屆：", t.groupby("date").tkey.nunique().to_dict())
    print("區域立委席次合計：", s.groupby("date").seats.sum().to_dict())
    print("政黨票 鄉鎮數／屆：", p.groupby("date").tkey.nunique().to_dict())
    nat = p.groupby(["date", "party"]).votes.sum().reset_index()
    dates = sorted(nat.date.unique())
    for d in (dates[0], dates[-1]):  # 第一屆有兩票制的與最新一屆（跟中選會公布的政黨票比例對）
        x = nat[nat.date == d].sort_values("votes", ascending=False).head(4)
        tot = nat[nat.date == d].votes.sum()
        print(d, [(r.party, r.votes, round(r.votes / tot * 100, 2)) for r in x.itertuples()], "合計", tot)


if __name__ == "__main__":
    main()
