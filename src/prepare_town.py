"""把鄉鎮層級原始資料（縣市長／總統）清理成一張長表：data/processed/town_votes.csv 與 town_turnout.csv。

規則：
  * 縣市名統一成「台」；台北縣→新北市、桃園縣→桃園市；2010 合併前的台中／台南／高雄（縣與市）→ 現行同名市
    （總統選舉：合併區域的鄉鎮邊界不變，可以直接併入；縣市長選舉：合併前兩邊是不同的選舉，不併入，與 analysis.py 一致）
  * 鄉鎮用「去掉區鄉鎮市後的名字」配對地圖（鄉→鎮→區 改名也配得到）；舊台南市「中區＋西區」→ 現行「中西區」
  * 總統：只留正總統候選人那一列（is_vice != Y）；縣市長 2026 由計票網站 HTML 表格解析
"""
import io
import json
import re

import pandas as pd

from geo import base_name
from paths import PROCESSED, RAW

TOWN = RAW / "town"
RENAME = {"台北縣": "新北市", "桃園縣": "桃園市"}
OLD_TO_NEW = {"台中縣": "台中市", "台南縣": "台南市", "高雄縣": "高雄市"}  # 只用於總統
MERGED_MAYOR = {"台中市", "台南市", "高雄市"}  # 縣市長 2010 前不併入
CURRENT = None  # 現行 22 縣市（由 2026 資料決定）


def norm(s: str) -> str:
    return s.replace("臺", "台")


def county_names() -> dict[tuple[str, str, str], str]:
    """(代碼, 日期, prv_city) → 縣市名，來自各選舉的 C 層級資料。"""
    out = {}
    def add(code, date, rows):
        for r in rows:
            out[(code, date, f"{r['prv_code']}_{r['city_code']}")] = norm(r["area_name"])
    for f in (RAW / "history").glob("C[12]_*.json"):
        code, date = f.stem.split("_")
        add(code, date, next(iter(json.loads(f.read_text(encoding="utf-8")).values())))
    add("C2", "2022-12-18", next(iter(json.loads((RAW / "mayor_chiayi_redo_2022.json").read_text(encoding="utf-8")).values())))
    for f in (RAW / "more").glob("P0_tickets_*.json"):
        add("P0", f.stem.split("_")[2], next(iter(json.loads(f.read_text(encoding="utf-8")).values())))
    return out


def to_current(county: str, code: str) -> str | None:
    county = RENAME.get(county, county)
    if county in OLD_TO_NEW:
        return OLD_TO_NEW[county] if code == "P0" else None
    return county


def town_key(county: str, name: str) -> str:
    b = base_name(name)
    if county == "台南市" and b in ("中", "西"):  # 舊台南市中區、西區 2010 併為中西區
        return "中西"
    return b


def load_old() -> tuple[pd.DataFrame, pd.DataFrame]:
    cn = county_names()
    votes, turn = [], []
    for d in sorted(TOWN.glob("*_*")):
        if d.name.startswith("M_2026"):
            continue
        code, date = d.name.split("_", 1)
        for f in sorted(d.glob("tickets_*.json")):
            pc = f.stem.split("_", 1)[1]
            raw_county = cn.get((code, date, pc))
            if raw_county is None:
                continue
            county = to_current(raw_county, code)
            if county is None or (code != "P0" and county in MERGED_MAYOR and date < "2010-01-01"):
                continue
            rows = next(iter(json.loads(f.read_text(encoding="utf-8")).values()))
            for r in rows:
                if code == "P0" and r["is_vice"] == "Y":
                    continue
                votes.append({"dataset": "P" if code == "P0" else "M", "date": date, "county": county, "town": r["area_name"], "tkey": town_key(county, r["area_name"]),
                              "cand": r["cand_name"], "party": r["party_name"], "votes": r["ticket_num"]})
            pf = d / f"profiles_{pc}.json"
            if pf.exists():
                for r in next(iter(json.loads(pf.read_text(encoding="utf-8")).values())):
                    turn.append({"dataset": "P" if code == "P0" else "M", "date": date, "county": county, "town": r["area_name"], "tkey": town_key(county, r["area_name"]),
                                 "electors": r["votable_population"], "ballots": r["vote_ticket"]})
    return pd.DataFrame(votes), pd.DataFrame(turn)


def load_2026() -> tuple[pd.DataFrame, pd.DataFrame]:
    votes, turn = [], []
    for f in sorted((TOWN / "M_2026-11-28").glob("TC_*.html")):
        h = f.read_text(encoding="utf-8")
        title = re.findall(r"<b>([^<]*)</b>", h)[0]  # 例「宜蘭縣 縣長選舉 宜蘭市 候選人得票數」
        county, _, town = title.split()[:3]
        county = norm(county)
        t = pd.read_html(io.StringIO(h))[0]
        for r in t.itertuples(index=False):
            votes.append({"dataset": "M", "date": "2026-11-28", "county": county, "town": town, "tkey": town_key(county, town),
                          "cand": r[2], "party": r[6], "votes": int(r[4])})
        sc = (TOWN / "M_2026-11-28" / f.name.replace("TC_", "SC_")).read_text(encoding="utf-8")
        s = pd.read_html(io.StringIO(sc))[0]
        tot = s[s.iloc[:, 0] == "總計"].iloc[0]
        turn.append({"dataset": "M", "date": "2026-11-28", "county": county, "town": town, "tkey": town_key(county, town),
                     "electors": int(tot["選舉人數"]), "ballots": int(tot["投票數"])})
    return pd.DataFrame(votes), pd.DataFrame(turn)


def main() -> None:
    v_old, t_old = load_old()
    v_new, t_new = load_2026()
    votes = pd.concat([v_old, v_new], ignore_index=True)
    turn = pd.concat([t_old, t_new], ignore_index=True)
    # 同縣市同鄉鎮同日期加總（舊台南市中區＋西區 → 中西區；台中／台南／高雄的縣與市併入總統資料）
    keys = ["dataset", "date", "county", "tkey"]
    votes = votes.groupby(keys + ["cand", "party"], as_index=False).agg(votes=("votes", "sum"), town=("town", "first"))
    turn = turn.groupby(keys, as_index=False).agg(electors=("electors", "sum"), ballots=("ballots", "sum"), town=("town", "first"))
    turn["turnout"] = (turn.ballots / turn.electors * 100).round(2)
    votes.to_csv(PROCESSED / "town_votes.csv", index=False, encoding="utf-8-sig")
    turn.to_csv(PROCESSED / "town_turnout.csv", index=False, encoding="utf-8-sig")
    print("votes", len(votes), "turnout", len(turn))
    print(votes.groupby(["dataset", "date"]).tkey.nunique().to_string())


if __name__ == "__main__":
    main()
