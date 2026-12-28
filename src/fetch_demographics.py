"""下載鄉鎮層級的社會經濟資料（data.gov.tw，授權都是 OGDL v1）。檔案已存在就跳過。

  綜合所得（財政部，資料集 103066）、教育程度（內政部，8409）、單一年齡人口（內政部，77132）、
  原住民身分（內政部，77145）、遷入遷出（內政部，77144，一個月一個檔，112 年全年 12 個）
年度取最接近 2024-01-13 總統選舉的：112 年所得、112 年底教育程度、112 年 12 月人口。都是村里層級，prepare_demographics.py 加總到鄉鎮市區。

用法：python src/fetch_demographics.py
"""
import http_client
from paths import RAW

OUT = RAW / "demographics"
API = "https://data.gov.tw/api/v2/rest/dataset"
# 前兩次總統選舉前一個月的村里年齡：軌道通車頁要看人口有沒有換
FILES = {"age_10412.csv": (32973, "10412"), "age_10812.csv": (77132, "10812"), "income_112.csv": (103066, "112年度"), "education_112.csv": (8409, "112"), "age_11212.csv": (77132, "11212"), "indigenous_11212.csv": (77145, "11212"),
         **{f"move_112{m:02}.csv": (77144, f"112{m:02}") for m in range(1, 13)},
         # 立委名額照「任期屆滿前二年二個月月底」的非原住民人口分，也就是 11 月底；106 年的在舊的資料集
         "indigenous_10611.csv": (32974, "10611"), **{f"indigenous_{y}11.csv": (77145, f"{y}11") for y in range(107, 116)}}
MAX_BYTES = 60 * 1024 * 1024


def resource_url(dataset: int, prefix: str) -> str:
    hit = [d["resourceDownloadUrl"] for d in http_client.get(f"{API}/{dataset}").json()["result"]["distribution"] if d["resourceDescription"].startswith(prefix)]
    if len(hit) != 1:
        raise SystemExit(f"資料集 {dataset} 裡「{prefix}」開頭的檔案有 {len(hit)} 個，應該剛好 1 個")
    return hit[0]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (dataset, prefix) in FILES.items():
        dest = OUT / name
        if dest.exists():
            print("已有", name)
            continue
        r = http_client.get(resource_url(dataset, prefix), timeout=180)
        r.raise_for_status()
        if len(r.content) > MAX_BYTES or r.content.lstrip()[:1] == b"<":
            raise SystemExit(f"{name} 內容不像 CSV（{len(r.content):,} bytes），沒有存檔")
        dest.write_bytes(r.content)
        print(f"OK {name} ({len(r.content):,} bytes)")


if __name__ == "__main__":
    main()
