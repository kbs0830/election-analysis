"""下載縣市界與鄉鎮界（g0v/twgeojson，CC0；約 30 MB）。固定在一個 commit 並核對 SHA-256，已存在且正確就跳過。

用法：python src/fetch_geo.py
"""
import hashlib
from pathlib import Path

import requests

from paths import RAW

COMMIT = "85212c5cff73b706730e624024120b134c15f861"
FILES = {
    "twCounty2010.geo.json": "3e4d89394c7f6a9687ef6cf17bca0c40c710a93b376d40e685ec83dc015123ac",
    "twTown1982.geo.json": "e8f6e19f1b41513818f287543f3be3a96ca7731e8e108715426efb6b2e0fcbb2",
}


def ok(path: Path, sha256: str) -> bool:
    return path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == sha256


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    for name, sha in FILES.items():
        dest = RAW / name
        if ok(dest, sha):
            print("已有", name)
            continue
        r = requests.get(f"https://raw.githubusercontent.com/g0v/twgeojson/{COMMIT}/json/{name}", timeout=180)
        r.raise_for_status()
        got = hashlib.sha256(r.content).hexdigest()
        if got != sha:
            raise SystemExit(f"{name} 的 SHA-256 不對（{got}），沒有存檔")
        dest.write_bytes(r.content)
        print(f"OK {name} ({len(r.content):,} bytes)")


if __name__ == "__main__":
    main()
