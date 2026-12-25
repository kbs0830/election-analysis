import copy
import hashlib
import json
import re

import pytest

import make_public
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


def test_public_page(public):
    html = (public / "index.html").read_text(encoding="utf-8")
    assert html.count('rel="canonical"') == 1 and 'href="https://kbs0830.com"' in html and "tools/election-map\"" not in html
    assert not (public / "template.html").exists() and (public / "_headers").exists()
    for n in make_public.BASE:  # 一開始就載入的檔也要核對雜湊
        assert re.search(rf'<script src="data/{n}\.js\?v=[^"]+" integrity="sha256-[^"]+"></script>', html)


def test_search_and_share(public):
    """每一頁都有自己的標題、說明、分享圖與結構化資料，而且都在 sitemap 裡。"""
    locs = re.findall(r"<loc>(.*?)</loc>", (public / "sitemap.xml").read_text(encoding="utf-8"))
    pages = {p.name: p.read_text(encoding="utf-8") for p in public.glob("*.html")}
    assert set(pages) == set(make_public.PAGES)
    canon = [re.findall(r'<link rel="canonical" href="(.*?)">', h) for h in pages.values()]
    assert sorted(locs) == sorted(c[0] for c in canon) and all(len(c) == 1 for c in canon)
    for html in pages.values():
        for tag in ("og:title", "og:description", "og:image", "og:url", "twitter:card"):
            assert html.count(f'"{tag}"') == 1
        assert json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html)[1])["@context"] == "https://schema.org"
        assert "<noscript>" in html and "noindex" not in html
    kinds = [x["@type"] for x in json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', pages["index.html"])[1])["@graph"]]
    assert kinds == ["WebApplication", "Dataset"]
    assert f"Sitemap: {make_public.URL}sitemap.xml" in (public / "robots.txt").read_text(encoding="utf-8")
    png = (public / "og.png").read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and (int.from_bytes(png[16:20]), int.from_bytes(png[20:24])) == (1200, 630) and len(png) < 600_000
    assert "noindex" not in (ROOT / "deploy" / "_headers").read_text(encoding="utf-8").lower()


def test_every_file_has_matching_hash(public):
    """頁面與 meta.json 裡的雜湊，跟實際的檔案一個不多一個不少。"""
    html = (public / "index.html").read_text(encoding="utf-8")
    sha = json.loads(re.search(r"window\.CUT=(.*?)</script>", html)[1])["sha"]
    real = {p.relative_to(public / "data").as_posix().removesuffix(".js"): p.read_bytes() for p in (public / "data").rglob("*.js")}
    assert sha == {n: make_public.sri(b) for n, b in real.items()}
    assert slices.read(public / "data" / "meta.json")["sha256"] == {f"{n}.js": hashlib.sha256(b).hexdigest() for n, b in real.items()}


@pytest.mark.parametrize("name", ["twins", "seats", "bellwether", "flow"])
def test_single_pages(public, name):
    html = (public / f"{name}.html").read_text(encoding="utf-8")
    data = (public / f"{name}-data.js").read_bytes()
    assert f'integrity="sha256-{make_public.sri(data)}"' in html and html.count('rel="canonical"') == 1
    assert f"{name}-data" not in (public / "index.html").read_text(encoding="utf-8")  # 首頁不載入


def test_bellwether_villages_load_later(public):
    html = (public / "bellwether.html").read_text(encoding="utf-8")
    s = make_public.sri((public / "bellwether-village.js").read_bytes())
    assert f's.integrity="sha256-{s}"' in html and '<script src="bellwether-village' not in html


def test_village_page(public):
    html = (public / "village.html").read_text(encoding="utf-8")
    sha = json.loads(re.search(r"window\.SHA=(.*?)</script>", html)[1])
    assert sha == {f.stem: make_public.sri(f.read_bytes()) for f in (public / "village").glob("*.js")} and len(sha) == 67
    code = dict(re.findall(r'"(.{3})":"(\d{5})"', html))
    assert code == slices.COUNTY_CODE  # 頁面裡的縣市代碼表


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


def test_theme_is_inlined(public):
    """深淺色的程式寫在每一頁的樣式之前，不另外下載。"""
    for name in make_public.PAGES:
        html = (public / name).read_text(encoding="utf-8")
        assert html.count('<script id="theme-script">') == html.count('<style id="theme-style">') == 1, name
        assert html.index("theme-script") < html.index("<style>") < html.index("<body>") and 'src="theme.js"' not in html and 'href="theme.css"' not in html
