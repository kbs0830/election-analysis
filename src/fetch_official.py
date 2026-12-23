"""抓一個投票日的地方選舉正式資料（中選會選舉資料庫）：縣市長／直轄市長、議員、村里長，存進歷屆同一套資料夾。

  python src/fetch_official.py 2026-11-28 --stage check   只抓全國縣市層級 4 個小檔（先看欄位跟上一屆一不一樣）
  python src/fetch_official.py 2026-11-28                 抓其餘的（已存在的跳過，可以中斷再跑）

資料庫會擋連續請求（被擋時回 307 轉到首頁），所以一次一個、每個間隔 2 秒以上，而且只有
「200、content-type 是 JSON、能解析、內容不是空的」才存檔。遇到 3xx／403／429 停 10 分鐘再試一次，還是不行就整個停下來。
每個檔的網址、大小、Last-Modified、抓取時間記在 data/raw/official_<日期>.jsonl。
"""
import argparse
import json
import sys
import time
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

import http_client
from paths import RAW

DB = "https://db.cec.gov.tw/static/elections"
ALL_TW = "00_000_00_000_0000"
GAP = 2.5  # 秒
COOLDOWN = 600
MAX_FILES, MAX_BYTES = 200, 20 * 1024 * 1024
CITIES = ["63_000", "64_000", "65_000", "66_000", "67_000", "68_000"]  # 直轄市
COUNTIES = ["09_007", "09_020", "10_002", "10_004", "10_005", "10_007", "10_008", "10_009", "10_010", "10_013", "10_014", "10_015", "10_016", "10_017", "10_018", "10_020"]


class Blocked(SystemExit):
    pass


class Polite:
    def __init__(self, log: Path, max_files: int = MAX_FILES, max_bytes: int = MAX_BYTES):
        self.max_files, self.max_bytes = max_files, max_bytes
        self.session = http_client.session(retry=0)  # 只重用連線；重試與停止的規則在 json()
        self.log, self.last, self.n, self.bytes = log, 0.0, 0, 0

    def _get(self, url: str) -> requests.Response:
        time.sleep(max(0.0, self.last + GAP - time.monotonic()))
        try:
            return self.session.get(url, timeout=90, allow_redirects=False)
        finally:
            self.last = time.monotonic()

    def json(self, path: str):
        """回傳 (原始位元組, 解析後)；404 回 None。"""
        url = f"{DB}/{path}"
        if self.n >= self.max_files or self.bytes >= self.max_bytes:
            raise Blocked(f"超過上限（{self.n} 個檔、{self.bytes:,} bytes），停下來")
        r = self._get(url)
        if 300 <= r.status_code < 400 or r.status_code in (403, 429):
            print(f"{r.status_code} {url}：停 10 分鐘再試一次", flush=True)
            time.sleep(COOLDOWN)
            r = self._get(url)
        if r.status_code == 404:
            print("404", path, flush=True)
            return None
        if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
            raise Blocked(f"停下來：{r.status_code} {r.headers.get('content-type')} {url}")
        data = r.json()
        if not data:
            raise Blocked(f"停下來：內容是空的 {url}")
        self.n += 1
        self.bytes += len(r.content)
        lm = r.headers.get("last-modified")
        row = {"path": path, "bytes": len(r.content), "modified": parsedate_to_datetime(lm).isoformat() if lm else None, "fetched": datetime.now().isoformat(timespec="seconds")}
        with self.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return r.content, data

    def save(self, path: str, dest: Path) -> None:
        if dest.exists():
            return
        got = self.json(path)
        if got is None:
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(got[0])
        print(f"OK {self.n:3d} {len(got[0]):>9,} {dest.relative_to(RAW).as_posix()}", flush=True)


def themes(web: Polite, date: str) -> dict[tuple[str, str], str]:
    """(選舉代碼, legislator_type_id 或 '00') → theme_id。清單存一份，重跑不再抓。"""
    out = {}
    for subj in ("C1", "C2", "T1", "T2", "V0"):
        f = RAW / f"official_{date}_list" / f"ELC_{subj}.json"
        web.save(f"list/ELC_{subj}.json", f)
        for g in json.loads(f.read_text(encoding="utf-8")):
            for t in g["theme_items"]:
                if t["vote_date"] == date and t["has_data"]:
                    key = (subj, t["legislator_type_id"] if subj in ("T1", "T2") else "00")
                    assert key not in out, f"{date} 的 {key} 有兩筆，要人工看"
                    out[key] = t["theme_id"]
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("date")
    ap.add_argument("--stage", choices=["check", "all"], default="all")
    a = ap.parse_args()
    d = a.date
    web = Polite(RAW / f"official_{d}.jsonl")
    th = themes(web, d)
    print({k: v[:8] for k, v in th.items()})
    for c in ("C1", "C2"):
        web.save(f"data/tickets/ELC/{c}/00/{th[c, '00']}/C/{ALL_TW}.json", RAW / "history" / f"{c}_{d}.json")
        web.save(f"data/profiles/ELC/{c}/00/{th[c, '00']}/C/{ALL_TW}.json", RAW / "more" / f"{c}_profiles_{d}.json")
    if a.stage == "all":
        areas = {"C1": CITIES, "C2": COUNTIES, "T1": CITIES, "T2": COUNTIES}
        for c in ("C1", "C2"):
            for pc in areas[c]:
                for kind in ("tickets", "profiles"):
                    web.save(f"data/{kind}/ELC/{c}/00/{th[c, '00']}/D/{pc}_00_000_0000.json", RAW / "town" / f"{c}_{d}" / f"{kind}_{pc}.json")
        for t in ("T1", "T2"):
            for legis in ("T1", "T2", "T3"):
                if (t, legis) not in th:
                    continue
                for pc in areas[t]:  # 沒有原住民議員選區的縣市會回 404，略過
                    for lvl in ("A", "D") if legis == "T1" else ("A",):
                        web.save(f"data/tickets/ELC/{t}/{legis}/{th[t, legis]}/{lvl}/{pc}_00_000_0000.json", RAW / "council" / f"{t}_{d}_{legis}" / f"{lvl}_{pc}.json")
        for pc in CITIES + COUNTIES:
            web.save(f"data/tickets/ELC/V0/00/{th['V0', '00']}/L/{pc}_00_000_0000.json", RAW / "village" / f"hist_{d}" / f"tickets_{pc}.json")
            web.save(f"data/profiles/ELC/V0/00/{th['V0', '00']}/D/{pc}_00_000_0000.json", RAW / "village" / f"hist_{d}" / f"profiles_{pc}.json")
    print(f"完成：這次抓 {web.n} 個檔、{web.bytes:,} bytes")


if __name__ == "__main__":
    sys.exit(main())
