"""獨立版網頁 → deploy/public/（election.kbs0830.com 的部署內容）。只產生檔案，不部署。

跟 site/ 的差別：
  - 不放 template.html、多 _headers（安全標頭）、head 加 canonical 與 og、頁尾加製作者連結；另外產生 robots.txt 與 sitemap.xml
  - 資料切小：data/<檔名>.js 只留縣市摘要，data/<檔名>/<縣市代碼>.js 是一個縣市的鄉鎮資料，data/<檔名>/all.js 是全部縣市（「全台鄉鎮」用）
    （site/ 維持整包，雙擊就能開；同一份網頁程式，有 window.CUT 才會去抓切片）
  - en/ 是英文版：同一份網頁換掉句子（src/i18n.py），資料檔共用，地名與政黨由 en/names.js 在畫面上換
  - 每個資料檔的 SHA-256 寫進頁面，瀏覽器下載時會核對，不符就不用；data/meta.json 是同一份雜湊加上程式版本，給人核對線上檔案用
用法：python src/make_public.py，再到 deploy/ 跑 `npx wrangler@4 deploy`（會直接更新線上網站，不會自動執行）
"""
import base64
import copy
import hashlib
import html as htmllib
import json
import re
import shutil
import subprocess
from datetime import date, timedelta
from urllib.parse import quote

import i18n
import open_data
import slices
from datasets import DIST
from paths import ROOT

SITE, DEPLOY = ROOT / "site", ROOT / "deploy"
URL = "https://election.kbs0830.com/"
NAME = "台灣選舉地圖"
REPO = "https://github.com/kbs0830/election-analysis"
PAGES = {"index.html": "", "twins.html": "twins", "seats.html": "seats", "village.html": "village", "bellwether.html": "bellwether", "flow.html": "flow", "history.html": "history", "model.html": "model", "redraw.html": "redraw", "referendum.html": "referendum", "profile.html": "profile", "catalog.html": "catalog", "local-power.html": "local-power", "stations.html": "stations", "scenario.html": "scenario", "needle.html": "needle", "cliffs.html": "cliffs", "causal.html": "causal", "personal-vote.html": "personal-vote", "turf.html": "turf", "drift.html": "drift", "runoff.html": "runoff", "turnout.html": "turnout", "gender.html": "gender", "careers.html": "careers", "third-party.html": "third-party", "sntv-game.html": "sntv-game"}  # 檔名 → 網址路徑，也是 sitemap 的內容
CREDIT = ('<br>製作：<a href="https://kbs0830.com">PINGWEI LI（kbs0830.com）</a> · <a href="https://kbs0830.com/tools">其他工具</a> · <a href="https://kbs0830.com/privacy">隱私權</a> · <a href="https://kbs0830.com/terms">使用條款</a> · <a href="https://kbs0830.com/license">授權與來源</a> · <a href="https://github.com/kbs0830/election-analysis/blob/main/SOURCES.md" rel="noopener" target="_blank">資料清冊</a>'
          # 下面這兩句要跟程式一致，tests/e2e 的 test_privacy_note_is_true 會實際檢查
          '<br>隱私：按過「深色模式」或「色盲友善」後，這兩個設定會記在你自己的瀏覽器裡，不會傳出去；除此之外不存東西，也不用 cookie。'
          '這個網站沒有自己的訪客統計，也不載入別人的統計程式；網站放在 Cloudflare，它會像一般主機一樣處理連線紀錄（例如 IP 位址）。'
          '<br>合規說明：本站僅整理中選會已公布之歷史公開資料，不做民調亦不提供選前預測；請勿於台灣法定選舉投票日前 10 日內以本站模擬工具搭配民調對外發布或轉傳（公職人員選舉罷免法第 53 條）。候選人姓名、政黨與性別均取自中選會公開資料（個資法第 19 條），不公開出生日期或聯絡方式；如需更正請依<a href="https://kbs0830.com/privacy#choices">隱私權頁聯絡方式</a>告知。')
