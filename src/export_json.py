"""build_site.py 之後的收尾：產生網站要的另外三個檔（資料集 JSON 與地圖界線 build_site.py 已經寫好）。

輸出到 dist/election/：
  nominal.json    名義換黨說明 {輪次: {縣市: 說明}}（來自 config/notes.json 的 nominal）
  meta.json       {generated, files, datasets, countyOnly, caveats}：資料版本、每個資料集的屆數與起訖年、頁面註記
                  再加 schemaVersion、sourceCommit（產生資料的程式版本）、sourceDirty、sha256（每個檔）、counties（縣市代碼）
  summary/、by-county/、SHA256SUMS   切片與雜湊，見 slices.py
  datasets.json   網站用的資料集定義（config/datasets.json 去掉 Python 才用的欄位）；kbs0830 的 sync-election.js 會複製到 src/lib/election/

用法：python src/export_json.py   （先跑 build_site.py）
"""
import hashlib
import json
from datetime import date

import slices
from datasets import BY_ID, CONFIG, DATASETS, DIST
from paths import ROOT
from registry import nominal_notes

# 網站不需要的欄位（Python 流程用的）
SCHEMA_VERSION = 1  # 既有欄位或記錄形狀改了、網站程式要跟著改時才加 1；只多出新欄位或新檔不用
PY_ONLY = {"builder", "group", "detect", "exactSums"}


def write(name: str, obj: dict) -> None:
    (DIST / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def web_config() -> dict:
    return {
        "parties": CONFIG["parties"],
        "vocab": CONFIG["vocab"],
        "datasets": [{k: v for k, v in d.items() if k not in PY_ONLY} for d in DATASETS],
    }


def dataset_info(d: dict) -> dict:
    """第一年、最後一年與屆數：網站頁面的說明文字（「1996–2028」）從這裡讀，不手寫。"""
    x = json.loads((DIST / f"{d['file']}.json").read_text(encoding="utf-8"))
    dates = [c["date"] for c in x["cases"]] if d["kind"] == "referendum" else list(x["dates"].values())
    dates.sort()
    return {"n": len(dates), "first": int(dates[0][:4]), "last": int(dates[-1][:4])}


def county_only(x: dict) -> dict[str, list[str]]:
    """有縣市層級、但整個縣市沒有鄉鎮資料的：{輪次: [縣市]}（中選會的鄉鎮檔不完整，所以不收）。網站用它寫「沒有鄉鎮資料」。"""
    out = {}
    for cy in x["cycles"]:
        lost = sorted(c for c in x["nat"][cy] if not x["town"].get(c, {}).get(cy))
        if lost:
            out[cy] = lost
    return out


def main() -> None:
    notes = json.loads((ROOT / "config" / "notes.json").read_text(encoding="utf-8"))
    write("nominal.json", nominal_notes())
    write("datasets.json", web_config())
    files = {f.name: f.stat().st_size for f in sorted(DIST.glob("*.json")) if f.name != "meta.json"}
    info = {d["id"]: dataset_info(d) for d in DATASETS if (DIST / f"{d['file']}.json").exists()}
    only = {d["id"]: county_only(json.loads((DIST / f"{d['file']}.json").read_text(encoding="utf-8"))) for d in DATASETS if d["id"] in info and d["kind"] != "referendum"}
    # 網站裡的 datasets.json 是複製過去的；hash 讓網站端測試抓得到「沒同步」或「被手改」
    config_hash = hashlib.sha1((DIST / "datasets.json").read_text(encoding="utf-8").encode()).hexdigest()
    slices.write_slices(DIST)
    write("meta.json", {"schemaVersion": SCHEMA_VERSION, **slices.source(), "generated": date.today().isoformat(), "configHash": config_hash, "files": files, "datasets": info, "countyOnly": {k: v for k, v in only.items() if v}, "caveats": notes.get("caveats", []), "counties": slices.COUNTY_CODE, "sha256": slices.hashes(DIST)})
    slices.write_sums(DIST)
    for n, size in files.items():
        print(f"{n:16s} {size / 1024:7.0f} KB")
    assert set(info) <= set(BY_ID)


if __name__ == "__main__":
    main()
