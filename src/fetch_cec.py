"""從中選會選舉資料庫抓 2022 縣市長／直轄市長得票明細，並下載縣市界 GeoJSON。"""
import requests

from paths import RAW

BASE = "https://db.cec.gov.tw/static/elections/data/tickets/ELC"
ALL_TW = "00_000_00_000_0000.json"  # 全國，一次拿到所有縣市

# (輸出檔名, 代碼, theme_id)
THEMES = [
    ("mayor_county_2022.json", "C2", "63615098f5afa8ec53159c4a86fc01d3"),   # 縣市長 2022-11-26
    ("mayor_chiayi_redo_2022.json", "C2", "1275d73551f2c0caf202e803b1766057"),  # 嘉義市長重行選舉 2022-12-18
    ("mayor_municipal_2022.json", "C1", "05cc7b904c7a30cc7c88d5b10898c98e"),    # 直轄市長 2022-11-26
]
GEOJSON = "https://raw.githubusercontent.com/g0v/twgeojson/master/json/twCounty2010.geo.json"


def download(url: str, dest) -> None:
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    dest.write_bytes(r.content)
    print(f"OK {dest.name} ({len(r.content):,} bytes)")


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    for name, code, theme in THEMES:
        download(f"{BASE}/{code}/00/{theme}/C/{ALL_TW}", RAW / name)
    download(GEOJSON, RAW / "twCounty2010.geo.json")


if __name__ == "__main__":
    main()
