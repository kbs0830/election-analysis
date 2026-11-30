"""資料集與政黨的唯一定義（讀 config/datasets.json）。網站端讀的是同一份（sync-election.js 複製過去）。

新增一種選舉先看 docs/ADD_ELECTION.md；欄位意義：
  id／label／file   網站上的代號、名稱、public/election/<file>.json
  kind              網站怎麼畫：candidate（有候選人姓名）、party（只有政黨）、referendum（同意／不同意）
  builder           build_site.py 裡用哪個函式組資料（BUILDERS 的 key）
  cycles            輪次怎麼分：mayor（registry.py 的 MAYOR_CYCLES）、year（投票日的年份）、case（公投，一案一輪）
  group             update.py 的哪一組負責抓與清理
  detect            update.py --check 怎麼偵測中選會有沒有新的一屆（沒有就不偵測）
  turnoutRange／exactSums／metrics   色階範圍、validate 要不要求縣市＝鄉鎮加總、地圖上可選的指標
"""
import json

from paths import ROOT

CONFIG_FILE = ROOT / "config" / "datasets.json"
DIST = ROOT / "dist" / "election"  # 產生給網站的 JSON（build_site／export_json／validate 都讀寫這裡）
CONFIG = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
DATASETS: list[dict] = CONFIG["datasets"]
BY_ID: dict[str, dict] = {d["id"]: d for d in DATASETS}
PARTY_COLOR: dict[str, str] = CONFIG["parties"]["color"]
PARTY_SHORT: dict[str, str] = CONFIG["parties"]["short"]
FALLBACK_COLOR: str = CONFIG["parties"]["fallbackColor"]

KINDS = {"candidate", "party", "referendum"}
CYCLE_RULES = {"mayor", "year", "case"}


def of_kind(kind: str) -> list[dict]:
    return [d for d in DATASETS if d["kind"] == kind]


def of_builder(builder: str) -> list[dict]:
    return [d for d in DATASETS if d["builder"] == builder]


def problems() -> list[str]:
    """設定檔本身有沒有寫錯（validate.py 會跑）。"""
    out = []
    ids = [d["id"] for d in DATASETS]
    if len(set(ids)) != len(ids):
        out.append(f"datasets.json：id 重複 {ids}")
    files = [d["file"] for d in DATASETS]
    if len(set(files)) != len(files):
        out.append(f"datasets.json：file 重複 {files}")
    for d in DATASETS:
        for k in ("id", "label", "file", "kind", "builder", "cycles", "group", "turnoutRange", "metrics"):
            if k not in d:
                out.append(f"datasets.json {d.get('id')}：缺 {k}")
        if d.get("kind") not in KINDS:
            out.append(f"datasets.json {d['id']}：kind 要是 {sorted(KINDS)}")
        if d.get("cycles") not in CYCLE_RULES:
            out.append(f"datasets.json {d['id']}：cycles 要是 {sorted(CYCLE_RULES)}")
        if d.get("kind") != "referendum" and not d.get("metrics"):
            out.append(f"datasets.json {d['id']}：沒有 metrics")
        mids = [m["id"] for m in d.get("metrics", [])]
        if len(set(mids)) != len(mids):
            out.append(f"datasets.json {d['id']}：metrics 的 id 重複")
    return out
