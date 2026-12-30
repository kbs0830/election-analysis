"""英文版的建置：抽句子、換句子、對照表的完整性。"""
import json
import re

import pytest

import check_en
import i18n
from paths import ROOT


class Fake:
    """只有幾句的對照表。"""
    def __init__(self, en, data=()):
        self.en, self.data, self.words, self.missing = en, set(data), {}, {}

    get = i18n.Table.get


def test_strings_finds_nested_templates_and_skips_code():
    js = 'const a="甲",r=/["\'`乙]/g,b=a/2;// 註解 "丙"\n/* `丁` */x=`共 ${n?`有 ${n} 個`:"沒有"} 次`'
    assert [t.key for t in i18n.strings(js) if i18n.CJK.search(t.key)] == ["甲", "共 {0} 次", "有 {0} 個", "沒有"]


def test_translate_js_reorders_and_escapes():
    t = Fake({"{0}的{1}": "{1} of {0}", "它的": "it's", "有 {0} 個": "{0} items"}, data=["高雄市"])
    js = "a=`${x}的${y?`有 ${y} 個`:z}`;b='它的';c=\"高雄市\""
    assert i18n.translate_js(js, t, "p.html") == "a=`${y?`${y} items`:z} of ${x}`;b='it\\'s';c=\"高雄市\"" and not t.missing
    i18n.translate_js('"漏掉"', t, "p.html")
    assert t.missing == {"漏掉": ["p.html"]}


def test_translate_page_keeps_code_and_uses_page_override():
    html = '<html lang="zh-Hant"><head><title>標題</title><style>/* 註 */</style></head><body><p aria-label="說明">內文</p><!-- 註 --><script>let a="內文"</script></body></html>'
    en = i18n.translate(html, Fake({"標題": "Title", "說明": "Note", "內文": "Text", "p.html|內文": "Body"}), "p.html")
    assert '<html lang="en">' in en and "<title>Title</title>" in en and '<p aria-label="Note">Body</p>' in en and 'let a="Body"' in en
    assert "<style>/* 註 */</style>" in en and "<!-- 註 -->" in en


def test_table_is_complete_and_consistent():
    """每一頁的每一句都有英文；占位符、標籤一致；沒有用不到的句子。"""
    t = i18n.Table()
    used = set()
    for f in (ROOT / "site").glob("*.html"):
        text = f.read_text(encoding="utf-8")
        i18n.translate(text, t, f.name)
        used |= set(i18n.collect(text))
    for n in ("theme.js", "export.js", "search.js"):
        js = (ROOT / "site" / n).read_text(encoding="utf-8")
        i18n.translate_js(js, t, n)
        used |= {x.key for x in i18n.strings(js)}
    assert not t.missing
    assert not {k: p for k, v in t.en.items() if k != "code" and (p := check_en.problems(k, v))}
    assert not [k for k in t.en if k != "code" and k.split(".html|", 1)[-1] not in used], "對照表有用不到的句子"


def test_place_names():
    n = json.loads(i18n.NAMES.read_text(encoding="utf-8"))
    towns = {t[1] for t in json.loads(re.search(r"=(\{.*\})", (ROOT / "site" / "twins-data.js").read_text(encoding="utf-8"), re.S)[1])["towns"]}
    assert towns <= set(n["town"]) and n["town"]["左營區"] == "Zuoying District" and n["town"]["中西區"] == "West Central District"
    assert n["village"]["福山里"] == "Fushan" and len(n["village"]) > 5000
    assert not [v for part in n.values() for v in part.values() if part is not n["word"] and not re.fullmatch(r"[A-Za-zü' ()-]+", v)]


@pytest.mark.parametrize("zh,en,bad", [("共 {0} 個", "{0} items", False), ("共 {0} 個", "items", True), ("<b>{0}</b> 票", "<b>{0}</b> votes", False), ("<b>{0}</b> 票", "{0} votes", True), ("你好", "你 hi", True)])
def test_checker(zh, en, bad):
    assert bool(check_en.problems(zh, en)) == bad
