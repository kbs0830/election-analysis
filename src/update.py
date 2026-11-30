"""一鍵更新：偵測中選會有沒有新的一屆 → 抓 → 清理 → 產生網站與 JSON → 驗證。

  python src/update.py --check          只看中選會有沒有我們還沒有的屆次（不抓、不改檔），有新的就用代碼 1 結束
  python src/update.py                  總統、立委、公投：抓（已抓過的檔案會跳過）→ 清理 → build_site → export_json → validate
  python src/update.py --only legislator,ref      只跑指定的幾組（president、legislator、ref、local）
  python src/update.py --local          連縣市長／議員／村里長一起跑（四年一輪，2030 才需要；步驟見 docs/ADD_ELECTION.md）
  python src/update.py --skip-fetch     不連網，用現有的原始檔重產生（改了 registry.py／notes.json 之後用）

2028 總統＋立委：中選會公布資料後直接跑 `python src/update.py` 就會自動納入（見 docs/ADD_ELECTION.md）。
"""
import argparse
import json
import subprocess
import sys
import time

import requests

from paths import ROOT

SRC = ROOT / "src"
DB = "https://db.cec.gov.tw/static"
DIST = ROOT / "dist" / "election"

# 每一組：[抓取腳本…]、[清理腳本…]。順序有關：prepare_town 要在 fetch_more／fetch_town 之後，立委、公投各自獨立。
GROUPS: dict[str, tuple[list[str], list[str]]] = {
    "president": (["fetch_more", "fetch_town"], ["prepare_town"]),
    "legislator": (["fetch_legislator"], ["prepare_legislator"]),
    "ref": (["fetch_ref"], ["prepare_ref"]),
    # 縣市長、議員、村里長：2026 起仍有一部分來自計票網站（fetch_*2026），中選會資料庫上線後可併進同一條自動流程
    "local": (["fetch_cec", "fetch_cec2026", "fetch_history", "fetch_council", "fetch_council2026", "fetch_village"], ["prepare", "analysis", "prepare_council", "prepare_village"]),
}
DEFAULT = ["president", "legislator", "ref"]


def get(url: str):
    for _ in range(3):
        try:
            r = requests.get(url, timeout=60)
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            time.sleep(2)
    raise RuntimeError(url)


def have_dates(file: str, key: str = "dates") -> set[str]:
    """我們已經有的投票日（從上次產生的 dist/election/*.json 讀）。"""
    f = DIST / file
    if not f.exists():
        return set()
    d = json.loads(f.read_text(encoding="utf-8"))
    if file == "ref.json":
        return {c["date"] for c in d["cases"]}
    return set(d[key].values())


def check_new() -> list[str]:
    """跟中選會的清單比對，回傳「中選會有資料、我們還沒有」的屆次說明。"""
    found = []
    have_p = have_dates("p.json")
    for t in get(f"{DB}/elections/list/ELC_P0.json")[0]["theme_items"]:
        if t["has_data"] and t["vote_date"] not in have_p:
            found.append(f"總統 {t['vote_date']}（{t['theme_name']}）")
    have_l = have_dates("l.json")
    for t in get(f"{DB}/elections/list/ELC_L0.json")[0]["theme_items"]:
        if t["has_data"] and t["legislator_type_id"] == "L1" and t["vote_date"] not in have_l:
            found.append(f"區域立委 {t['vote_date']}（{t['theme_name']}）")
    have_r = have_dates("ref.json")
    for c in get(f"{DB}/referendums/list/N.json")[0]["theme_items"]:
        if c["vote_date"] not in have_r:
            found.append(f"公投 {c['vote_date']} 案{c['case_no']}")
    from registry import MAYOR_CYCLES
    have_m = have_dates("m.json")
    for code in ("C1", "C2"):
        for t in get(f"{DB}/elections/list/ELC_{code}.json")[0]["theme_items"]:
            d = t["vote_date"]
            if t["has_data"] and d[:4] >= "1997" and d not in have_m and d not in {x for _, x in MAYOR_CYCLES} and not any(abs(int(d[:4]) - int(k[:4])) <= 1 for k, _ in MAYOR_CYCLES):
                found.append(f"縣市長／直轄市長 {d}（{t['theme_name']}）→ 要先在 registry.py 的 MAYOR_CYCLES 加一列")
    return sorted(set(found))


def run(script: str) -> None:
    print(f"\n=== {script} ===", flush=True)
    subprocess.run([sys.executable, "-X", "utf8", str(SRC / f"{script}.py")], cwd=SRC, check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="只偵測有沒有新的一屆")
    ap.add_argument("--only", help="只跑這幾組，逗號分隔：" + "、".join(GROUPS))
    ap.add_argument("--local", action="store_true", help="連縣市長／議員／村里長一起跑")
    ap.add_argument("--skip-fetch", action="store_true", help="不連網，只用現有原始檔重產生")
    ap.add_argument("--no-validate", action="store_true")
    a = ap.parse_args()

    if a.check:
        new = check_new()
        print("中選會有、我們還沒有的屆次：" if new else "沒有新的屆次，資料是最新的。")
        for n in new:
            print("  -", n)
        return 1 if new else 0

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
    run("export_json")
    if not a.no_validate:
        run("validate")
    print("\n完成。下一步：到 kbs0830 跑 `node scripts/sync-election.js`，看輸出的「新增了哪些屆次」，再 commit、push。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