OGDL = "https://data.gov.tw/license"
CREDIT_EN = ('<br>Made by <a href="https://kbs0830.com">PINGWEI LI (kbs0830.com)</a> · <a href="https://kbs0830.com/en/tools">Other tools</a> · <a href="https://kbs0830.com/en/privacy">Privacy</a> · <a href="https://kbs0830.com/en/terms">Terms</a> · <a href="https://kbs0830.com/en/license">Licenses</a> · <a href="https://github.com/kbs0830/election-analysis/blob/main/SOURCES.md" rel="noopener" target="_blank" hreflang="zh-Hant">Data sources (Chinese)</a>'
             '<br>English edition: place names are the official romanisation by the Ministry of the Interior. Villages abolished before 2024 are not in its list, so those are plain Hanyu Pinyin. Party names, referendum questions and all other text are my own translation; the Chinese original prevails. Names of most candidates and small parties have no official English form and stay in Chinese.'
             '<br>Privacy: if you use “Dark mode” or “Colour-blind friendly”, those two settings are kept in your own browser and never sent anywhere. Nothing else is stored and no cookies are used. '
             'This site has no visitor statistics of its own and loads none from others. It is hosted on Cloudflare, which processes connection records (such as IP addresses) like any web host.'
             '<br>Compliance: this site presents only historical official CEC results, conducts no opinion polls, and makes no pre-election forecasts; do not use its simulators with poll figures to publish or circulate projections during Taiwan’s statutory 10-day pre-election blackout period. Public-office candidate names, party labels, and gender are reproduced from official CEC public records for statistical research (Taiwan PDPA Art. 19) with no dates of birth or contact details published; for corrections see <a href="https://kbs0830.com/en/privacy#choices">Privacy contact</a>.')
AUTHOR = {"@type": "Person", "name": "PINGWEI LI", "url": "https://kbs0830.com"}
SOURCES = [("中央選舉委員會", "選舉資料庫(含選舉區資料)", 13119), ("內政部", "鄉鎮市區界線(TWD97經緯度)", 7441), ("內政部國土測繪中心", "村里界圖(TWD97經緯度)", 7438)]
SOURCES_EN = [("Central Election Commission", "Election database (with constituencies)"), ("Ministry of the Interior", "Township boundaries (TWD97)"), ("National Land Surveying and Mapping Center", "Village boundaries (TWD97)")]
NAME_EN = "Taiwan Election Map"
LANG = "zh"  # 正在產生哪一種語言，build() 會切換
TABLE: i18n.Table | None = None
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

# 資料集的 creator；Google 只收 Person 與 Organization，不收更細的 GovernmentOrganization
OFFICE = {"中央選舉委員會": "https://www.cec.gov.tw/", "內政部": "https://www.moi.gov.tw/", "內政部國土測繪中心": "https://www.nlsc.gov.tw/"}


# ---------- 頁面 ----------
def dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def sri(b: bytes) -> str:
    return base64.b64encode(hashlib.sha256(b).digest()).decode()


def source(name: str) -> str:
    """site/ 裡的網頁或程式，英文版是翻好的。"""
    text = (SITE / name).read_text(encoding="utf-8")
    if LANG == "zh":
        return text
    return i18n.translate(text, TABLE, name) if name.endswith(".html") else i18n.translate_js(text, TABLE, name)


