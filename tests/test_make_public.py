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


def test_every_file_has_matching_hash(public):
    """頁面與 meta.json 裡的雜湊，跟實際的檔案一個不多一個不少。"""
    html = (public / "index.html").read_text(encoding="utf-8")
    sha = json.loads(re.search(r"window\.CUT=(.*?)</script>", html)[1])["sha"]
    real = {p.relative_to(public / "data").as_posix().removesuffix(".js"): p.read_bytes() for p in (public / "data").rglob("*.js")}
    assert sha == {n: make_public.sri(b) for n, b in real.items()}
    assert slices.read(public / "data" / "meta.json")["sha256"] == {f"{n}.js": hashlib.sha256(b).hexdigest() for n, b in real.items()}


def test_twins_page(public):
    html = (public / "twins.html").read_text(encoding="utf-8")
    data = (public / "twins-data.js").read_bytes()
    assert f'integrity="sha256-{make_public.sri(data)}"' in html and html.count('rel="canonical"') == 1
    assert "twins-data" not in (public / "index.html").read_text(encoding="utf-8")  # 首頁不載入


def test_village_page(public):
    html = (public / "village.html").read_text(encoding="utf-8")
    sha = json.loads(re.search(r"window\.SHA=(.*?)</script>", html)[1])
    assert sha == {f.stem: make_public.sri(f.read_bytes()) for f in (public / "village").glob("*.js")} and len(sha) == 44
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
