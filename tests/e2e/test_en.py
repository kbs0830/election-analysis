"""英文版（en/）：沒有漏翻的中文、數字跟中文版一樣、換語言不會掉選好的地方、羅馬拼音找得到、無障礙掃描。"""
import json
import re
from pathlib import Path
from urllib.parse import quote

import pytest
from test_pages import PAGES as READY
from test_pages import SAVES, clean, fits, idle, rows_of, save, scan, until

PAGES = READY | {"sntv-game.html": "document.querySelector('#ans').textContent.length>15", "third-party.html": "document.querySelector('#ans').textContent.length>15", "careers.html": "document.querySelector('#ans').textContent.length>15", "gender.html": "document.querySelector('#ans').textContent.length>15", "turnout.html": "document.querySelector('#ans').textContent.length>15", "runoff.html": "document.querySelector('#ans').textContent.length>15", "drift.html": "document.querySelector('#ans').textContent.length>15", "turf.html": "document.querySelector('#ans').textContent.length>15", "personal-vote.html": "document.querySelector('#ans').textContent.length>15", "causal.html": "document.querySelector('#ans').textContent.length>20", "cliffs.html": "document.querySelector('#ans').textContent.length>20", "bellwether.html": "document.querySelectorAll('table tr').length>20", "village.html": "document.querySelector('#msg').hidden&&cells.length>0&&!!DATA[S.c]?.full"}
ROOT = Path(__file__).resolve().parents[2]
Z = quote("高雄市/左營")
HAN = r"[\u3400-\u9fff\uf900-\ufaff\ue000-\uf8ff]"
TEXTS = r"""()=>{const R=/[\u3000-\u303f\u3400-\u9fff\uf900-\ufaff\uff01-\uff5e]/,o=new Set,w=document.createTreeWalker(document.documentElement,5);
for(let n;n=w.nextNode();){if(n.nodeType===3){if(!/^(SCRIPT|STYLE)$/.test(n.parentElement.tagName)&&!n.parentElement.matches('a.lang')&&R.test(n.data))o.add(n.data.trim())}
else if(!n.matches('a.lang'))for(const a of["aria-label","title","placeholder","alt","content"]){const v=n.getAttribute(a);if(v&&R.test(v))o.add(v)}}return[...o]}"""
VIEWS = [("index.html", ""), ("index.html", "#ds=P&y=2024&c=" + quote("高雄市")), ("twins.html", "#t=" + Z), ("seats.html", ""), ("village.html", "#c=" + quote("高雄市") + "&t=" + quote("左營") + "&v=" + quote("福山里")),
         ("bellwether.html", "#t=" + Z), ("flow.html", "#t=" + Z), ("history.html", "#t=" + Z), ("model.html", "#t=" + Z), ("redraw.html", ""), ("referendum.html", "#t=" + Z), ("profile.html", "#t=" + Z),
         ("catalog.html", ""), ("local-power.html", "#t=" + Z), ("stations.html", "#t=" + Z + "&v=" + quote("福山里")), ("scenario.html", "#g=2&y=5&d=" + quote("高雄市第 3 選區")), ("needle.html", "#r=L&k=30"), ("needle.html", ""), ("cliffs.html", "#x=mix"), ("cliffs.html", "#m=zone&b=same&k=6"), ("personal-vote.html", "#d=" + quote("高雄市第3選區")), ("turf.html", "#d=" + quote("台中市第2選區")), ("turf.html", "#t=L"), ("runoff.html", ""), ("runoff.html", "#t=C&p=75&a=20"), ("drift.html", ""), ("drift.html", "#w=trend&c=" + quote("新竹市")), ("causal.html", "#e=khh"), ("causal.html", "#e=green&m=scm&y=turnout")]
BUTTONS = "[...document.querySelectorAll('body button')].filter(b=>!b.closest('.nav,.prefs,.save')&&b.offsetParent&&!b.hasAttribute('data-reload'))"


@pytest.fixture(scope="module")
def names() -> set[str]:
    """可以保留原文的名字：資料檔裡有、而且對照表沒有英文的（多數候選人與小黨）。"""
    table = json.loads((ROOT / "i18n" / "names.json").read_text(encoding="utf-8"))
    site = ROOT / "site"
    files = [*site.glob("*-data.js"), *(site / "data").glob("*.js"), *(site / "village").glob("*.js")]
    runs = {x for f in files for x in re.findall(HAN + "+", f.read_text(encoding="utf-8"))}
    return runs - {k for part in table.values() for k in part}


