"""一鍵更新：偵測中選會有沒有新的一屆 → 抓 → 清理 → 產生網站與 JSON → 驗證。

  python src/update.py --check          只看中選會有沒有我們還沒有的屆次（不抓、不改檔），有新的就用代碼 3 結束
  python src/update.py                  總統、立委、公投：抓（已抓過的檔案會跳過）→ 清理 → build_site → export_json → validate
  python src/update.py --only legislator,ref      只跑指定的幾組（president、legislator、ref、local）
  python src/update.py --local          連縣市長／議員／村里長一起跑（四年一輪，2030 才需要；步驟見 docs/ADD_ELECTION.md）
  python src/update.py --jobs 1         產生資料時一支一支跑（預設最多同時 4 支，先後順序寫在 AFTER）
  python src/update.py --skip-fetch     不連網，用現有的原始檔重產生（改了 registry.py／notes.json 之後用）

2028 總統＋立委：中選會公布資料後直接跑 `python src/update.py` 就會自動納入（見 docs/ADD_ELECTION.md）。
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

import requests

from datasets import CONFIG, DATASETS, DIST
from paths import PROCESSED, ROOT

SRC = ROOT / "src"
DB = "https://db.cec.gov.tw/static"

# 每一組：[抓取腳本…]、[清理腳本…]。順序有關：prepare_town 要在 fetch_more／fetch_town 之後，立委、公投各自獨立。
# 組別定義在 config/datasets.json 的 groups（縣市長、議員、村里長那組叫 local）
GROUPS: dict[str, tuple[list[str], list[str]]] = {n: (g["fetch"], g["prepare"]) for n, g in CONFIG["groups"].items()}
unknown = {d['group'] for d in DATASETS} - set(GROUPS)
assert not unknown, f"config/datasets.json 的 group 不在 GROUPS：{unknown}"
DEFAULT = CONFIG["defaultGroups"]


# build_site 之後的每一支要等哪幾支先跑完（照每支實際讀、寫的檔案排的）；沒有互相等的會同時跑。這次沒有要跑的，等它的人就用舊的輸出。
AFTER: dict[str, tuple[str, ...]] = {
    "swing": (), "cartogram": (), "spatial_econ": (), "build_seats": (), "build_village_geo": (), "admin_history": (),
    "build_twins": ("cartogram",), "trajectory": ("cartogram", "admin_history"), "bym2": ("cartogram",), "build_referendum": ("cartogram",), "build_local": ("cartogram",),
    "build_station": ("cartogram",), "build_scenario": ("cartogram", "build_seats"), "build_needle": (),
    "build_village_lisa": ("build_village_geo",), "build_village_site": ("build_village_geo", "build_village_lisa", "cartogram"),
    "build_cliffs": ("build_village_geo", "cartogram"), "build_causal": ("cartogram",), "build_personal": (), "build_turf": ("build_village_geo",), "build_drift": ("build_personal",), "build_runoff": ("build_personal",),
    "build_turnout": ("build_village_site", "build_station", "build_referendum", "cartogram"), "build_search": ("build_profile",), "build_gender": ("cartogram",), "build_careers": (), "build_third": ("cartogram", "build_seats"), "build_sntv": (),
    "build_bellwether": ("build_village_site", "cartogram"), "build_flow": ("build_village_site", "cartogram"),
    "build_profile": ("admin_history", "build_village_site", "build_twins", "build_bellwether", "build_flow", "trajectory", "bym2", "build_referendum", "build_personal", "build_turf", "build_drift", "build_runoff", "build_turnout", "build_gender", "build_careers", "build_third", "build_sntv"),
}
AFTER["export_json"] = tuple(AFTER)  # 最後自己跑：它用 git status 記下有沒有還沒提交的修改，別支寫檔寫到一半會被當成修改


def get(url: str):
    for _ in range(3):
        try:
            r = requests.get(url, timeout=60)
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            time.sleep(2)
    raise RuntimeError(url)


SITE_JS = {"C": "council.js", "V": "village.js", "L": "legislator.js", "R": "ref.js"}  # 其他（縣市長、總統）在 data.js


def case_key(date: str, no, kind: str) -> tuple[str, int, str]:
    """公投的一案：同一天可以有很多案，修憲複決（A）與全國性公投（N）的案號各自編。"""
    return date, int(no), kind


def have(d: dict) -> set:
    """我們已經有的投票日；公投是已經有的案（case_key）。從上次產生的 dist/election/<file>.json 讀。"""
    f = DIST / f"{d['file']}.json"
    if f.exists():
        x = json.loads(f.read_text(encoding="utf-8"))
    else:  # 沒有 dist（例如 GitHub Actions）就看進 git 的網頁資料
        text = (ROOT / "site" / "data" / SITE_JS.get(d["id"], "data.js")).read_text(encoding="utf-8")
        x = json.loads(text[text.index("=") + 1:].rstrip(";\n"))
        x = x if d["id"] in SITE_JS else x[d["id"]]
    return {case_key(c["date"], c["no"], c["type"]) for c in x["cases"]} if d["kind"] == "referendum" else set(x["dates"].values())


def check_new() -> list[str]:
    """跟中選會的清單比對（偵測規則寫在 config/datasets.json 的 detect），回傳「中選會有資料、我們還沒有」的屆次說明。"""
    from registry import MAYOR_CYCLES

    found = []
    for d in DATASETS:
        det = d.get("detect")
        if not det:
            continue
        got = have(d)
        for url in det["urls"]:
            for t in get(f"{DB}/{url}")[0]["theme_items"]:
                if any(t.get(k) != v for k, v in det["where"].items()):
                    continue
                date = t["vote_date"]
                if (case_key(date, t["case_no"], t["case_type"]) if d["kind"] == "referendum" else date) in got or int(date[:4]) < det.get("minYear", 0):
                    continue
                if d["cycles"] == "mayor":  # 登記過的輪次（同年或差一年內）不算新
                    if date in {x for _, x in MAYOR_CYCLES} or any(abs(int(date[:4]) - int(k[:4])) <= 1 for k, _ in MAYOR_CYCLES):
                        continue
                what = f"{'修憲複決' if t['case_type'] == 'A' else ''}案{t['case_no']}" if d["kind"] == "referendum" else f"（{t['theme_name']}）"
                hint = f" → {det['hint']}" if det.get("hint") else ""
                found.append(f"{det['label']} {date}{' ' if d['kind'] == 'referendum' else ''}{what}{hint}")
    return sorted(set(found))


def run(script: str) -> None:
    print(f"\n=== {script} ===", flush=True)
    subprocess.run([sys.executable, "-X", "utf8", str(SRC / f"{script}.py")], cwd=SRC, check=True)


def run_all(names: list[str], jobs: int, after: dict[str, tuple[str, ...]] = AFTER, one=None) -> None:
    """照 AFTER 的先後順序跑，最多同時 jobs 支；排在前面的先開始。每支的訊息等它跑完再一起印，才不會混在一起。
    有一支失敗就不再開新的，等已經在跑的結束後丟出錯誤。"""
    def script(name: str) -> str:
        r = subprocess.run([sys.executable, "-X", "utf8", str(SRC / f"{name}.py")], cwd=SRC, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")
        if r.returncode:
            raise RuntimeError(f"{name} 失敗（{r.returncode}）\n{r.stdout}")
        return r.stdout

    one, left, done, busy, bad = one or script, list(names), set(), {}, None
    with ThreadPoolExecutor(jobs) as pool:
        while busy or (left and not bad):
            for n in [n for n in left if all(d in done or d not in names for d in after[n])][:0 if bad else jobs - len(busy)]:
                left.remove(n)
                busy[pool.submit(one, n)] = n, time.time()
            if not busy:
                raise RuntimeError(f"互相等，跑不下去：{left}")
            for f in wait(busy, return_when=FIRST_COMPLETED).done:
                n, t = busy.pop(f)
                if e := f.exception():
                    bad = bad or e
                    continue
                done.add(n)
                print(f"\n=== {n}（{time.time() - t:.0f} 秒）===\n{f.result() or ''}", flush=True)
    if bad:
        raise bad


def stale_demographics(f: Path) -> bool:
    """沒有這個檔，或是舊版、少了後來加的欄位，就要重做。"""
    if not f.exists():
        return True
    with open(f, encoding="utf-8-sig", newline="") as g:
        return not {"income_median", "indigenous", "young", "move"} <= set(next(csv.reader(g), []))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="只偵測有沒有新的一屆")
    ap.add_argument("--only", help="只跑這幾組，逗號分隔：" + "、".join(GROUPS))
    ap.add_argument("--local", action="store_true", help="連縣市長／議員／村里長一起跑")
    ap.add_argument("--skip-fetch", action="store_true", help="不連網，只用現有原始檔重產生")
    ap.add_argument("--no-validate", action="store_true")
    ap.add_argument("--jobs", type=int, default=max(1, min(4, (os.cpu_count() or 1) // 2)), help="產生資料時最多同時跑幾支；1＝一支一支來")
    a = ap.parse_args()

    if a.check:
        new = check_new()
        print("中選會有、我們還沒有的屆次：" if new else "沒有新的屆次，資料是最新的。")
        for n in new:
            print("  -", n)
        return 3 if new else 0  # 不用 1：程式出錯也是 1，排程要分得出來

    names = a.only.split(",") if a.only else DEFAULT + (["local"] if a.local else [])
    bad = [n for n in names if n not in GROUPS]
    if bad:
        ap.error(f"不認得的組別：{bad}（可用：{', '.join(GROUPS)}）")
    for n in names:
        fetch, prep = GROUPS[n]
        if not a.skip_fetch:
            for s in fetch:
                run(s)
        for s in prep:
            run(s)
    run("build_site")
    ages = [PROCESSED.parent / "raw" / "demographics" / f"age_{m}.csv" for m in (10412, 10812)]
    if not a.skip_fetch and not all(f.exists() for f in ages):  # 軌道通車頁後來才加的兩個年份
        run("fetch_demographics")
    if stale_demographics(PROCESSED / "demographics.csv"):  # 人口、教育、所得是固定年度，有了就不重抓
        if not a.skip_fetch:
            run("fetch_demographics")
        run("prepare_demographics")
    # 同時可以開始時，排前面的先跑：後面還有很多支在等的、跑最久的放前面
    todo = ["cartogram", "build_seats", "swing", "spatial_econ", "build_twins"]
    if (PROCESSED.parent / "raw" / "village_geo").exists():  # 村里界約 50 MB，要先手動跑 fetch_village_map.py
        todo = ["build_village_geo", "build_village_lisa", "admin_history", "build_village_site", "build_flow", "build_bellwether", *todo, "trajectory"]
    if not stale_demographics(PROCESSED / "demographics.csv"):  # 沒有原住民、遷徙的原始檔時少這幾欄，社經模型頁就沿用舊的
        todo += ["build_needle", *(["build_causal"] if all(f.exists() for f in ages) else []), "build_cliffs", "bym2", "build_referendum", "build_local", "build_station", "build_scenario", "build_personal", "build_turf", "build_drift", "build_runoff", "build_turnout", "build_gender", "build_careers", "build_third", "build_sntv", "build_profile", "build_search"]
    run_all([*todo, "export_json"], a.jobs)
    if not a.no_validate:
        run("validate")
    print("\n完成。下一步：對一下上面的摘要，commit、push，再更新 election.kbs0830.com（步驟見 README.md）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
