"""抓歷屆（1994–2018）縣市長、直轄市長得票明細：中選會選舉資料庫的靜態 JSON，C 層級＝全國各縣市一次拿到。"""
import json

import http_client
from paths import RAW

LIST = "https://db.cec.gov.tw/static/elections/list/ELC_{code}.json"
DATA = "https://db.cec.gov.tw/static/elections/data/tickets/ELC/{code}/00/{theme}/C/00_000_00_000_0000.json"
OUT = RAW / "history"
SKIP = {"1275d73551f2c0caf202e803b1766057"}  # 嘉義市長重行選舉（2022）已由 fetch_cec.py 處理


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    index = []
    for code in ("C1", "C2"):  # C1 直轄市長、C2 縣市長
        themes = http_client.get(LIST.format(code=code), timeout=30).json()[0]["theme_items"]
        for t in themes:
            if t["theme_id"] in SKIP or not t["has_data"]:
                continue
            r = http_client.get(DATA.format(code=code, theme=t["theme_id"]), timeout=60)
            r.raise_for_status()
            name = f"{code}_{t['vote_date']}.json"
            (OUT / name).write_bytes(r.content)
            index.append({"file": name, "code": code, "date": t["vote_date"], "name": t["theme_name"]})
            print("OK", name, t["theme_name"])
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