def json_ld_en(name: str, title: str, desc: str) -> dict:
    url, home = URL + "en/" + PAGES[name], URL + "en/"
    base = {"name": title, "description": desc, "url": url, "inLanguage": "en", "author": AUTHOR, "image": URL + "og-en.png"}
    if name != "index.html":
        return {"@context": "https://schema.org", "@type": "WebPage", **base, "isPartOf": {"@type": "WebApplication", "@id": home + "#app", "name": NAME_EN, "url": home}}
    return {"@context": "https://schema.org", "@graph": [
        {"@type": "WebApplication", "@id": home + "#app", **base, "name": NAME_EN, "applicationCategory": "EducationalApplication", "operatingSystem": "Any",
         "browserRequirements": "Requires JavaScript", "isAccessibleForFree": True, "offers": {"@type": "Offer", "price": 0, "priceCurrency": "TWD"}},
        {"@type": "Dataset", "@id": home + "#data", "name": "Taiwan election and referendum results (counties, townships, villages)", "description": desc + " Compiled by an individual, not an official publication; the Central Election Commission’s announcements prevail.",
         "url": url, "inLanguage": "en", "creator": AUTHOR, "license": OGDL, "isAccessibleForFree": True, "temporalCoverage": "1995/2026",
         "spatialCoverage": {"@type": "Place", "name": "Taiwan"}, "variableMeasured": ["vote share", "turnout", "margin", "referendum yes share"],
         "isBasedOn": [{"@type": "Dataset", "name": n, "description": f"Open government data “{n}” from the {who}, released under the Open Government Data License, Version 1.0.", "url": f"https://data.gov.tw/dataset/{i}",
                        "license": OGDL, "creator": {"@type": "Organization", "name": who, "url": OFFICE[zh]}} for (who, n), (zh, _, i) in zip(SOURCES_EN, SOURCES)]},
    ]}


def json_ld(name: str, title: str, desc: str) -> dict:
    """首頁是網頁工具加資料集；其他頁是網站裡的一頁。"""
    if LANG == "en":
        return json_ld_en(name, title, desc)
    url = URL + PAGES[name]
    base = {"name": title, "description": desc, "url": url, "inLanguage": "zh-Hant", "author": AUTHOR, "image": URL + "og.png"}
    if name != "index.html":
        return {"@context": "https://schema.org", "@type": "WebPage", **base, "isPartOf": {"@type": "WebApplication", "@id": URL + "#app", "name": NAME, "url": URL}}
    return {"@context": "https://schema.org", "@graph": [
        {"@type": "WebApplication", "@id": URL + "#app", **base, "name": NAME, "applicationCategory": "EducationalApplication", "operatingSystem": "Any",
         "browserRequirements": "需要 JavaScript", "isAccessibleForFree": True, "offers": {"@type": "Offer", "price": 0, "priceCurrency": "TWD"}},
        {"@type": "Dataset", "@id": URL + "#data", "name": "台灣歷屆選舉與公投結果（縣市、鄉鎮市區、村里）", "description": desc + "個人整理，非官方公告，結果以中央選舉委員會公告為準。",
         "url": url, "inLanguage": "zh-Hant", "creator": AUTHOR, "license": OGDL, "isAccessibleForFree": True, "temporalCoverage": "1995/2026",
         "spatialCoverage": {"@type": "Place", "name": "台灣"}, "variableMeasured": ["得票率", "投票率", "領先差距", "公投同意率"],
         "isBasedOn": [{"@type": "Dataset", "name": n, "description": f"{who}提供的政府開放資料「{n}」，依政府資料開放授權條款第 1 版釋出。", "url": f"https://data.gov.tw/dataset/{i}",
                        "license": OGDL, "creator": {"@type": "Organization", "name": who, "url": OFFICE[who]}} for who, n, i in SOURCES]},
    ]}


def lazy() -> dict[str, bytes]:
    """按了才載入的程式檔（目前這個語言）。search-data.js 兩種語言共用。"""
    return {"export.js": source("export.js").encode(), "search.js": source("search.js").encode(), "search-data.js": (SITE / "search-data.js").read_text(encoding="utf-8").encode()}


