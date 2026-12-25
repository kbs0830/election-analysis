"""獨立版網頁 → deploy/public/（election.kbs0830.com 的部署內容）。只產生檔案，不部署。

跟 site/ 的差別：
  - 不放 template.html、多 _headers（安全標頭）、head 加 canonical 與 og、頁尾加製作者連結
  - 資料切小：data/<檔名>.js 只留縣市摘要，data/<檔名>/<縣市代碼>.js 是一個縣市的鄉鎮資料，data/<檔名>/all.js 是全部縣市（「全台鄉鎮」用）
    （site/ 維持整包，雙擊就能開；同一份網頁程式，有 window.CUT 才會去抓切片）
  - 每個資料檔的 SHA-256 寫進頁面，瀏覽器下載時會核對，不符就不用；data/meta.json 是同一份雜湊加上程式版本，給人核對線上檔案用
用法：python src/make_public.py，再到 deploy/ 跑 `npx wrangler@4 deploy`（會直接更新線上網站，不會自動執行）
"""
import base64
import copy
import hashlib
import json
import shutil
from urllib.parse import quote

import slices
from datasets import DIST
from paths import ROOT

SITE, DEPLOY = ROOT / "site", ROOT / "deploy"
URL = "https://election.kbs0830.com/"
HEAD = f"""<link rel="canonical" href="{URL}">
<link rel="icon" href="data:,">
<meta property="og:title" content="台灣選舉地圖">
<meta property="og:type" content="website">
<meta property="og:url" content="{URL}">
"""
CREDIT = '<br>製作：<a href="https://kbs0830.com">PINGWEI LI（kbs0830.com）</a>'
BASE = ("geo", "data")  # 頁面一開始就要的檔
DATASET_JS = {"legislator": "l", "council": "c", "village": "v", "ref": "ref"}  # site/data 的檔名 → dist 的檔名


# ---------- 切片 ----------
def read_js(text: str) -> tuple[str, dict]:
    var, body = text.split("=", 1)
    return var, json.loads(body.rstrip().rstrip(";"))


def cut_dataset(x: dict) -> tuple[dict, dict]:
    summary, parts = slices.cut(x)
    return {**summary, "town": {}, "tname": {}}, parts


def cut_cycles(cycles: dict) -> dict:
    """{輪次: {縣市: 鄉鎮}} 清空，換成 {縣市: {輪次: 鄉鎮}}。"""
    parts: dict = {}
    for cy, by in cycles.items():
        for county, t in by.items():
            parts.setdefault(county, {})[cy] = t
        cycles[cy] = {}
    return parts


def cut_all(files: dict[str, dict]) -> tuple[dict[str, dict], dict[str, dict[str, dict]]]:
    """{檔名: 整包} → ({檔名: 摘要}, {切片名: {縣市: 鄉鎮資料}})。網頁裡的 PUTTERS 是反過來拼回去。"""
    base, parts = copy.deepcopy(files), {}
    parts["geo"] = base["geo"]["town"]
    base["geo"]["town"] = {c: {"t": {k: {"n": v["n"]} for k, v in g["t"].items()}} for c, g in parts["geo"].items()}  # 地名留著：搜尋與檢查網址要用
    for k in ("M", "P"):
        base["data"][k], parts[k.lower()] = cut_dataset(base["data"][k])
    for name in DATASET_JS:
        base[name], parts[DATASET_JS[name]] = cut_dataset(base[name])
    parts["swing"], parts["split"] = {}, {}
    for ds, x in base["swing"]["ds"].items():
        for county, t in cut_cycles(x["town"]).items():
            parts["swing"].setdefault(county, {})[ds] = t
    for i, p in enumerate(base["split"]["pairs"]):
        towns = {cy: x["town"] for cy, x in p["cycles"].items()}
        for county, t in cut_cycles(towns).items():
            parts["split"].setdefault(county, {})[str(i)] = t
        for cy, x in p["cycles"].items():
            x["town"] = towns[cy]
    parts["carto"] = {"*": base["geo-cartogram"].pop("nation")}  # 全台鄉鎮的形狀，只有「全台鄉鎮」會用
    return base, parts


