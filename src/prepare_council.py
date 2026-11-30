"""議員資料清理：
  data/processed/council_town.csv   每個鄉鎮每屆各政黨的議員（區域）得票
  data/processed/council_seats.csv  每個縣市每屆各政黨當選席次（區域＋山地＋平地原住民）

規則同其他資料：縣市統一成「台」；台北縣→新北市、桃園縣→桃園市；台中／台南／高雄 2010 年縣市合併前，縣議會與市議會是不同的選舉，不併入。
鄉鎮得票只算區域議員（原住民議員是另一張選票）；同一鄉鎮若被切到多個選區，各選區得票加總。
"""
import io
import json
import re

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
                if (r["is_victor"] or "").strip() in ("*", "!"):  # ! 同票抽籤當選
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


def load_2026() -> tuple[pd.DataFrame, pd.DataFrame]:
    """2026：計票網站 HTML。選區頁（A）算席次（註記 ◎ ＝當選），鄉鎮頁（D，只有區域議員）算各政黨得票。"""
    base = COUNCIL / "2026"
    town, seats, marks = [], [], set()
    for j in json.loads((base / "targets.json").read_text(encoding="utf-8")):
        county = current(j["county"], "2026-11-28")
        html = (base / f"{j['kind']}_{j['pre']}_{j['url']}.html").read_text(encoding="utf-8")
        tb = pd.read_html(io.StringIO(html))[0]
        tb = tb.rename(columns={"推薦之政黨": "party", "得票數": "votes", "註記": "mark"})
        if j["kind"] == "A":
            marks |= set(tb.mark.dropna().unique())
            done, total = re.search(r"已送投票所數/總投票所數:\s*(\d+)/(\d+)", html.replace("&nbsp;", " ")).groups()
            assert done == total, f"{j['county']} 第{j['area']}選區 還沒開完票 {done}/{total}"
            for p in tb[tb.mark.isin(["◎", "●"])].party:  # ◎ 當選、● 婦女保障當選；「-」排擠、「＜」未達最低票數都不是當選
                seats.append({"date": "2026-11-28", "county": county, "legis": j["pre"], "party": p, "seats": 1})
        else:
            tn = j["town"]
            for p, v in tb.groupby("party").votes.sum().items():
                town.append({"date": "2026-11-28", "county": county, "town": tn, "tkey": town_key(county, tn), "party": p, "votes": int(v)})
    print("2026 當選註記符號：", marks)
    t = pd.DataFrame(town).groupby(["date", "county", "tkey", "party"], as_index=False).agg(votes=("votes", "sum"), town=("town", "first"))
    return t, pd.DataFrame(seats).groupby(["date", "county", "party"], as_index=False).seats.sum()


def main() -> None:
    t, s = load()
    t2, s2 = load_2026()
    t, s = pd.concat([t, t2], ignore_index=True), pd.concat([s, s2], ignore_index=True)
    t.to_csv(PROCESSED / "council_town.csv", index=False, encoding="utf-8-sig")
    s.to_csv(PROCESSED / "council_seats.csv", index=False, encoding="utf-8-sig")
    print("town rows", len(t), "seat rows", len(s))
    print(t.groupby("date").agg(counties=("county", "nunique"), towns=("tkey", "count")).to_string())
    last = s[s.date == "2022-11-26"].groupby("party").seats.sum().sort_values(ascending=False)
    print("2022 全國席次（合計）:\n", last.head(8).to_string(), "\n總席次", last.sum())


if __name__ == "__main__":
    main()