def inline(html: str) -> str:
    """四頁共用的 theme.js、theme.css 直接寫進頁面：不用多下載，深色模式也不會先閃一下白。"""
    for mark, tag, f in (('<script src="theme.js"></script>', "script", "theme.js"), ('<link rel="stylesheet" href="theme.css">', "style", "theme.css")):
        body = source(f) if tag == "script" else (SITE / f).read_text(encoding="utf-8")
        if tag == "script":  # 存圖與搜尋的程式按了才載入，帶版本與雜湊
            if body.count("const LAZY={}") != 1:
                raise SystemExit("theme.js 裡的 const LAZY={} 應該剛好 1 個")
            sums = {n: sri(b) for n, b in lazy().items()}
            body = body.replace("const LAZY={}", "const LAZY=" + dump({n: [f"{n}?v={quote(s[:8], safe='')}", "sha256-" + s] for n, s in sums.items()}))
        if html.count(mark) != 1 or f"</{tag}" in body:
            raise SystemExit(f"{f}：頁面裡的 {mark} 應該剛好 1 個，檔案裡不能有 </{tag}")
        html = html.replace(mark, f'<{tag} id="theme-{tag}">\n{body}</{tag}>')
    return titled(html)


def titled(html: str) -> str:
    """搜尋結果只看得到標題，所以子頁的標題後面補上站名；首頁的標題本來就有站名。分享用的 og:title 不補，旁邊已經有站名。"""
    site = NAME_EN if LANG == "en" else NAME
    return re.sub(r"<title>([^<]+)</title>", lambda m: m[0] if site.lower() in m[1].lower() else f"<title>{m[1]}｜{site}</title>" if LANG == "zh" else f"<title>{m[1]} | {site}</title>", html, count=1)


def switch(name: str, html: str) -> str:
    """右上角的語言連結；theme.js 會把目前選的地方（網址 # 後面）一起帶過去。"""
    mark, en = '<div class="prefs"', LANG == "en"
    if html.count(mark) != 1:
        raise SystemExit(f"{name} 裡的 {mark} 應該剛好 1 個")
    href, code, text, label = (f"../{name}", "zh-Hant", "中文", "中文版") if en else (f"en/{name}", "en", "EN", "EN, English edition")
    at = html.index(">", html.index(mark)) + 1
    return html[:at] + f'<a class="lang" href="{href}" lang="{code}" hreflang="{code}" aria-label="{label}">{text}</a>' + html[at:]


def english(pages: dict[str, bytes]) -> dict[str, bytes]:
    """英文版的網頁放進 en/：先載入名稱對照，資料檔與程式的路徑往上一層。"""
    n = json.loads(i18n.NAMES.read_text(encoding="utf-8"))
    villages = f'EN_VILLAGES({dump(n.pop("village"))});'.encode()
    names = ("window.NAMES=" + dump({**n, "src": f"villages.js?v={quote(sri(villages)[:8], safe='')}", "sri": "sha256-" + sri(villages)}) + ";\n" + (SITE / "en.js").read_text(encoding="utf-8")).encode()
    first = f'<script src="names.js?v={quote(sri(names)[:8], safe="")}" integrity="sha256-{sri(names)}"></script>\n'
    out = {"en/names.js": names, "en/villages.js": villages, **{f"en/{n}": b for n, b in lazy().items() if n != "search-data.js"}}
    for name, b in pages.items():
        html = b.decode()
        html = re.sub(r'(["`])((?:data|village|station|history|download)/|[\w-]+-(?:data|village)\.js)', r"\1../\2", html)
        html = html.replace('href="${f.file}"', 'href="../${f.file}"')
        html = html.replace('<script id="theme-script">', first + '<script id="theme-script">')
        # 拉丁字母用西文字型（中文字型的引號是全形寬）；英文標題比較長，不跟導覽列擠同一行
        html = html.replace('"Noto Sans TC","Microsoft JhengHei"', '"Segoe UI",system-ui,"Helvetica Neue",Arial,"Noto Sans TC","Microsoft JhengHei"')
        html = html.replace('"Noto Serif JP","Noto Serif TC"', '"Noto Serif TC"').replace('"Noto Serif TC"', 'Georgia,"Noto Serif TC"').replace('<span class="en"> · Election Map</span>', "")
        if html.count("</head>") != 1:
            raise SystemExit(f"{name} 要剛好有一個 </head>，英文版的樣式才放得進去")
        html = html.replace("</head>", "<style>h1{clear:right}.ctl .lab{width:4.4em;letter-spacing:0}.hrows td:last-child,.panel td{white-space:normal}</style>\n</head>")
        out |= {f"en/{k}" if k.endswith(".html") else k: v for k, v in outside(name, html, "../").items()}
    return out