def merge_all(base: dict, parts: dict) -> dict:
    """切片拼回整包，用來確認沒有缺漏。"""
    out = copy.deepcopy(base)
    out["geo"]["town"] = parts["geo"]
    for box, key, name in ((out["data"], "M", "m"), (out["data"], "P", "p"), *((out, k, v) for k, v in DATASET_JS.items())):
        box[key] = slices.merge({k: v for k, v in box[key].items() if k not in ("town", "tname")}, parts[name])
    for county, by in parts["swing"].items():
        for ds, x in by.items():
            for cy, t in x.items():
                out["swing"]["ds"][ds]["town"][cy][county] = t
    for county, by in parts["split"].items():
        for i, x in by.items():
            for cy, t in x.items():
                out["split"]["pairs"][int(i)]["cycles"][cy]["town"][county] = t
    out["geo-cartogram"]["nation"] = parts["carto"]["*"]
    return out


def check_dist(files: dict[str, dict]) -> str:
    """跟 dist/election 的 meta.json 對：dist 的檔案雜湊要相符，內容要跟這裡用的一樣。GitHub 上沒有 dist，就略過。"""
    if not (DIST / "meta.json").exists():
        return "沒有 dist，略過跟 meta.json 的核對"
    want = slices.read(DIST / "meta.json")["sha256"]
    # 立委、議員、村里長在 site/data 裡政黨清單叫 P，另外多帶政黨色
    plain = {v: {("parties" if k == "P" else k): y for k, y in files[n].items() if k != "colors"} for n, v in DATASET_JS.items()}
    plain |= {k.lower(): {"parties": files["data"]["P_"], **files["data"][k]} for k in ("M", "P")}
    plain |= {n: files[n] for n in ("swing", "split", "spatial", "geo-cartogram")} | {"geo-town": {"town": files["geo"]["town"]}}
    for name, x in plain.items():
        f = DIST / f"{name}.json"
        if hashlib.sha256(f.read_bytes()).hexdigest() != want[f.name]:
            raise SystemExit(f"{f.name} 跟 meta.json 的 sha256 不符，先重跑 update.py --skip-fetch")
        if slices.read(f) != x:
            raise SystemExit(f"site/data 的 {name} 跟 dist 不同，先重跑 update.py --skip-fetch")
    return f"{len(plain)} 份資料跟 meta.json 的 sha256 相符"


# ---------- 頁面 ----------
def dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def sri(b: bytes) -> str:
    return base64.b64encode(hashlib.sha256(b).digest()).decode()


def page(html: str, sums: dict[str, str]) -> str:
    cut = "<script>window.CUT=" + dump({"code": slices.COUNTY_CODE, "sha": sums}) + "</script>\n"
    marks = [("<style>", HEAD + "<style>"), ("</footer>", CREDIT + "</footer>")]
    for i, n in enumerate(BASE):
        tag = f'<script src="data/{n}.js"></script>'
        marks.append((tag, ("" if i else cut) + f'<script src="data/{n}.js?v={quote(sums[n][:8], safe="")}" integrity="sha256-{sums[n]}"></script>'))
    for mark, new in marks:
        if html.count(mark) != 1:
            raise SystemExit(f"index.html 裡的 {mark} 應該剛好 1 個")
        html = html.replace(mark, new)
    return html


