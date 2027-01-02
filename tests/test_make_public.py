import copy
import csv
import hashlib
import io
import json
import re
from datetime import UTC, date, datetime

import pytest

import i18n
import make_public
import open_data
import slices
from paths import ROOT


@pytest.fixture(scope="module")
def files():
    return {f.stem: make_public.read_js(f.read_text(encoding="utf-8"))[1] for f in (ROOT / "site" / "data").glob("*.js")}


@pytest.fixture(scope="module")
def public(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("deploy")
    (tmp / "_headers").write_text("/*\n", encoding="utf-8")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(make_public, "DEPLOY", tmp)
        make_public.main()
    return tmp / "public"


def code(public, name):
    """一頁自己的程式：線上版搬到 js/ 裡，照載入順序接起來。"""
    html = (public / name).read_text(encoding="utf-8").replace('src="../js/', 'src="js/')
    return "\n".join((public / f).read_text(encoding="utf-8") for f in re.findall(r'<script[^>]* src="(js/[^"]+)"', html))


def test_no_code_inside_pages(public):
    """線上版的網頁裡沒有任何程式，安全規則也不准有；每個程式檔都核對雜湊，沒有多出來的檔。"""
    csp = re.search(r"Content-Security-Policy: (.+)", (ROOT / "deploy" / "_headers").read_text(encoding="utf-8"))[1]
    rule = dict(x.strip().split(" ", 1) for x in csp.split(";"))
    assert rule["script-src"] == "'self'" and rule["object-src"] == "'none'" and rule["default-src"] == "'self'"
    used = set()
    for name in [*make_public.PAGES, *(f"en/{n}" for n in make_public.PAGES)]:
        html = (public / name).read_text(encoding="utf-8").replace('src="../js/', 'src="js/')
        for attr, body in re.findall(r"<script([^>]*)>(.*?)</script>", html, re.S):
            assert "ld+json" in attr or (not body and "src=" in attr and "integrity=" in attr), (name, attr)
        assert not re.search(r"<[a-z][^>]*\son[a-z]+=", html.split("<body>")[1]), name
        for f, sri in re.findall(r'<script[^>]* src="(js/[^"]+)" integrity="sha256-([^"]+)"', html):
            assert make_public.sri((public / f).read_bytes()) == sri
            used.add(f)
    assert used == {f"js/{p.name}" for p in (public / "js").iterdir()}


def test_code_inside_page_is_refused():
    page = "<html><head></head><body><button {}>x</button><script>let a=1</script></body></html>"
    out = make_public.outside("x.html", page.format("data-reload"))
    assert len(out) == 2 and b"let a=1" not in out["x.html"] and b"let a=1" in out.values()
    with pytest.raises(SystemExit):
        make_public.outside("x.html", page.format('onclick="go()"'))
    with pytest.raises(SystemExit):
        make_public.outside("x.html", page.format("").replace("let a=1", "x.innerHTML='<b onclick=\"go()\">'"))


def test_public_page(public):
    html = (public / "index.html").read_text(encoding="utf-8")
    assert html.count('rel="canonical"') == 1 and 'href="https://kbs0830.com"' in html and "tools/election-map\"" not in html
    assert not (public / "template.html").exists() and (public / "_headers").exists()
    for n in make_public.BASE:  # 一開始就載入的檔也要核對雜湊
        assert re.search(rf'<script src="data/{n}\.js\?v=[^"]+" integrity="sha256-[^"]+"></script>', html)


def test_headers(public):
    """安全標頭、給別人用的檔案、預載規則與 security.txt。"""
    rules = {}
    for line in (ROOT / "deploy" / "_headers").read_text(encoding="utf-8").splitlines():
        if line.startswith("/"):
            now = rules.setdefault(line.strip(), [])
        elif line.strip():
            now.append(line.strip())
    every = dict(x.split(": ", 1) for x in rules["/*"])
    assert every["Cross-Origin-Opener-Policy"] == "same-origin" and every["Cross-Origin-Resource-Policy"] == "same-site"
    assert every["Strict-Transport-Security"].startswith("max-age=31536000")
    assert every["Content-Security-Policy"].endswith("; require-trusted-types-for 'script'; trusted-types default") and "Content-Security-Policy-Report-Only" not in every
    for path in ("/download/*", "/history/towns.csv", "/history/villages.csv", "/croissant.json", "/datapackage.json", "/data/catalog.json", "/og.png", "/og-en.png"):  # 先拿掉再設，不然兩條規則的值會接在一起
        assert rules[path] == ["! Cross-Origin-Resource-Policy", "Cross-Origin-Resource-Policy: cross-origin"]
    assert rules["/llms.txt"] == rules["/en/llms.txt"] == ["Content-Type: text/plain; charset=utf-8", "! Cross-Origin-Resource-Policy", "Cross-Origin-Resource-Policy: cross-origin"]  # 沒寫編碼，瀏覽器會照系統語言猜
    assert every["Speculation-Rules"] == '"/speculation.json"' and rules["/speculation.json"] == ["Content-Type: application/speculationrules+json"]
    assert json.loads((public / "speculation.json").read_text(encoding="utf-8"))["prefetch"][0]["eagerness"] == "moderate"
    text = (public / ".well-known" / "security.txt").read_text(encoding="utf-8")
    say = dict(x.split(": ", 1) for x in text.splitlines())
    left = datetime.fromisoformat(say["Expires"]) - datetime.now(UTC)
    assert say["Contact"].startswith("https://") and "@" not in text and 360 < left.days <= 365


def test_open_data_descriptions(public):
    """croissant.json、datapackage.json 跟實際發布的檔案一致：雜湊、大小、欄名、型別；每個說明都有英文。"""
    catalog = json.loads((public / "data" / "catalog.json").read_text(encoding="utf-8"))
    cr, dp = (json.loads((public / f"{n}.json").read_text(encoding="utf-8")) for n in ("croissant", "datapackage"))
    assert cr["conformsTo"] == "http://mlcommons.org/croissant/1.0" and cr["license"].startswith("https://") and dp["$schema"].endswith("2.0/datapackage.json")
    assert len(cr["distribution"]) == len(cr["recordSet"]) == len(dp["resources"]) == len(catalog["files"]) == 22
    assert all(r["encoding"] == "utf-8" and "scheme" not in r for r in dp["resources"])  # utf-8-sig 是 Python 才有的名字，別的工具不認得
    ids = [x["@id"] for s in cr["recordSet"] for x in [s, *s["field"]]] + [o["@id"] for o in cr["distribution"]]
    assert len(set(ids)) == len(ids) and not any(re.search(r"[\s<>\"{}|\\^`]", i) for i in ids)
    good = {"integer": int, "number": float, "date": date.fromisoformat, "string": str}
    for obj, sets, res in zip(cr["distribution"], cr["recordSet"], dp["resources"]):
        raw = (public / obj["contentUrl"].removeprefix(make_public.URL)).read_bytes()
        assert (public / res["path"]).read_bytes() == raw and ".." not in res["path"]
        assert hashlib.sha256(raw).hexdigest() == obj["sha256"] == res["hash"].removeprefix("sha256:") and len(raw) == res["bytes"] == int(obj["contentSize"].split()[0])
        head, *rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
        fields = res["schema"]["fields"]
        assert head == [f["name"] for f in fields] == [f["source"]["extract"]["column"] for f in sets["field"]] and all(f["source"]["fileObject"]["@id"] == obj["@id"] for f in sets["field"])
        for i, (f, g) in enumerate(zip(fields, sets["field"])):
            assert open_data.KINDS[f["type"]] == g["dataType"] and not i18n.CJK.search(f["title"]) and len(f["description"].split(" / ")) == 2  # 漏翻的話，產生的時候就會停下來
            for r in rows:
                assert not r[i] or good[f["type"]](r[i]) is not None
    ids = [x["@id"] for x in [*cr["distribution"], *cr["recordSet"], *(f for s in cr["recordSet"] for f in s["field"])]]
    assert len(ids) == len(set(ids))
    assert open_data.kind(["1", "", "-2"]) == "integer" and open_data.kind(["1", "2.5"]) == "number" and open_data.kind(["", ""]) == "string" and open_data.kind(["1", "無"]) == "string"


def test_llms_txt(public):
    """中英文各一份：每一頁、每個檔都有，連結都指得到東西，英文版沒有中文。"""
    for name, up in (("llms.txt", ""), ("en/llms.txt", "en/")):
        text = (public / name).read_text(encoding="utf-8")
        links = re.findall(r"\]\((https://[^)]+)\)", text)
        paths = [x.removeprefix(make_public.URL) for x in links]
        assert text.startswith("# ") and "\n> " in text and len(paths) == len(set(paths)) == len(make_public.PAGES) + 22 + 2
        known = {up + v: up + k for k, v in make_public.PAGES.items()}
        assert all((public / known.get(x, x)).is_file() for x in paths) and set(known) <= set(paths)
    assert not i18n.CJK.search(text)


def test_search_and_share(public):
    """每一頁都有自己的標題、說明、分享圖與結構化資料，而且都在 sitemap 裡。"""
    locs = re.findall(r"<loc>(.*?)</loc>", (public / "sitemap.xml").read_text(encoding="utf-8"))
    pages = {p.relative_to(public).as_posix(): p.read_text(encoding="utf-8") for p in public.rglob("*.html")}
    assert set(pages) == set(make_public.PAGES) | {f"en/{n}" for n in make_public.PAGES}
    canon = [re.findall(r'<link rel="canonical" href="(.*?)">', h) for h in pages.values()]
    assert sorted(locs) == sorted(c[0] for c in canon) and all(len(c) == 1 for c in canon)
    for html in pages.values():
        for tag in ("og:title", "og:description", "og:image", "og:url", "twitter:card"):
            assert html.count(f'"{tag}"') == 1
        assert json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html)[1])["@context"] == "https://schema.org"
        assert "<noscript>" in html and "noindex" not in html
    for site, up in (("台灣選舉地圖", ""), ("taiwan election map", "en/")):  # 單看標題就知道是哪個站的什麼，而且每頁不同
        titles = [re.search(r"<title>(.*?)</title>", pages[up + n])[1] for n in make_public.PAGES]
        assert len(set(titles)) == len(titles) and all(t.lower().count(site) == 1 for t in titles), titles
    kinds = [x["@type"] for x in json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', pages["index.html"])[1])["@graph"]]
    assert kinds == ["WebApplication", "Dataset"]
    assert f"Sitemap: {make_public.URL}sitemap.xml" in (public / "robots.txt").read_text(encoding="utf-8")
    png = (public / "og.png").read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and (int.from_bytes(png[16:20]), int.from_bytes(png[20:24])) == (1200, 630) and len(png) < 600_000
    assert "noindex" not in (ROOT / "deploy" / "_headers").read_text(encoding="utf-8").lower()


def test_dataset_creators(public):
    """Google 的資料集只收 Person 與 Organization 當 creator，用別的型別 Search Console 會報錯。"""
    def find(x):
        if isinstance(x, dict):
            yield from [x] if x.get("@type") == "Dataset" else []
        for v in x.values() if isinstance(x, dict) else x if isinstance(x, list) else []:
            yield from find(v)

    for p in public.rglob("*.html"):
        sets = [d for s in re.findall(r'<script type="application/ld\+json">(.*?)</script>', p.read_text(encoding="utf-8")) for d in find(json.loads(s))]
        assert len(sets) == (4 if p.name == "index.html" else 0), p
        for d in sets:
            assert d["creator"]["@type"] in ("Person", "Organization") and d["creator"]["name"] and d["creator"]["url"].startswith("https://"), d


def test_every_file_has_matching_hash(public):
    """頁面與 meta.json 裡的雜湊，跟實際的檔案一個不多一個不少。"""
    sha = json.loads(re.search(r"window\.CUT=(.*)", code(public, "index.html"))[1])["sha"]
    real = {p.relative_to(public / "data").as_posix().removesuffix(".js"): p.read_bytes() for p in (public / "data").rglob("*.js")}
    assert sha == {n: make_public.sri(b) for n, b in real.items()}
    assert slices.read(public / "data" / "meta.json")["sha256"] == {f"{n}.js": hashlib.sha256(b).hexdigest() for n, b in real.items()}


@pytest.mark.parametrize("name", ["twins", "seats", "bellwether", "flow", "history", "model", "redraw", "referendum", "profile", "catalog", "local-power", "stations", "scenario", "needle", "cliffs", "causal", "personal-vote", "turf", "drift", "runoff", "turnout", "gender", "careers", "third-party", "sntv-game"])
def test_single_pages(public, name):
    html = (public / f"{name}.html").read_text(encoding="utf-8")
    data = (public / f"{name}-data.js").read_bytes()
    assert f'integrity="sha256-{make_public.sri(data)}"' in html and html.count('rel="canonical"') == 1
    assert f"{name}-data" not in (public / "index.html").read_text(encoding="utf-8")  # 首頁不載入


def test_bellwether_villages_load_later(public):
    html = (public / "bellwether.html").read_text(encoding="utf-8")
    s = make_public.sri((public / "bellwether-village.js").read_bytes())
    assert f's.integrity="sha256-{s}"' in code(public, "bellwether.html") and '<script src="bellwether-village' not in html


def test_village_page(public):
    html = (public / "village.html").read_text(encoding="utf-8")
    js = code(public, "village.html")
    sha = json.loads(re.search(r"window\.SHA=(.*)", js)[1])
    assert sha == {f.stem: make_public.sri(f.read_bytes()) for f in (public / "village").glob("*.js")} and len(sha) == 67
    assert "window.SHA" not in html
    assert dict(re.findall(r'"(.{3})":"(\d{5})"', js)) == slices.COUNTY_CODE  # 頁面裡的縣市代碼表


def test_slices_rebuild_the_whole(files):
    base, parts = make_public.cut_all(files)
    assert make_public.merge_all(base, parts) == files
    lost = copy.deepcopy(parts)
    del lost["m"]["台東縣"]
    assert make_public.merge_all(base, lost) != files  # 少一個縣市要看得出來


def test_first_load_is_small(public):
    """進頁面只載縣市摘要；鄉鎮資料混回來的話檔案會變大很多。"""
    size = {n: (public / "data" / f"{n}.js").stat().st_size for n in ("geo", "data", "legislator", "council", "village", "ref")}
    assert size["geo"] + size["data"] < 150_000 and max(size.values()) < 100_000
    assert max(p.stat().st_size for p in (public / "data").glob("*/[0-9]*.js")) < 100_000


def test_theme_comes_first(public):
    """深淺色的程式在每一頁的樣式之前執行，畫面不會先閃一下淺色。"""
    for name in make_public.PAGES:
        html = (public / name).read_text(encoding="utf-8")
        assert html.count('<script id="theme-script" src="js/theme-') == html.count('<style id="theme-style">') == 1, name
        assert html.index("theme-script") < html.index("<style>") < html.index("<body>") and 'src="theme.js"' not in html and 'href="theme.css"' not in html


def test_station_files(public):
    """投開票所：每個縣市一個檔，雜湊寫在頁面的程式裡。"""
    sha = json.loads(re.search(r"window\.SHA=(\{.*?\})", code(public, "stations.html"))[1])
    assert sha == {f.stem: make_public.sri(f.read_bytes()) for f in (public / "station").glob("*.js")} and len(sha) == 22


def test_export_file_matches_its_hash(public):
    """存圖的程式按了才載入，雜湊寫在 theme 的程式裡；換行字元不同也要對得上。"""
    for up in ("", "en/"):
        js = code(public, up + "twins.html")
        files = json.loads(re.search(r"const LAZY=(\{.*?\})", js)[1])
        assert len(files) == 3
        for url, sha in files.values():
            f = public / up / url.split("?")[0]
            assert sha == "sha256-" + make_public.sri(f.read_bytes())


def test_two_languages_point_at_each_other(public):
    """每一頁的中英文互指，sitemap 也一樣；英文頁的標題、說明、分享圖與結構化資料都是英文。"""
    sitemap = (public / "sitemap.xml").read_text(encoding="utf-8")
    for name, path in make_public.PAGES.items():
        want = {"zh-Hant": make_public.URL + path, "en": make_public.URL + "en/" + path, "x-default": make_public.URL + path}
        for f, lang in ((name, "zh-Hant"), (f"en/{name}", "en")):
            html = (public / f).read_text(encoding="utf-8")
            assert dict(re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)">', html)) == want
            assert f'<html lang="{lang}">' in html and f'<link rel="canonical" href="{want[lang]}">' in html
            entry = re.search(rf"<url><loc>{re.escape(want[lang])}</loc>.*?</url>", sitemap)[0]
            assert dict(re.findall(r'hreflang="([^"]+)" href="([^"]+)"', entry)) == want
        text = re.sub(r"<style.*?</style>|<!--.*?-->|<a class=\"lang\".*?</a>", "", html, flags=re.S)
        assert not re.search(r"[\u3400-\u9fff]", text), name


def test_english_files_are_reachable(public):
    """英文頁用到的每個檔都在，雜湊相符。"""
    for name in make_public.PAGES:
        html = (public / "en" / name).read_text(encoding="utf-8")
        for src, sri in re.findall(r'<script[^>]* src="([^"?]+)[^"]*" integrity="sha256-([^"]+)"', html):
            assert make_public.sri((public / "en" / src).resolve().read_bytes()) == sri, (name, src)
    names = (public / "en" / "names.js").read_text(encoding="utf-8")
    assert "sha256-" + make_public.sri((public / "en" / "villages.js").read_bytes()) in names


def test_legal_and_license_disclosures(public):
    """每頁保留法定免責與正確語系的法律連結；causal 頁附上完整授權 URI；needle 載入外部檔也不隱藏警語。"""
    zh_index = (public / "index.html").read_text(encoding="utf-8")
    en_index = (public / "en" / "index.html").read_text(encoding="utf-8")
    for url in ("https://kbs0830.com/privacy", "https://kbs0830.com/terms", "https://kbs0830.com/license"):
        assert f'href="{url}"' in zh_index
    for url in ("https://kbs0830.com/en/privacy", "https://kbs0830.com/en/terms", "https://kbs0830.com/en/license"):
        assert f'href="{url}"' in en_index
    assert 'href="https://kbs0830.com/privacy"' not in en_index
    assert "公職人員選舉罷免法第 53 條" in zh_index and "個資法第 19 條" in zh_index
    assert "conducts no opinion polls" in en_index.lower() and "pdpa art. 19" in en_index.lower()

    for page in ("causal.html", "en/causal.html"):
        html = (public / page).read_text(encoding="utf-8")
        for uri in (
            "https://creativecommons.org/licenses/by-sa/4.0/",
            "https://creativecommons.org/publicdomain/zero/1.0/",
            "https://opendatacommons.org/licenses/odbl/1-0/",
        ):
            assert uri in html, (page, uri)

    needle_js = code(public, "needle.html")
    assert '$("#warn").hidden=true' not in needle_js and '$("#warn").hidden = true' not in needle_js

