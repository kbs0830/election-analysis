"""抓鄉鎮市區層級（D 層級）資料：縣市長／直轄市長（1994–2022）、總統副總統（1996–2024），以及 2026 縣市長（計票網站）。

做法：先用 C 層級（縣市）資料取得每個縣市的 (prv_code, city_code)，再抓
  tickets/ELC/<代碼>/00/<theme>/D/<prv>_<city>_00_000_0000.json（候選人得票）
  profiles/ELC/<代碼>/00/<theme>/D/<prv>_<city>_00_000_0000.json（選舉人數、投票數、投票率）
2026：計票網站每個鄉鎮一頁 TC/<prv><city>00<dept>0000000.html（dept 代碼沿用 2022 資料裡的 dept_code）。
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor

import requests

from fetch_cec2026 import AREAS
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


def parse_2026_tc(html: str) -> dict:
    return {"title": re.findall(r"<b>([^<]*)</b>", html)[0], "html": html}


def fetch_2026(towns: dict[tuple[str, str], list[tuple[str, str]]]) -> None:
    """towns: (prv, city) → [(dept_code, 鄉鎮名)]；抓 TC（候選人得票）與 SC（選舉概況）。"""
    base = "https://vote.cec.gov.tw/2026-local/zh-TW"
    dest = OUT / "M_2026-11-28"
    dest.mkdir(parents=True, exist_ok=True)
    jobs = [(kind, prv, city, dept, name) for (prv, city), lst in towns.items() for dept, name in lst for kind in ("TC", "SC")]

    def one(j):
        kind, prv, city, dept, name = j
        f = dest / f"{kind}_{prv}_{city}_{dept}.html"
        if f.exists():
            return "skip"
        r = get(f"{base}/{kind}/{prv}{city}00{dept}0000000.html")
        r.encoding = "utf-8"
        if name not in r.text:
            return f"MISMATCH {kind} {prv}{city}{dept} {name}"
        f.write_text(r.text, encoding="utf-8")
        return "ok"

    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(one, jobs))
    bad = [x for x in res if x.startswith("MISMATCH")]
    print("2026 townships:", len(jobs), "ok/skip", len(jobs) - len(bad), "mismatch", len(bad))
    for b in bad[:10]:
        print(" ", b)


def main() -> None:
    jobs = []
    towns22: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for code, theme, date in elections() + [REDO]:
        rows = next(iter(get(f"{DB}/data/tickets/ELC/{code}/00/{theme}/C/{ALL_TW}").json().values())) if code != "P0" else \
            next(iter(get(f"{DB}/data/tickets/ELC/P0/00/{theme}/C/{ALL_TW}").json().values()))
        for prv, city in sorted({(r["prv_code"], r["city_code"]) for r in rows}):
            for kind in ("tickets", "profiles"):
                jobs.append((code, theme, date, kind, prv, city))
    with ThreadPoolExecutor(8) as ex:
        stats = list(ex.map(fetch_one, jobs))
    print("D-level files:", {s: stats.count(s) for s in set(stats)})

    # 2026：用 2022 縣市長資料裡的 dept_code 組出鄉鎮頁網址
    for f in sorted((OUT / "C2_2022-11-26").glob("tickets_*.json")) + sorted((OUT / "C1_2022-11-26").glob("tickets_*.json")) + sorted((OUT / "C2_2022-12-18").glob("tickets_*.json")):
        rows = next(iter(json.loads(f.read_text(encoding="utf-8")).values()))
        seen = {}
        for r in rows:
            seen[(r["prv_code"], r["city_code"], r["dept_code"])] = r["area_name"]
        for (prv, city, dept), name in seen.items():
            towns22.setdefault((prv, city), []).append((dept, name))
    fetch_2026(towns22)


if __name__ == "__main__":
    main()