def twins() -> dict[str, bytes]:
    """投票雙胞胎：獨立一頁加一個資料檔，不影響首頁。資料檔的雜湊寫進頁面。"""
    data = (SITE / "twins-data.js").read_bytes()
    s = sri(data)
    html = (SITE / "twins.html").read_text(encoding="utf-8")
    head = f'<link rel="canonical" href="{URL}twins">\n<link rel="icon" href="data:,">\n'
    tag = '<script src="twins-data.js"></script>'
    for mark, new in (("<style>", head + "<style>"), ("</footer>", CREDIT + "</footer>"),
                      (tag, f'<script src="twins-data.js?v={quote(s[:8], safe="")}" integrity="sha256-{s}"></script>')):
        if html.count(mark) != 1:
            raise SystemExit(f"twins.html 裡的 {mark} 應該剛好 1 個")
        html = html.replace(mark, new)
    return {"twins.html": html.encode(), "twins-data.js": data}


def village() -> dict[str, bytes]:
    """村里地圖：獨立一頁，一個縣市兩個資料檔，點了才載入。每個檔的雜湊寫進頁面。"""
    files = {f"village/{f.name}": f.read_bytes() for f in sorted((SITE / "village").glob("*.js"))}
    if set(files) != {f"village/{c}{r}.js" for c in slices.COUNTY_CODE.values() for r in ("", "-r")}:
        raise SystemExit(f"村里資料應該是 {len(slices.COUNTY_CODE)} 個縣市各兩個檔，實際 {len(files)} 個，先跑 build_village_site.py")
    html = (SITE / "village.html").read_text(encoding="utf-8")
    head = f'<link rel="canonical" href="{URL}village">\n<link rel="icon" href="data:,">\n'
    sha = "<script>window.SHA=" + dump({n[8:-3]: sri(b) for n, b in files.items()}) + "</script>\n"
    for mark, new in (("<style>", head + "<style>"), ("</footer>", CREDIT + "</footer>"), ("<script>\nconst $=", sha + "<script>\nconst $=")):
        if html.count(mark) != 1:
            raise SystemExit(f"village.html 裡的 {mark} 應該剛好 1 個")
        html = html.replace(mark, new)
    return {"village.html": html.encode(), **files}


def main() -> None:
    texts = {f.stem: f.read_text(encoding="utf-8") for f in sorted((SITE / "data").glob("*.js"))}
    var = {n: read_js(t)[0] for n, t in texts.items()}
    files = {n: read_js(t)[1] for n, t in texts.items()}
    note = check_dist(files)
    base, parts = cut_all(files)
    if merge_all(base, parts) != files:
        raise SystemExit("切片拼回去跟整包不同")
    out = {n: f"{var[n]}={dump(x)};" for n, x in base.items()}
    for name, by in parts.items():
        if name != "geo":  # 全台鄉鎮用變形地圖那份的形狀，不用各縣市的鄉鎮界線
            out[f"{name}/all"] = f'PUT("{name}",{dump(by)});'
        out |= {f"{name}/{slices.COUNTY_CODE[c]}": f'PUT("{name}",{dump({c: x})});' for c, x in by.items() if c != "*"}
    public = DEPLOY / "public"
    shutil.rmtree(public, ignore_errors=True)  # 這支程式自己產生的資料夾
    raw = {n: t.encode() for n, t in out.items()}
    for n, b in raw.items():
        (public / "data" / n).parent.mkdir(parents=True, exist_ok=True)
        (public / "data" / f"{n}.js").write_bytes(b)
    sums = {n: sri(b) for n, b in raw.items()}
    (public / "index.html").write_bytes(page((SITE / "index.html").read_text(encoding="utf-8"), sums).encode())
    (public / "_headers").write_bytes((DEPLOY / "_headers").read_text(encoding="utf-8").encode())
    for n, b in {**twins(), **village()}.items():
        (public / n).parent.mkdir(parents=True, exist_ok=True)
        (public / n).write_bytes(b)
    slices.dump(public / "data" / "meta.json", {**slices.source(), "sha256": {f"{n}.js": hashlib.sha256(b).hexdigest() for n, b in raw.items()}})
    print(f"deploy/public：index.html、twins.html、village.html、_headers、{len(raw)} 個資料檔（{note}）")


if __name__ == "__main__":
    main()
