"""導覽列：每頁寫的都一樣，而且連到全部頁面。"""
import re

import make_public as mp


def test_nav_is_the_same_everywhere():
    navs = {}
    for name in mp.PAGES:
        html = (mp.SITE / name).read_text(encoding="utf-8")
        nav, = re.findall(r'<nav class="nav".*?</nav>', html, re.S)
        assert re.findall(r'href="([^"]+)" aria-current="page"', nav) == [name]
        navs[name] = nav.replace(' aria-current="page"', "")
    assert len(set(navs.values())) == 1
    assert sorted(re.findall(r'href="([^"]+)"', navs["index.html"])) == sorted(mp.PAGES)


def test_map_footer_links_to_every_page():
    """地圖頁最下面的清單也連到全部頁面（自己除外）。"""
    foot, = re.findall(r'<nav class="pages".*?</nav>', (mp.SITE / "index.html").read_text(encoding="utf-8"), re.S)
    assert sorted(re.findall(r'href="([^"]+)"', foot)) == sorted(set(mp.PAGES) - {"index.html"})
