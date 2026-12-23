"""抓鄉鎮市區層級（D 層級）資料：縣市長／直轄市長（1994–2022）、總統副總統（1996–2024）。

做法：先用 C 層級（縣市）資料取得每個縣市的 (prv_code, city_code)，再抓
  tickets/ELC/<代碼>/00/<theme>/D/<prv>_<city>_00_000_0000.json（候選人得票）
  profiles/ELC/<代碼>/00/<theme>/D/<prv>_<city>_00_000_0000.json（選舉人數、投票數、投票率）
2026 縣市長／直轄市長由 fetch_official.py 抓（同一套資料夾，這裡會略過已存在的檔）。
"""
from concurrent.futures import ThreadPoolExecutor

import requests

from paths import RAW

DB = "https://db.cec.gov.tw/static/elections"
OUT = RAW / "town"
ALL_TW = "00_000_00_000_0000.json"
REDO = ("C2", "1275d73551f2c0caf202e803b1766057", "2022-12-18")


def get(url: str) -> requests.Response:
    for _ in range(3):
        try:
            r = requests.get(url, timeout=60)
            r.raise_for_status()
            return r
        except requests.RequestException:
            continue
    raise RuntimeError(url)


def elections() -> list[tuple[str, str, str]]:
    """(代碼, theme_id, 日期)：C1／C2 全部 + 嘉義市重行 + P0 總統。"""
    out = []
    for code in ("C1", "C2", "P0"):
        for t in get(f"{DB}/list/ELC_{code}.json").json()[0]["theme_items"]:
            if t["has_data"]:
                out.append((code, t["theme_id"], t["vote_date"]))
    return out


def fetch_one(job: tuple) -> str:
    code, theme, date, kind, prv, city = job
    dest = OUT / f"{code}_{date}" / f"{kind}_{prv}_{city}.json"
    if dest.exists():
        return "skip"
    dest.parent.mkdir(parents=True, exist_ok=True)
    r = requests.get(f"{DB}/data/{kind}/ELC/{code}/00/{theme}/D/{prv}_{city}_00_000_0000.json", timeout=60)
    if r.status_code == 404:  # 少數縣市沒有鄉鎮層級（例：直轄市在早期只有 C 層級）
        return "404"
    r.raise_for_status()
    dest.write_bytes(r.content)
    return "ok"


def main() -> None:
    jobs = []
    for code, theme, date in elections() + [REDO]:
        rows = next(iter(get(f"{DB}/data/tickets/ELC/{code}/00/{theme}/C/{ALL_TW}").json().values())) if code != "P0" else \
            next(iter(get(f"{DB}/data/tickets/ELC/P0/00/{theme}/C/{ALL_TW}").json().values()))
        for prv, city in sorted({(r["prv_code"], r["city_code"]) for r in rows}):
            for kind in ("tickets", "profiles"):
                jobs.append((code, theme, date, kind, prv, city))
    with ThreadPoolExecutor(8) as ex:
        stats = list(ex.map(fetch_one, jobs))
    print("D-level files:", {s: stats.count(s) for s in set(stats)})


if __name__ == "__main__":
    main()
