"""村里地圖要的資料，已有的檔會跳過：

  data/raw/village_geo/village_1151130.zip   村里界圖(TWD97經緯度)，內政部國土測繪中心，data.gov.tw 資料集 7438（OGDL v1），2026-11-30 版
  data/raw/village_pres/<投票日>/{tickets,profiles}_<縣市>.json   2012 起總統各村里得票與投票率，中選會選舉資料庫
  data/raw/village_pv/2024-01-13/                                2024 立委不分區政黨票，同上
  data/raw/village_district/2024-01-13/tickets_<縣市>.json       2024 區域立委，只抓六個直轄市（選區抽樣要知道哪個里屬於哪一區），同上

村里界核對大小與 SHA-256；zip 不解壓縮，shp.py 直接從 zip 讀。中選會一次一個檔、間隔 1 秒以上。用法：python src/fetch_village_map.py
"""
import hashlib
import time

import http_client
from fetch_town import DB
from paths import RAW

GEO = RAW / "village_geo" / "village_1151130.zip"
URL = "https://www.tgos.tw/tgos/VirtualDir/Product/a04697c8-64db-450a-a105-3eb471c45abd/村里界_TWD97經緯度.zip"
SIZE = 22_899_957
SHA256 = "7bc55401f57c4e942639b97bfcae4dbfa356de43437c71b30454f773d4ae98cb"
DATE = "2024-01-13"
PRES = RAW / "village_pres" / DATE
PRES_DATES = ("2012-01-14", "2016-01-16", "2020-01-11", DATE)
PV = RAW / "village_pv" / DATE
DISTRICT = RAW / "village_district" / DATE
METRO = ["63_000", "65_000", "66_000", "67_000", "68_000", "64_000"]


def fetch_geo() -> None:
    if not GEO.exists():
        r = http_client.get(URL, timeout=180)
        r.raise_for_status()
        got = hashlib.sha256(r.content).hexdigest()
        if len(r.content) != SIZE or (SHA256 and got != SHA256):
            raise SystemExit(f"村里界的大小或 SHA-256 不對（{len(r.content):,}、{got}），沒有存檔")
        GEO.parent.mkdir(parents=True, exist_ok=True)
        GEO.write_bytes(r.content)
    print("村里界", f"{GEO.stat().st_size:,}", hashlib.sha256(GEO.read_bytes()).hexdigest())


def codes_of(folder: str) -> list[str]:
    """那一屆自己的縣市代碼（各屆不同），取自已經抓好的鄉鎮層級檔名。"""
    got = sorted(f.stem.removeprefix("tickets_").removeprefix("D_") for f in (RAW / folder).glob("tickets_*.json") if not f.stem.startswith(("tickets_C_", "tickets_N_")))
    if len(got) < 22:
        raise SystemExit(f"{folder} 只有 {len(got)} 個縣市，先跑 fetch_town.py 與 fetch_legislator.py")
    return got


def fetch_race(out, path: str, theme: str, codes: list[str], kinds=("tickets", "profiles"), level: str = "L") -> None:
    out.mkdir(parents=True, exist_ok=True)
    for kind in kinds:
        for code in codes:
            dest = out / f"{kind}_{code}.json"
            if dest.exists():
                continue
            r = http_client.get(f"{DB}/data/{kind}/ELC/{path}/{theme}/{level}/{code}_00_000_0000.json", timeout=120)
            r.raise_for_status()
            if not r.json() or len(r.content) != int(r.headers.get("Content-Length", len(r.content))) and "Content-Encoding" not in r.headers:
                raise SystemExit(f"{dest.name} 不完整，沒有存檔")
            dest.write_bytes(r.content)
            time.sleep(1)
    fs = list(out.glob("*.json"))
    print(out.name, path, len(fs), "個檔", f"{sum(f.stat().st_size for f in fs):,}", flush=True)


def fetch_votes() -> None:
    lists = {k: http_client.get(f"{DB}/list/ELC_{k}.json").json()[0]["theme_items"] for k in ("P0", "L0")}
    theme = {(t["legislator_type_id"] if k == "L0" else "P0", t["vote_date"]): t["theme_id"] for k, v in lists.items() for t in v}
    for d in PRES_DATES:
        fetch_race(RAW / "village_pres" / d, "P0/00", theme["P0", d], codes_of(f"town/P0_{d}"))
    fetch_race(PV, "L0/L4", theme["L4", DATE], codes_of(f"legislator/L4_{DATE}"))
    fetch_race(DISTRICT, "L0/L1", theme["L1", DATE], METRO, ("tickets",))


if __name__ == "__main__":
    fetch_geo()
    fetch_votes()
