"""抓立法委員選舉（1995–2024，共 9 屆）：
  區域立委（L1）：鄉鎮層級（D）候選人得票、選區層級（A）當選席次
  不分區政黨票（L4，2008 起兩票制）：縣市（C）、鄉鎮（D）各政黨得票，加選舉概況（profiles）算投票率
原住民立委（L2／L3）是另一張選票（全國單一選區），沒有縣市或鄉鎮意義，只收全國一檔（席次用）；L4 的全國檔有中選會公布的各黨不分區席次。

路徑：tickets|profiles/ELC/L0/<L1|L4>/<theme>/<A|C|D>/<prv>_<city>_00_000_0000.json
縣市代碼沿用 data/raw/town 裡出現過的全部組合（沒資料的組合會 404 並略過）。
"""
import json
from concurrent.futures import ThreadPoolExecutor

import requests

import http_client
from paths import RAW

DB = "https://db.cec.gov.tw/static/elections"
OUT = RAW / "legislator"
ALL_TW = "00_000"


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
    kind, legis, theme, date, lvl, code = job
    dest = OUT / f"{legis}_{date}" / f"{kind}_{lvl}_{code}.json"
    if dest.exists():
        return "skip"
    r = http_client.get(f"{DB}/data/{kind}/ELC/L0/{legis}/{theme}/{lvl}/{code}_00_000_0000.json", timeout=60)
    if r.status_code == 404:
        return "404"
    r.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(r.content)
    return "ok"


def theme_counties(legis: str, theme: str) -> dict[str, str]:
    """用該屆自己的 C 層級檔案取得縣市代碼與名稱（各屆代碼不同：1995–2001 是 03_xxx，2004 起是 10_xxx，北高 01／02 或 63／64）。"""
    rows = [x for v in get(f"{DB}/data/tickets/ELC/L0/{legis}/{theme}/C/{ALL_TW}_00_000_0000.json").json().values() for x in v]
    return {f"{r['prv_code']}_{r['city_code']}": r["area_name"] for r in rows}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    jobs, names = [], {}
    for t in http_client.get(f"{DB}/list/ELC_L0.json", timeout=30).json()[0]["theme_items"]:
        legis, theme, date = t["legislator_type_id"], t["theme_id"], t["vote_date"]
        if not t["has_data"]:
            continue
        if legis != "L1":
            jobs.append(("tickets", legis, theme, date, "N", ALL_TW))
        if legis not in ("L1", "L4"):
            continue
        cs = theme_counties(legis, theme)
        names[f"{legis}_{date}"] = cs
        if legis == "L4":
            jobs += [("tickets", legis, theme, date, "C", ALL_TW), ("profiles", legis, theme, date, "C", ALL_TW)]
        for c in cs:
            if legis == "L1":
                jobs += [("tickets", legis, theme, date, "A", c), ("tickets", legis, theme, date, "D", c)]
            else:
                jobs += [("tickets", legis, theme, date, "D", c), ("profiles", legis, theme, date, "D", c)]
    with ThreadPoolExecutor(8) as ex:
        stats = list(ex.map(fetch_one, jobs))
    (OUT / "county_names.json").write_text(json.dumps(names, ensure_ascii=False, indent=1), encoding="utf-8")
    print("requests", len(jobs), {s: stats.count(s) for s in set(stats)})


if __name__ == "__main__":
    main()