def left(p, names) -> list[str]:
    """畫面上不該出現的中文與全形標點。"""
    out = []
    for s in p.evaluate(TEXTS):
        s = s.replace("推定 (inferred)", "").replace("separated by “、”", "").replace("無黨籍及未經政黨推薦 (Independent)", "")
        if re.search(r"[\u3000-\u303f\uff01-\uff5e]", s) or any(x not in names for x in re.findall(HAN + "+", s)):
            out.append(s[:120])
    return out


@pytest.mark.parametrize("page,h", VIEWS)
def test_no_chinese_left(tab, base, names, page, h):
    p = tab()
    p.goto(base + "en/" + page + h)
    until(p, PAGES[page])
    p.wait_for_timeout(500)
    assert p.evaluate("document.documentElement.lang") == "en" and not left(p, names)
    clean(p, page)
    for i, n in p.evaluate("[...document.querySelectorAll('select')].map((s,i)=>[i,Math.min(s.options.length,4)])"):
        for j in range(n):  # 每個選單換幾項
            p.evaluate("([i,j])=>{const s=document.querySelectorAll('select')[i];if(s?.options[j]){s.selectedIndex=j;s.dispatchEvent(new Event('change',{bubbles:true}))}}", [i, j])
            p.wait_for_timeout(40)
            assert not left(p, names), (i, j)
    for i in range(min(p.evaluate(BUTTONS + ".length"), 25)):  # 每個按鈕按一下
        p.evaluate(f"i=>{BUTTONS}[i]?.click()", i)
        p.wait_for_timeout(30)
        assert not left(p, names), i


@pytest.mark.parametrize("page,h", VIEWS)
def test_fits_and_accessible(tab, base, page, h):
    for w in (320, 1280):
        p = tab(w, 800)
        p.goto(base + "en/" + page + h)
        until(p, PAGES[page])
        p.wait_for_timeout(400)
        fits(p, f"{page} {w}px")
        scan(p, f"{page} {w}px")
    p = tab(320, 800)  # 別的系統字比較寬（CI 的 Linux 是 DejaVu Sans），也不能溢出
    p.goto(base + "en/" + page + h)
    until(p, PAGES[page])
    p.wait_for_timeout(400)
    p.evaluate("()=>{for(const e of document.querySelectorAll('body,body *'))e.style.fontFamily='Verdana,DejaVu Sans'}")
    fits(p, f"{page} 寬字型")


@pytest.mark.parametrize("page,h", VIEWS)
def test_language_link_keeps_the_place(tab, base, page, h):
    """中文 → 英文 → 中文，網址 # 後面與畫面選的地方都一樣。"""
    p = tab()
    p.goto(base + page + h)
    until(p, PAGES[page])
    at = p.evaluate("location.hash")
    p.click("a.lang")
    p.wait_for_url("**/en/**")
    until(p, PAGES[page])
    assert p.evaluate("location.hash") == at and p.get_attribute("a.lang", "hreflang") == "zh-Hant"
    p.click("a.lang")
    p.wait_for_url(lambda u: "/en/" not in u)
    until(p, PAGES[page])
    assert p.evaluate("location.hash") == at


@pytest.mark.parametrize("url", [*(s[0] for s in SAVES), "scenario.html#g=2", "needle.html#k=5", "cliffs.html", "cliffs.html#m=zone", "causal.html", "personal-vote.html", "turf.html", "drift.html", "runoff.html", "turnout.html", "gender.html", "careers.html", "third-party.html", "sntv-game.html"])
def test_same_numbers_as_chinese(tab, base, tmp_path, url):
    """兩種語言下載的表格，列數、欄數與每一格的數字都一樣。"""
    got = []
    for lang in ("", "en/"):
        p = tab()
        p.goto(base + lang + url)
        until(p, PAGES[url.split("#")[0]])
        if url.startswith("index"):
            idle(p)
        p.wait_for_timeout(300)
        got.append(rows_of(save(p, "csv", tmp_path)))
    zh, en = got
    number = re.compile(r"-?\d+(\.\d+)?")
    assert len(zh) == len(en) > 1 and {len(r) for r in zh} == {len(r) for r in en}
    assert [[x if number.fullmatch(x) else "" for x in r] for r in zh] == [[x if number.fullmatch(x) else "" for x in r] for r in en]
    assert not re.search(HAN, "".join(en[0]))


