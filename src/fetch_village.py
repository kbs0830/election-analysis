"""抓村里長選舉（2010 起，選舉資料庫）。

歷屆：tickets/ELC/V0/00/<theme>/L/<prv>_<city>_00_000_0000.json（一個縣市一個檔，含全部村里的候選人與當選標記）
      profiles/ELC/V0/00/<theme>/D/<prv>_<city>_00_000_0000.json（各鄉鎮：村里數、候選人數、女性當選數、選舉人數、投票數）
2026 由 fetch_official.py 抓（同一套資料夾 hist_2026-11-28，這裡會略過已存在的檔）。
"""
from concurrent.futures import ThreadPoolExecutor

import http_client
from paths import RAW

DB = "https://db.cec.gov.tw/static/elections"
OUT = RAW / "village"


def codes() -> list[str]:
    s = {"01_000", "02_000"}
    for f in (RAW / "town").glob("*/tickets_*.json"):
        s.add("_".join(f.stem.split("_")[1:3]))
    return sorted(s)


def fetch_hist_one(job: tuple) -> str:
    kind, lvl, theme, date, code = job
    dest = OUT / f"hist_{date}" / f"{kind}_{code}.json"
    if dest.exists():
        return "skip"
    r = http_client.get(f"{DB}/data/{kind}/ELC/V0/00/{theme}/{lvl}/{code}_00_000_0000.json", timeout=90)
    if r.status_code == 404:
        return "404"
    r.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(r.content)
    return "ok"


def hist() -> None:
    cs = codes()
    jobs = []
    for t in http_client.get(f"{DB}/list/ELC_V0.json", timeout=30).json()[0]["theme_items"]:
        if t["has_data"]:
            for c in cs:
                jobs.append(("tickets", "L", t["theme_id"], t["vote_date"], c))
                jobs.append(("profiles", "D", t["theme_id"], t["vote_date"], c))
    with ThreadPoolExecutor(8) as ex:
        stats = list(ex.map(fetch_hist_one, jobs))
    print("歷屆：", len(jobs), {s: stats.count(s) for s in set(stats)})


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    hist()


if __name__ == "__main__":
    main()
