"""新功能的資料同時寫兩份：dist/election/<name>.json（給網站）與 site/data/<name>.js（給獨立版網頁，按需載入）。"""
import json

from datasets import DIST
from paths import ROOT

SITE_DATA = ROOT / "site" / "data"


def publish(name: str, var: str, obj: dict) -> None:
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    DIST.mkdir(parents=True, exist_ok=True)
    (DIST / f"{name}.json").write_text(text, encoding="utf-8")
    (SITE_DATA / f"{name}.js").write_text(f"window.{var}={text};", encoding="utf-8")
    print(f"{name + '.json':22s} {len(text.encode()) / 1024:7.0f} KB")
