"""抓公民投票（全國性 21 案 ＋ 2022 修憲複決 1 案）：縣市（C）與鄉鎮市區（D）層級的得票與投票概況。

資料來源：中選會選舉資料庫的公投靜態 JSON
  list/N.json                                                    案件列表（含主文 topic、通過與否 vote_result）
  data/tickets|profiles/<case_type>/<theme_id>/<C|D>/<prv>_<city>_00_000_0000.json
C 層級一次拿到全部縣市；D 層級每個縣市一個檔案。
"""
import json
from concurrent.futures import ThreadPoolExecutor

import requests

import http_client
from paths import RAW

B = "https://db.cec.gov.tw/static/referendums"
OUT = RAW / "ref"
ALL_TW = "00_000_00_000_0000.json"


def get(url: str) -> requests.Response:
    for _ in range(3):
        try:
            r = http_client.get(url, timeout=60)
            r.raise_for_status()
            return r
        except requests.RequestException:
            continue
    raise RuntimeError(url)


def fetch_one(job: tuple) -> str:
    case, kind, lvl, prv, city = job
    dest = OUT / f"{case['vote_date']}_{case['case_no']:02d}" / f"{kind}_{lvl}_{prv}_{city}.json"
    if dest.exists():
        return "skip"
    dest.parent.mkdir(parents=True, exist_ok=True)
    r = http_client.get(f"{B}/data/{kind}/{case['case_type']}/{case['theme_id']}/{lvl}/{prv}_{city}_00_000_0000.json", timeout=60)
    if r.status_code == 404:
        return "404"
    r.raise_for_status()
    dest.write_bytes(r.content)
    return "ok"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cases = get(f"{B}/list/N.json").json()[0]["theme_items"]
    (OUT / "cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=1), encoding="utf-8")
    jobs = []
    for c in cases:
        for kind in ("tickets", "profiles"):
            jobs.append((c, kind, "C", "00", "000"))
        rows = next(iter(get(f"{B}/data/tickets/{c['case_type']}/{c['theme_id']}/C/{ALL_TW}").json().values()))
        for prv, city in sorted({(r["prv_code"], r["city_code"]) for r in rows}):
            for kind in ("tickets", "profiles"):
                jobs.append((c, kind, "D", prv, city))
    with ThreadPoolExecutor(8) as ex:
        stats = list(ex.map(fetch_one, jobs))
    print("files:", {s: stats.count(s) for s in set(stats)}, "cases:", len(cases))


if __name__ == "__main__":
    main()