def test_search_by_romanised_name(tab, base):
    p = tab()
    p.goto(base + "en/index.html")
    idle(p)
    p.fill("#q", "zuoying")
    p.keyboard.press("Enter")
    until(p, "S.county==='高雄市'&&S.sel==='左營'")
    p.goto(base + "en/village.html")
    until(p, PAGES["village.html"])
    p.fill("#q", "Fushan")
    until(p, "[...document.querySelectorAll('#qlist li')].some(x=>x.textContent==='Fushan Village, Zuoying District, Kaohsiung City')")
    p.goto(base + "en/bellwether.html")
    until(p, PAGES["bellwether.html"])
    p.fill("#q", "da'an taipei")
    until(p, "[...document.querySelectorAll('#found button')].some(x=>x.textContent.includes('Da\\'an District, Taipei City'))")


def test_names(tab, base):
    """官方拼法、舊地名、選區與公投案號；人名裡有地名的字也不能拆開翻。"""
    p = tab()
    p.goto(base + "en/village.html")
    until(p, PAGES["village.html"])
    until(p, "EN.tr('福山里')==='Fushan Village'")
    for zh, en in {"高雄市左營區福山里": "Fushan Village, Zuoying District, Kaohsiung City", "台南市中西區": "West Central District, Tainan City", "台北縣板橋市": "Banqiao City, Taipei County", "左營": "Zuoying",
                   "高雄市第 3 選區": "Kaohsiung City District 3", "2018 公投第 14 案": "2018 Referendum No. 14", "賴清德（民主進步黨）": "Lai Ching-te (DPP)", "林信義": "林信義", "臺灣雙語無法黨": "臺灣雙語無法黨", "10 people": "10 people"}.items():
        assert p.evaluate("s=>EN.tr(s)", zh) == en


def test_works_without_village_names(tab, base):
    """里名對照讀不到時，頁面照常能用，里名顯示原文。"""
    p = tab()
    p.allow = "Failed to load"
    p.route("**/en/villages.js*", lambda r: r.abort())
    p.goto(base + "en/stations.html#t=" + Z)
    until(p, "document.querySelectorAll('#side button[data-v]').length===39")
    assert "福山里" in p.inner_text("#side") and "Zuoying District" in p.inner_text("#h")


@pytest.mark.parametrize("w", [320, 1280])
@pytest.mark.parametrize(("page", "svg"), [("drift.html", "#per"), ("turf.html", "#dots"), ("runoff.html", "#dots")])
def test_chart_labels(tab, base, page, svg, w):
    """英文圖的標籤不重複（新竹市與縣、嘉義市與縣分得開）、不被切掉、不壓到資料；字比較寬時也一樣。"""
    p = tab(w, 900)
    p.goto(base + "en/" + page)
    until(p, PAGES[page])
    for font in ("", "Verdana,DejaVu Sans"):
        if font:
            p.add_style_tag(content=f"svg text{{font-family:{font}!important}}")
            p.evaluate("document.dispatchEvent(new Event('prefs'))")
        p.wait_for_timeout(300)
        names, left, right, data = p.evaluate("""s=>{const v=document.querySelector(s),T=[...v.querySelectorAll('text')],W=v.viewBox.baseVal.width,N=T.filter(e=>/[A-Za-z]/.test(e.textContent)&&!/^(Average|Concentration|Share)/.test(e.textContent)),R=[...v.querySelectorAll('rect,circle')].map(e=>e.getBBox().x);
          return[N.map(e=>e.textContent),Math.min(...T.map(e=>e.getBBox().x)),W-Math.max(...N.map(e=>e.getBBox().x+e.getBBox().width)),Math.min(...R)-Math.max(...N.map(e=>e.getBBox().x+e.getBBox().width))]}""", svg)
        assert len(names) == len(set(names)) == {"drift.html": 22, "turf.html": 4, "runoff.html": 3}[page], names
        assert left >= -.5 and right >= 0 and data >= 0, (page, w, font, left, right, data)