def outside(name: str, html: str, up: str = "") -> dict[str, bytes]:
    """頁面裡的程式搬成 js/ 裡的獨立檔（檔名帶雜湊），安全規則才能禁止任何寫在網頁裡的程式。順序不變；site/ 的離線版不受影響。"""
    out, stem = {}, name.removesuffix(".html")

    def move(m: re.Match) -> str:
        b = m[2].strip("\n").encode()
        path = f"js/{'en-' if up else ''}{'theme' if 'theme-script' in m[1] else stem}-{hashlib.sha256(b).hexdigest()[:10]}.js"
        out[path] = b
        return f'<script{m[1]} src="{up}{path}" integrity="sha256-{sri(b)}"></script>'

    html = re.sub(r'<script((?: id="[^"]+")?)>(.*?)</script>', move, html, flags=re.S)
    if re.search(r"<script(?![^>]*(?: src=| type=\"application/ld\+json\"))", html) or re.search(r"<[a-z][^>]*\son[a-z]+=", html.split("<body>")[1]):
        raise SystemExit(f"{name} 還有寫在網頁裡的程式")
    if any(re.search(rb"<[a-z][^>]*\son[a-z]+=\\?[\"']", b) for b in out.values()):
        raise SystemExit(f"{name} 的程式會產生 on…= 屬性，線上版會被安全規則擋掉")
    return {name: html.encode(), **out}


def head(name: str, html: str) -> str:
    """canonical、社群分享與結構化資料。標題與說明取自頁面自己的 <title> 與 description，不另外寫一份。"""
    title, desc = (htmllib.unescape(re.search(p, html)[1]) for p in (r"<title>([^<$]+)</title>", r'<meta name="description" content="([^"]+)">'))
    en, zh_url, en_url = LANG == "en", URL + PAGES[name], URL + "en/" + PAGES[name]
    url = en_url if en else zh_url
    meta = [("property", "og:title", title), ("property", "og:description", desc), ("property", "og:type", "website"), ("property", "og:url", url),
            ("property", "og:site_name", NAME_EN if en else NAME), ("property", "og:locale", "en_US" if en else "zh_TW"), ("property", "og:locale:alternate", "zh_TW" if en else "en_US"), ("property", "og:image", URL + ("og-en.png" if en else "og.png")), ("property", "og:image:width", "1200"),
            ("property", "og:image:height", "630"), ("property", "og:image:alt", "Map of turnout by township in Taiwan’s 2024 presidential election" if en else "台灣各鄉鎮市區 2024 總統選舉投票率地圖"), ("name", "twitter:card", "summary_large_image")]
    return "\n".join([f'<link rel="canonical" href="{url}">', *(f'<link rel="alternate" hreflang="{k}" href="{v}">' for k, v in (("zh-Hant", zh_url), ("en", en_url), ("x-default", zh_url))), '<link rel="icon" href="data:,">', *(f'<meta {k}="{n}" content="{htmllib.escape(v)}">' for k, n, v in meta),
                      '<script type="application/ld+json">' + dump(json_ld(name, title, desc)).replace("<", "\\u003c") + "</script>", ""])


