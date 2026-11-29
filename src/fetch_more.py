"""補抓：總統副總統選舉（1996–2024）得票與選舉概況、歷屆縣市長／直轄市長選舉概況（投票率）、2026 選舉概況。

資料來源與 fetch_cec.py 相同（中選會選舉資料庫靜態 JSON，C 層級＝全國各縣市一次拿到），2026 來自計票網站的 SC 頁。
"""
import json

import requests

from fetch_cec2026 import AREAS
from paths import RAW

DB = "https://db.cec.gov.tw/static/elections"
OUT = RAW / "more"
ALL_TW = "00_000_00_000_0000.json"
REDO_CHIAYI = "1275d73551f2c0caf202e803b1766057"  # 嘉義市長重行選舉 2022-12-18


def get(url: str) -> requests.Response:
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    return r


def save_json(url: str, name: str) -> None:
    (OUT / name).write_bytes(get(url).content)
    print("OK", name)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    # 1. 總統副總統：得票（tickets）＋選舉概況（profiles）
    themes = get(f"{DB}/list/ELC_P0.json").json()[0]["theme_items"]
    index = []
    for t in themes:
        d = t["vote_date"]
        for kind in ("tickets", "profiles"):
            save_json(f"{DB}/data/{kind}/ELC/P0/00/{t['theme_id']}/C/{ALL_TW}", f"P0_{kind}_{d}.json")
        index.append({"date": d, "name": t["theme_name"]})
    (OUT / "P0_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")

    # 2. 歷屆縣市長／直轄市長：選舉概況（投票率）
    for code in ("C1", "C2"):
        for t in get(f"{DB}/list/ELC_{code}.json").json()[0]["theme_items"]:
            if t["has_data"]:
                save_json(f"{DB}/data/profiles/ELC/{code}/00/{t['theme_id']}/C/{ALL_TW}", f"{code}_profiles_{t['vote_date']}.json")

    # 3. 2026：計票網站的選舉概況頁（SC）。「總計」那列＝全縣市
    for code, name in AREAS.items():
        r = get(f"https://vote.cec.gov.tw/2026-local/zh-TW/SC/{code}000000000000.html")
        r.encoding = "utf-8"
        assert name in r.text
        (OUT / f"SC2026_{code}.html").write_text(r.text, encoding="utf-8")
    print("OK 2026 SC x", len(AREAS))


if __name__ == "__main__":
    main()
