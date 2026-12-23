"""（已停用，2026-12-23 起改用 fetch_official.py；只留著對照開票夜快照）
（開票夜用，已不在 update.py 的流程裡：正式資料由 fetch_official.py 抓。2030 若又先出現在計票網站，照這支改。）
抓 2026 議員（直轄市議員、縣市議員）：選區（當選席次）與各鄉鎮的候選人得票。

來源：115年選舉計票資訊查詢網站。頁面網址規則（T1 = 議員候選人得票數）：
  選區頁：T1/<縣市代碼 5 碼><選區 2 碼>000 0000 000.html
  鄉鎮頁：T1/<縣市代碼 5 碼><選區 2 碼><鄉鎮 dept 3 碼>0000 000.html（同一鄉鎮若被切進多個選區，會在多個選區各有一頁）
選區與鄉鎮的對應來自網站的樹狀定義 tree-compiled.2026-local.min.json（data/raw/cec2026_tree.json）。
區域議員的選區節點型態 3、原住民選區型態 4：型態 4 只抓選區頁（算席次），不抓鄉鎮頁。
"""
import json
from concurrent.futures import ThreadPoolExecutor

import requests

from paths import RAW

B = "https://vote.cec.gov.tw/2026-local/zh-TW"
OUT = RAW / "council" / "2026"


def targets() -> list[dict]:
    t = json.loads((RAW / "cec2026_tree.json").read_text(encoding="utf-8"))
    out = []
    for k in t["_AREAROOT"]["next"]:
        county = t[k]
        c = county["serial"]["c"]
        areas = next(o["mutations"]["next"] for o in county["overrides"] if o["conditions"].get("ancestors") == ["qbd0"])
        for ak in areas:
            a = t[ak]
            typ, area = a[0], a[2]
            pre = {"rbd0": "T2", "sbd0": "T3"}.get(a[3] if typ == 4 else "", "T1")  # 平地原住民 T2、山地原住民 T3
            out.append({"county": county["zh"], "c": c, "area": area, "typ": typ, "pre": pre, "url": f"{c}{area}0000000000", "kind": "A", "town": None})
            if typ == 3:
                for tk in a[-1]:
                    n = t[tk]
                    out.append({"county": county["zh"], "c": c, "area": area, "typ": typ, "pre": pre, "url": f"{c}{area}{n[1]}0000000", "kind": "D", "town": n[2]})
    return out


def fetch(job: dict) -> str:
    dest = OUT / f"{job['kind']}_{job['pre']}_{job['url']}.html"
    if dest.exists():
        return "skip"
    r = requests.get(f"{B}/{job['pre']}/{job['url']}.html", timeout=60)
    if r.status_code != 200:
        return f"{r.status_code} {job['url']}"
    r.encoding = "utf-8"
    if job["town"] and job["town"] not in r.text:
        return f"MISMATCH {job['url']} {job['town']}"
    dest.write_text(r.text, encoding="utf-8")
    return "ok"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = targets()
    (OUT / "targets.json").write_text(json.dumps(jobs, ensure_ascii=False), encoding="utf-8")
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(fetch, jobs))
    bad = [r for r in res if r not in ("ok", "skip")]
    print("pages", len(jobs), "ok", len(jobs) - len(bad), "problems", len(bad))
    for b in bad[:15]:
        print(" ", b)


if __name__ == "__main__":
    main()