def updated(*names: str) -> str:
    """site/ 裡這些檔最後一次改動的日期（git 紀錄）；查不到就是空字串。"""
    r = subprocess.run(["git", "log", "-1", "--format=%cs", "--", *(str(SITE / n) for n in names)], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def search_files() -> dict[str, bytes]:
    src = {"index.html": ("index.html", "data"), "twins.html": ("twins.html", "twins-data.js"), "seats.html": ("seats.html", "seats-data.js"), "village.html": ("village.html", "village"), "bellwether.html": ("bellwether.html", "bellwether-data.js", "bellwether-village.js"), "flow.html": ("flow.html", "flow-data.js"), "history.html": ("history.html", "history-data.js", "history"), "model.html": ("model.html", "model-data.js"), "redraw.html": ("redraw.html", "redraw-data.js"), "referendum.html": ("referendum.html", "referendum-data.js"), "profile.html": ("profile.html", "profile-data.js"), "catalog.html": ("catalog.html", "catalog-data.js"), "local-power.html": ("local-power.html", "local-power-data.js"), "stations.html": ("stations.html", "stations-data.js", "station"), "scenario.html": ("scenario.html", "scenario-data.js"), "needle.html": ("needle.html", "needle-data.js"), "cliffs.html": ("cliffs.html", "cliffs-data.js"), "causal.html": ("causal.html", "causal-data.js"), "personal-vote.html": ("personal-vote.html", "personal-vote-data.js"), "turf.html": ("turf.html", "turf-data.js"), "drift.html": ("drift.html", "drift-data.js"), "runoff.html": ("runoff.html", "runoff-data.js"), "turnout.html": ("turnout.html", "turnout-data.js"), "gender.html": ("gender.html", "gender-data.js"), "careers.html": ("careers.html", "careers-data.js"), "third-party.html": ("third-party.html", "third-party-data.js"), "sntv-game.html": ("sntv-game.html", "sntv-game-data.js")}
    alt = lambda path: "".join(f'<xhtml:link rel="alternate" hreflang="{k}" href="{URL}{v}"/>' for k, v in (("zh-Hant", path), ("en", "en/" + path), ("x-default", path)))
    day = {n: updated(*src[n]) for n in PAGES}
    urls = "".join(f"  <url><loc>{URL}{up}{path}</loc>{f'<lastmod>{day[n]}</lastmod>' if day[n] else ''}{alt(path)}</url>\n" for up in ("", "en/") for n, path in PAGES.items())
    return {"robots.txt": f"User-agent: *\nAllow: /\n\nSitemap: {URL}sitemap.xml\n".encode(),
            "sitemap.xml": f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n{urls}</urlset>\n'.encode(),
            # 滑鼠移到站內連結上就先抓那一頁；_headers 的 Speculation-Rules 指到這裡，網頁裡不用放程式
            "speculation.json": json.dumps({"prefetch": [{"where": {"and": [{"href_matches": "/*"}, *({"not": {"href_matches": f"/*.{x}"}} for x in ("csv", "json", "txt"))]}, "eagerness": "moderate"}]}).encode(),
            ".well-known/security.txt": f"Contact: {REPO}/issues\nExpires: {date.today() + timedelta(days=365)}T00:00:00Z\nPreferred-Languages: zh-TW, en\nCanonical: {URL}.well-known/security.txt\n".encode(),
            "og.png": (SITE / "og.png").read_bytes(), "og-en.png": (SITE / "og-en.png").read_bytes()}


def page(html: str, sums: dict[str, str]) -> str:
    cut = "<script>window.CUT=" + dump({"code": slices.COUNTY_CODE, "sha": sums}) + "</script>\n"
    marks = [("<style>", head("index.html", html) + "<style>"), ("</footer>", (CREDIT_EN if LANG == "en" else CREDIT) + "</footer>")]
    for i, n in enumerate(BASE):
        tag = f'<script src="data/{n}.js"></script>'
        marks.append((tag, ("" if i else cut) + f'<script src="data/{n}.js?v={quote(sums[n][:8], safe="")}" integrity="sha256-{sums[n]}"></script>'))
    for mark, new in marks:
        if html.count(mark) != 1:
            raise SystemExit(f"index.html 裡的 {mark} 應該剛好 1 個")
        html = html.replace(mark, new)
    return html


def single(name: str, *more: str) -> dict[str, bytes]:
    """投票雙胞胎、席次模擬：獨立一頁加自己的資料檔（more＝另外的），不影響首頁。資料檔的雜湊寫進頁面。"""
    data = {f"{n}-data.js": (SITE / f"{n}-data.js").read_bytes() for n in (name, *more)}
    html = source(f"{name}.html")
    for mark, new in (("<style>", head(f"{name}.html", html) + "<style>"), ("</footer>", (CREDIT_EN if LANG == "en" else CREDIT) + "</footer>"),
                      *((f'<script src="{f}"></script>', f'<script src="{f}?v={quote(sri(b)[:8], safe="")}" integrity="sha256-{sri(b)}"></script>') for f, b in data.items())):
        if html.count(mark) != 1:
            raise SystemExit(f"{name}.html 裡的 {mark} 應該剛好 1 個")
        html = html.replace(mark, new)
    return {f"{name}.html": inline(html).encode(), **data}


def bellwether() -> dict[str, bytes]:
    """章魚哥：跟 single() 一樣，另有一個選了村里才載入的檔。"""
    out, name = single("bellwether"), "bellwether-village.js"
    data = (SITE / name).read_bytes()
    s, html, mark = sri(data), out["bellwether.html"].decode(), f's.src="{name}"'
    if html.count(mark) != 1:
        raise SystemExit(f"bellwether.html 裡的 {mark} 應該剛好 1 個")
    return {**out, "bellwether.html": html.replace(mark, f's.src="{name}?v={quote(s[:8], safe="")}";s.integrity="sha256-{s}"').encode(), name: data}


def catalog() -> dict[str, bytes]:
    """開放資料目錄：頁面、給程式讀的 data/catalog.json、可下載的 CSV。每個檔的 SHA-256 要跟目錄寫的一樣。"""
    c = read_js((SITE / "catalog-data.js").read_text(encoding="utf-8"))[1]
    csv = {x["file"]: (SITE / x["file"]).read_bytes() for x in c["files"]}
    if bad := [x["file"] for x in c["files"] if hashlib.sha256(csv[x["file"]]).hexdigest() != x["sha256"]]:
        raise SystemExit(f"{bad} 跟目錄的 SHA-256 不符，先跑 build_profile.py")
    return {**single("catalog"), **csv, "data/catalog.json": json.dumps(c, ensure_ascii=False, indent=1).encode()}


def village() -> dict[str, bytes]:
    """村里地圖：獨立一頁，一個縣市三個資料檔，點了才載入。每個檔的雜湊寫進頁面。"""
    files = {f"village/{f.name}": f.read_bytes() for f in sorted((SITE / "village").glob("*.js"))}
    if set(files) != {f"village/{c}{r}.js" for c in slices.COUNTY_CODE.values() for r in ("", "-r", "-p")} | {"village/names.js"}:
        raise SystemExit(f"村里資料應該是 {len(slices.COUNTY_CODE)} 個縣市各三個檔加一個名單，實際 {len(files)} 個，先跑 build_village_site.py")
    html = source("village.html")
    sha = "<script>window.SHA=" + dump({n[8:-3]: sri(b) for n, b in files.items()}) + "</script>\n"
    for mark, new in (("<style>", head("village.html", html) + "<style>"), ("</footer>", (CREDIT_EN if LANG == "en" else CREDIT) + "</footer>"), ("<script>\nconst $=", sha + "<script>\nconst $=")):
        if html.count(mark) != 1:
            raise SystemExit(f"village.html 裡的 {mark} 應該剛好 1 個")
        html = html.replace(mark, new)
    return {"village.html": inline(html).encode(), **files}


def stations() -> dict[str, bytes]:
    """投開票所：統計跟頁面一起載入，每個縣市的明細選了才載入，雜湊寫進頁面。"""
    out, files = single("stations"), {f"station/{f.name}": f.read_bytes() for f in sorted((SITE / "station").glob("*.js"))}
    if set(files) != {f"station/{c}.js" for c in slices.COUNTY_CODE.values()}:
        raise SystemExit(f"投開票所資料應該是 {len(slices.COUNTY_CODE)} 個縣市各一個檔，實際 {len(files)} 個，先跑 build_station.py")
    html, mark = out["stations.html"].decode(), "<script>\nconst $="
    if html.count(mark) != 1:
        raise SystemExit("stations.html 裡找不到放雜湊的位置")
    sha = "<script>window.SHA=" + dump({n[8:-3]: sri(b) for n, b in files.items()}) + "</script>\n"
    return {**out, "stations.html": html.replace(mark, sha + mark).encode(), **files}


def build(lang: str, sums: dict[str, str]) -> dict[str, bytes]:
    """一種語言的全部網頁，加上各頁的資料檔。"""
    global LANG, TABLE
    LANG, TABLE = lang, TABLE or i18n.Table()
    try:
        return {"index.html": inline(page(source("index.html"), sums)).encode(), **single("twins"), **single("seats", "redraw"), **bellwether(), **single("flow"), **single("history"), **single("model"),
                **single("redraw"), **single("referendum"), **single("profile"), **single("local-power"), **single("scenario"), **single("needle"), **single("cliffs"), **single("causal"), **single("personal-vote"), **single("turf"), **single("drift"), **single("runoff"), **single("turnout"), **single("gender"), **single("careers"), **single("third-party"), **single("sntv-game"), **catalog(), **village(), **stations()}
    finally:
        if lang == "zh":
            LANG = "zh"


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
    (public / "_headers").write_bytes((DEPLOY / "_headers").read_text(encoding="utf-8").encode())
    files: dict[str, bytes] = {f"history/{f.name}": f.read_bytes() for f in sorted((SITE / "history").glob("*.csv"))} | search_files() | lazy()
    for lang in ("zh", "en"):
        x = build(lang, sums)
        pages = {n: switch(n, b.decode()).encode() for n, b in x.items() if n.endswith(".html")}
        files |= {n: b for n, b in x.items() if n not in pages}  # 資料檔兩種語言共用
        c = read_js((SITE / "catalog-data.js").read_text(encoding="utf-8"))[1]
        word = lambda s: (TABLE.get(s, "catalog.html") if i18n.CJK.search(s) else None) or s  # noqa: E731  沒翻到的會記在 TABLE.missing，下面就停下來
        files["llms.txt" if lang == "zh" else "en/llms.txt"] = open_data.llms(c, {n: b.decode() for n, b in pages.items()}, PAGES, lang, word).encode()
        if lang == "en":
            for name, make in (("croissant.json", open_data.croissant), ("datapackage.json", open_data.datapackage)):
                files[name] = json.dumps(make(c, SITE, word), ensure_ascii=False, indent=1).encode()
            files |= english(pages)
            if TABLE.missing:
                raise SystemExit("還沒翻成英文（補在 i18n/en.json）：\n" + "\n".join(f"{v[0]}｜{k}" for k, v in TABLE.missing.items()))
        else:
            for n, b in pages.items():
                files |= outside(n, b.decode())
    for n, b in files.items():
        (public / n).parent.mkdir(parents=True, exist_ok=True)
        (public / n).write_bytes(b)
    slices.dump(public / "data" / "meta.json", {**slices.source(), "sha256": {f"{n}.js": hashlib.sha256(b).hexdigest() for n, b in raw.items()}})
    print(f"deploy/public：index.html、twins.html、seats.html、bellwether.html、flow.html、history.html、model.html、redraw.html、referendum.html、profile.html、catalog.html、local-power.html、stations.html、scenario.html、needle.html、cliffs.html、causal.html、personal-vote.html、turf.html、drift.html、runoff.html、turnout.html、gender.html、careers.html、third-party.html、sntv-game.html、village.html、en/ 的英文版、robots.txt、sitemap.xml、og.png、_headers、{len(raw)} 個資料檔（{note}）")


if __name__ == "__main__":
    main()
