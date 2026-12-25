"""2024 每個投開票所的總統票與不分區政黨票 → data/raw/station/{P0,L4}/{tickets,profiles}_<縣市>.json，已有的檔會跳過。

中選會選舉資料庫的 T 層級，一次一個檔、間隔 1 秒以上。用法：python src/fetch_station.py
"""
import http_client
from fetch_town import DB
from fetch_village_map import DATE, codes_of, fetch_race
from paths import RAW

STATION = RAW / "station"


def main() -> None:
    for kind, lst, path, codes in (("P0", "P0", "P0/00", codes_of(f"town/P0_{DATE}")), ("L4", "L0", "L0/L4", codes_of(f"legislator/L4_{DATE}"))):
        items = http_client.get(f"{DB}/list/ELC_{lst}.json").json()[0]["theme_items"]
        theme = next(t["theme_id"] for t in items if t["vote_date"] == DATE and (kind == "P0" or t["legislator_type_id"] == "L4"))
        fetch_race(STATION / kind, path, theme, codes, level="T")


if __name__ == "__main__":
    main()
