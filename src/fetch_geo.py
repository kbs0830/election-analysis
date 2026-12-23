"""下載鄉鎮市區界線（內政部，data.gov.tw 資料集 7441，OGDL v1；約 13 MB）。核對 SHA-256，已存在且正確就跳過。

縣市界由鄉鎮合併而成（geo.py），不另外下載。內政部改版時檔名會變：到資料集頁面找新網址，更新 URL、SHA256 與 geo.py 的 SOURCE、LAYER。
用法：python src/fetch_geo.py
"""
import hashlib
from pathlib import Path

from geo import SOURCE
import http_client
from paths import RAW

URL = "https://www.tgos.tw/tgos/VirtualDir/Product/3fe61d4a-ca23-4f45-8aca-4a536f40f290/鄉(鎮、市、區)界線1140318.zip"
SHA256 = "c5dc6c0f9a8cc1aad6758a0a6fb81b203718b37f42c5aa8e684262ca24a7d9dd"


def ok(path: Path, sha256: str) -> bool:
    return path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == sha256


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    dest = RAW / SOURCE
    if ok(dest, SHA256):
        print("已有", SOURCE)
        return
    r = http_client.get(URL, timeout=180)
    r.raise_for_status()
    got = hashlib.sha256(r.content).hexdigest()
    if got != SHA256:
        raise SystemExit(f"{SOURCE} 的 SHA-256 不對（{got}），沒有存檔")
    dest.write_bytes(r.content)
    print(f"OK {SOURCE} ({len(r.content):,} bytes)")


if __name__ == "__main__":
    main()
