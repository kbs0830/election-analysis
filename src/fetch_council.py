"""抓縣市議員、直轄市議員選舉：鄉鎮層級（D）各政黨候選人得票，以及選區層級（A）當選席次。

資料：選舉資料庫靜態 JSON
  tickets/ELC/<T1 直轄市議員 | T2 縣市議員>/<legis>/<theme>/<D|A>/<prv>_<city>_00_000_0000.json
  legis：T1＝區域、T2＝山地原住民、T3＝平地原住民。
  鄉鎮得票只用區域議員（T1）：原住民議員是另一張選票、由原住民選民跨鄉鎮選出，不能併進鄉鎮的政黨得票；但席次（A 層級）三種都抓。
縣市代碼（prv_city）沿用 data/raw/town 裡出現過的全部組合，沒有資料的組合會 404 並略過。
"""
import json
from concurrent.futures import ThreadPoolExecutor

import requests

from paths import RAW

DB = "https://db.cec.gov.tw/static/elections"
OUT = RAW / "council"


def codes() -> list[str]:
    s = {"01_000", "02_000"}
    for f in (RAW / "town").glob("*/tickets_*.json"):
        s.add("_".join(f.stem.split("_")[1:3]))
    return sorted(s)


def fetch_one(job: tuple) -> str:
    subj, legis, theme, date, lvl, code = job
    dest = OUT / f"{subj}_{date}_{legis}" / f"{lvl}_{code}.json"
    if dest.exists():
        return "skip"
    r = requests.get(f"{DB}/data/tickets/ELC/{subj}/{legis}/{theme}/{lvl}/{code}_00_000_0000.json", timeout=60)
    if r.status_code == 404:
        return "404"
    r.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(r.content)
    return "ok"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    jobs, cs = [], codes()
    for subj in ("T1", "T2"):
        for t in requests.get(f"{DB}/list/ELC_{subj}.json", timeout=30).json()[0]["theme_items"]:
            if not t["has_data"]:
                continue
            legis = t["legislator_type_id"]
            for code in cs:
                jobs.append((subj, legis, t["theme_id"], t["vote_date"], "A", code))
                if legis == "T1":
                    jobs.append((subj, legis, t["theme_id"], t["vote_date"], "D", code))
    with ThreadPoolExecutor(8) as ex:
        stats = list(ex.map(fetch_one, jobs))
    print("requests", len(jobs), {s: stats.count(s) for s in set(stats)})
    (OUT / "codes.json").write_text(json.dumps(cs), encoding="utf-8")


if __name__ == "__main__":
    main()
