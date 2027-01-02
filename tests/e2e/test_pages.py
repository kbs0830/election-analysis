"""三個頁面在真的瀏覽器裡跑：不能有程式錯誤、undefined、NaN、左右溢出，無障礙掃描（WCAG 2.2 AA）要過。"""
import base64
import csv
import io
import json
import re
import time
from pathlib import Path
from urllib.parse import quote, unquote
from xml.etree import ElementTree

import pytest

axe = pytest.importorskip("axe_playwright_python.sync_playwright")
TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
JUNK = re.compile(r"undefined|NaN|\[object")


def until(p, js, seconds=15):
    """等到條件成立。Playwright 的 wait_for_function 會用 eval，被正式站的安全政策擋下，所以自己輪詢。"""
    end = time.monotonic() + seconds
    while not p.evaluate(js):
        assert time.monotonic() < end, f"等不到 {js}（{p.url}）"
        p.wait_for_timeout(20)


def scan(p, where):
    r = axe.Axe().run(p, options={"runOnly": {"type": "tag", "values": TAGS}})
    assert not r.response["violations"], where + "\n" + "\n".join(f"{v['id']} ×{len(v['nodes'])}：{v['help']}\n    {v['nodes'][0]['html'][:200]}\n    {v['nodes'][0].get('failureSummary', '')[:300]}" for v in r.response["violations"])


def clean(p, where):
    text = p.evaluate("document.body.innerText")
    assert not JUNK.search(text), f"{where}：{JUNK.search(text)}"


def fits(p, where):
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"{where} 左右溢出"


def village(p, base, hash_=""):
    p.goto(f"{base}village.html{hash_}")
    ready(p)


def ready(p):
    until(p, "document.querySelector('#msg').hidden && cells.length && (S.c==='*'?Object.keys(CODE):[S.c]).every(c=>DATA[c]?.full)")


# ---------- 首頁 ----------
def idle(p):
    until(p, "document.querySelector('#wait').hidden && document.querySelector('#err').hidden && document.querySelectorAll('#svg path').length>1")


def test_index_every_view(tab, base):
    """每個資料集 × 每個指標 × 全台、一個縣市 × 地理、六角格、人口圓。"""
    p = tab()
    p.goto(base + "index.html")
    idle(p)
    kinds = p.evaluate("Object.fromEntries(Object.entries(METRICS).map(([k,v])=>[k,v.map(m=>m[0])]))")
    seen = 0
    for ds, metrics in kinds.items():
        for m in metrics:
            for county in ("", "高雄市"):
                p.evaluate("([ds,metric,county])=>go({ds,metric,county:county||null,sel:null,view:'geo'})", [ds, m, county])
                idle(p)
                for v in ("geo", "hex", "pop"):
                    if p.locator(f'#viewSeg [data-v="{v}"]').is_enabled():
                        p.click(f'#viewSeg [data-v="{v}"]')
                        idle(p)
                    clean(p, f"{ds} {m} {county} {v}")
                    seen += 1
    assert seen >= 100


def test_index_search_pin_compare(tab, base):
    p = tab()
    p.goto(base + "index.html")
    idle(p)
    p.fill("#q", "臺北市大安")
    p.press("#q", "Enter")
    until(p, "S.county==='台北市' && S.sel==='大安'")
    idle(p)
    clean(p, "搜尋")
    p.goto(base + "index.html#ds=P&y=2024&cmp=" + quote("P|2020|party"))
    until(p, "!document.querySelector('#side2').hidden && document.querySelectorAll('#svg2 path').length>1")
    clean(p, "雙圖")
    p.goto("about:blank")
    p.goto(base + "index.html#ds=P&y=2024&c=" + quote("高雄市") + "&u=" + quote("美濃"))
    p.click("#pin")
    until(p, "S.pin==='高雄市/美濃'")
    p.evaluate("go({county:'台東縣',sel:'池上'})")
    until(p, "document.querySelector('#panel').innerText.includes('並列比較')")
    assert "美濃" in p.inner_text("#panel") and "池上" in p.inner_text("#panel")
    clean(p, "釘選比較")


BAD = ["#ds=toString", "#ds=__proto__&y=constructor", "#c=constructor", "#c=" + quote("台北市") + "&u=constructor", "#pin=__proto__", "#cmp=L|2004|pv", "#m=toString", "#%E0%A4%A"]


@pytest.mark.parametrize("h", BAD)
def test_index_bad_url(tab, base, h):
    p = tab()
    p.goto(base + "index.html" + h)
    idle(p)
    clean(p, h)


# ---------- 村里地圖 ----------
def test_village_every_county(tab, base):
    p = tab()
    village(p, base)
    n = p.evaluate("""async()=>{let n=0;for(const c of Object.keys(CODE)){Object.assign(S,{c,t:"",v:"",m:"swing"});await open();await rest(turn);
      const V=["2009/10","2014","2018","2022","2026"].map(y=>({y})),P=PY.map(py=>({py})),all={lead:P,turn:P,swing:P.slice(1).flatMap(p=>[KMT,DPP].map(g=>({...p,g}))),split:PARTIES.map(([g])=>({g})),lisa:[KMT,DPP,KMT+"*",DPP+"*"].map(g=>({g}))};
      for(const [,m] of MODES)for(const o of all[m]||V){Object.assign(S,{m},o);render(false);const y=JSON.stringify(o);if(Object.entries(o).some(([k,v])=>S[k]!==v))throw new Error("被改掉"+m+y);if(cells.some(c=>!/^#[0-9a-f]{6}$/.test(c.fill))||/undefined|NaN|載入中|讀不到/.test(document.body.innerText))throw new Error(c+m+y);n++}}return n}""")
    assert n == 22 * (4 * 5 + 4 + 4 + 6 + 3 + 4)
    p.select_option("#c", "*")
    ready(p)
    assert p.evaluate("cells.length") == 7781


def test_village_switch_on_slow_network(tab, base):
    """新縣市還在下載時按模式、年份：不能出錯，載入後要停在最後按的那個。"""
    p = tab()
    village(p, base)
    held, stop = [], [True]
    p.route("**/village/64000*", lambda r: held.append(r) if stop else r.continue_())
    p.select_option("#c", "高雄市")
    for m in ("lead", "cands", "turn", "run", "margin"):
        p.click(f'[data-m="{m}"]')
    p.click('[data-y="2018"]')
    assert p.evaluate("!DATA['高雄市']"), "應該還在下載"
    stop.clear()
    for r in held:
        r.continue_()
    ready(p)
    assert p.evaluate("[S.c,S.m,S.y,cells[0].x.n]") == ["高雄市", "margin", "2018", "高雄市"]


@pytest.mark.parametrize("key", ["constructor", "toString", "__proto__"])
def test_village_bad_town_after_loaded(tab, base, key):
    """同一頁改網址，資料已經在快取裡。"""
    p = tab()
    village(p, base, "#c=" + quote("台北市"))
    p.evaluate("k=>{location.hash='c=台北市&t='+k+'&v=x'}", key)
    until(p, "!location.hash.includes('t=')")
    assert p.evaluate("[S.t,S.v]") == ["", ""]
    for h in (f"#c={key}", f"#c=*&t={key}"):
        p.goto("about:blank")
        village(p, base, h)


def test_village_history(tab, base):
    """歷屆資料要看的時候才載入；側欄有四屆走勢與兩張票的比較；重新整理後畫面相同。"""
    p = tab(390, 844)
    village(p, base, "#c=" + quote("台南市"))
    assert p.evaluate("!DATA['台南市'].past")
    p.click('[data-m="swing"]')
    until(p, "DATA['台南市'].past")
    p.click('[data-y="2020"]')
    until(p, "document.querySelector('#legend').innerText.includes('界線可能調整過')")
    p.select_option("#t", "後壁")
    p.select_option("#v", "菁寮里")
    text = p.inner_text("#panel")
    assert p.locator("#panel svg.trend circle").count() == 12 and "虛線" in text and "2020 總統" in text and "政黨票" in text
    clean(p, "菁寮里")
    p.reload()
    ready(p)
    until(p, "DATA['台南市'].past&&document.querySelector('.trend')")
    assert p.inner_text("#panel") == text and p.evaluate("[S.m,S.py,S.g]") == ["swing", "2020", "中國國民黨"]


@pytest.mark.parametrize("h", ["m=swing&y=2012&g=" + quote("台灣民眾黨"), "m=split&g=constructor&y=2016", "m=lead&y=__proto__", "m=party&y=2012"])
def test_village_history_bad_url(tab, base, h):
    p = tab()
    village(p, base, "#c=" + quote("連江縣") + "&" + h)
    until(p, "!document.querySelector('#legend').innerText.includes('載入中')")
    clean(p, h)
    assert p.locator("#y:not([hidden]) [aria-pressed=true]").count() == (0 if "split" in h else 1)


def test_village_history_retry(tab, base):
    """歷屆檔讀不到：說清楚、可以再試，2024 與里長照常看得到。"""
    p = tab()
    p.allow = "Failed to load"
    village(p, base, "#c=" + quote("嘉義市"))
    p.route("**/village/*-p.js*", lambda r: r.abort())
    p.click('[data-m="swing"]')
    p.wait_for_selector("#more")
    p.click('[data-m="party"]')
    assert "讀不到" not in p.inner_text("#note")
    p.click('[data-m="split"]')
    p.wait_for_selector("#more")
    p.unroute("**/village/*-p.js*")
    p.click("#more")
    until(p, "DATA['嘉義市'].past&&document.querySelector('#legend').innerText.includes('差不多')")


def test_village_search(tab, base):
    p = tab(390, 844)
    village(p, base)
    assert p.evaluate("names") is None  # 點進去才載入
    p.fill("#q", "天玉里")
    p.wait_for_selector("#qlist [aria-selected=true]")
    p.press("#q", "Enter")
    until(p, "S.v==='天玉里'")
    assert p.evaluate("[S.c,S.t]") == ["台北市", "士林"] and "天玉里" in p.inner_text("#panel")
    p.fill("#q", "臺東")
    until(p, "found.length>1")
    p.press("#q", "ArrowDown")
    assert p.get_attribute("#q", "aria-activedescendant") == "q1"
    p.press("#q", "Escape")
    p.fill("#q", "鳳山")
    p.locator("#qlist li", has_text="高雄市鳳山區").first.click()
    until(p, "S.t==='鳳山'")
    ready(p)
    p.fill("#q", "zzz")
    assert "沒有這個地方" in p.inner_text("#qlist")
    assert p.evaluate("names.filter(x=>x.v).length") == 7781


def test_village_islands_fill_the_map(tab, base):
    """金門、連江一打開，村里要占到畫面寬或高的八成以上，烏坵、東引也看得到。"""
    p = tab()
    for county, far in (("金門縣", "烏坵"), ("連江縣", "東引")):
        village(p, base, "#c=" + quote(county))
        x = p.evaluate("""far=>{const a=Math.min(...cells.map(c=>c.m.a)),q=Math.max(...cells.map(c=>c.m.p)),b=Math.min(...cells.map(c=>c.m.b)),d=Math.max(...cells.map(c=>c.m.q));
          return[Math.max((q-a)*V.s/W(),(d-b)*V.s/H()),cells.filter(c=>c.k===far).every(c=>Math.abs(c.at[0]-V.x)*V.s<W()/2&&Math.abs(c.at[1]-V.y)*V.s<H()/2)]}""", far)
        assert x[0] > 0.8 and x[1], (county, x)
        assert "示意" in p.inner_text("#note")


def test_village_keyboard(tab, base):
    p = tab()
    village(p, base)
    p.focus("#map canvas")
    s, x = p.evaluate("[V.s,V.x]")
    p.keyboard.press("+")
    p.keyboard.press("ArrowRight")
    assert p.evaluate("V.s") > s * 1.4 and p.evaluate("V.x") > x
    p.keyboard.press("0")
    assert p.evaluate("[V.s,V.x]") == [s, x]
    p.evaluate("()=>{V.x=cells[0].at[0];V.y=cells[0].at[1]}")
    p.keyboard.press("Enter")
    assert p.evaluate("S.v")


# ---------- 雙胞胎 ----------
def test_twins_names_and_outline(tab, base):
    p = tab()
    p.goto(base + "twins.html#t=" + quote("嘉義市/東") + "&v=" + quote("台中市/東"))
    until(p, "rank.length>300")
    p.click("#races summary")
    assert p.locator("#races table").first.locator("th").all_inner_texts()[1:] == ["嘉義市東區", "台中市東區"]
    assert p.evaluate("[...svg.children].slice(-2).map(e=>e.getAttribute('class'))") == ["on", "me"]
    same = p.evaluate("T.towns.map((_,i)=>{pick(i);return [...document.querySelectorAll('#races th:nth-child(n+2)')].slice(0,2).map(e=>e.textContent)}).filter(x=>x[0]===x[1]).length")
    assert same == 0


def test_twins_outside_only(tab, base):
    p = tab()
    p.goto(base + "twins.html#t=" + quote("台北市/大安") + "&v=" + quote("台北市/信義") + "&x=1")
    until(p, "rank.length>300")
    assert p.evaluate("county(S.vs)!==county(S.me)") and "–" not in p.locator("#top .row span:first-child").all_inner_texts()


def test_twins_opposite_period_keyboard(tab, base):
    p = tab()
    p.goto(base + "twins.html#t=" + quote("台北市/大安"))
    until(p, "rank.length>300")
    p.select_option("#o", "1")
    assert p.evaluate("dist[S.vs]===Math.max(...dist)") and "最不像" in p.inner_text("#ans")
    n = p.locator("#races details").count()
    p.select_option("#f", "2016")
    assert 0 < p.locator("#races details").count() < n
    h = p.evaluate("location.hash")
    p.reload()
    until(p, "rank.length>300")
    assert p.evaluate("location.hash") == h and p.evaluate("[S.far,S.from]") == [True, "2016"]
    clean(p, "最不像")
    p.focus("#svg path.me")
    p.keyboard.press("ArrowDown")
    p.keyboard.press("Enter")
    assert p.evaluate("T.towns[S.me][0]") != "台北市/大安" and p.evaluate("document.activeElement===PATHS[S.me]")


@pytest.mark.parametrize("h", ["#t=constructor&v=__proto__", "#k=zzz&f=1&o=x", "#%E0%A4%A"])
def test_twins_bad_url(tab, base, h):
    p = tab()
    p.goto(base + "twins.html" + h)
    until(p, "rank.length>300")
    clean(p, h)


# ---------- 席次模擬 ----------
def test_seats(tab, base):
    p = tab()
    p.goto(base + "seats.html")
    assert "當年的真實結果" in p.inner_text("#ans") and "國民黨 52 席" in p.inner_text("#ans")
    for y in ("2008", "2012", "2016", "2020", "2024"):
        p.click(f'#y [data-v="{y}"]')
        for s in ("now", "mmp", "pr"):
            p.click(f'#s [data-v="{s}"]')
            for t, w in ((0, -10), (5, 0), (10, 10)):
                p.evaluate("([t,w])=>{for(const [k,v] of [['#t',t],['#w',w]]){const e=document.querySelector(k);e.value=v;e.dispatchEvent(new Event('input'))}}", [t, w])
                clean(p, f"{y} {s} {t} {w}")
                n = p.evaluate("[document.querySelectorAll('#arc g circle').length, simulate(D.years[S.y],cfg()).house, new Set([...document.querySelectorAll('#arc g circle')].map(c=>c.getAttribute('cx')+c.getAttribute('cy'))).size]")
                assert n[0] == n[1] == n[2], (y, s, t, w, n)
    h = p.evaluate("location.hash")
    text = p.inner_text("#tbl")
    p.reload()
    assert p.evaluate("location.hash") == h and p.inner_text("#tbl") == text
    p.click("#reset")
    assert "當年的真實結果" in p.inner_text("#ans")


@pytest.mark.parametrize("h", ["#y=constructor&s=__proto__&t=abc&w=1e9&m=toString", "#t=&w=", "#%E0%A4%A"])
def test_seats_bad_url(tab, base, h):
    p = tab()
    p.goto(base + "seats.html" + h)
    assert "當年的真實結果" in p.inner_text("#ans")
    clean(p, h)


# ---------- 手機寬度與無障礙 ----------
@pytest.mark.parametrize("width", [320, 375, 1280])
def test_width_and_accessibility(tab, base, width):
    p = tab(width, 800)
    p.goto(base + "index.html")
    idle(p)
    fits(p, "首頁")
    scan(p, "首頁")
    p.goto(base + "index.html#ds=P&y=2024&c=" + quote("高雄市") + "&u=" + quote("美濃"))
    p.wait_for_selector("#panel a.go")
    p.evaluate("document.querySelectorAll('details').forEach(d=>d.open=true)")
    fits(p, "首頁縣市")
    scan(p, "首頁縣市")
    village(p, base, "#c=" + quote("高雄市") + "&t=" + quote("美濃"))
    fits(p, "村里")
    scan(p, "村里")
    village(p, base, "#c=" + quote("台南市") + "&t=" + quote("後壁") + "&v=" + quote("菁寮里") + "&m=swing&y=2020")
    p.wait_for_selector(".trend")
    fits(p, "村里歷屆")
    scan(p, "村里歷屆")
    p.fill("#q", "天玉")
    p.wait_for_selector("#qlist [aria-selected=true]")
    fits(p, "村里搜尋")
    scan(p, "村里搜尋")
    p.goto(base + "twins.html")
    until(p, "rank.length>300")
    p.click("#races summary")
    fits(p, "雙胞胎")
    scan(p, "雙胞胎")
    p.goto(base + "seats.html#y=2016&s=mmp&w=3&l=1")
    fits(p, "席次模擬")
    scan(p, "席次模擬")


# ---------- 深色、色盲友善 ----------
PAGES = {"index.html": "document.querySelector('#wait').hidden&&document.querySelectorAll('#svg path').length>1", "twins.html": "rank.length>300", "seats.html": "document.querySelectorAll('#arc circle').length>100", "flow.html": "document.querySelectorAll('#cells tr').length===5", "history.html": "document.querySelectorAll('#tests tr').length===5&&document.querySelectorAll('#svg path').length===368", "stations.html": "document.querySelectorAll('#top tr').length===101&&document.querySelectorAll('#svg path').length===368", "local-power.html": "document.querySelectorAll('#v tr').length===6&&document.querySelectorAll('#svg path').length===368", "scenario.html": "document.querySelectorAll('#tip tr').length===21", "needle.html": "!!RUN&&RUN.done&&document.querySelectorAll('#ctbl tr').length===23", "cliffs.html": "document.querySelectorAll('#map .cut').length===200", "personal-vote.html": "document.querySelectorAll('#best tr').length===16&&document.querySelectorAll('#dots circle').length>100", "sntv-game.html": "document.querySelector('#ans').textContent.length>15", "third-party.html": "document.querySelector('#ans').textContent.length>15", "careers.html": "document.querySelector('#ans').textContent.length>15", "gender.html": "document.querySelector('#ans').textContent.length>15", "turnout.html": "document.querySelector('#ans').textContent.length>15", "runoff.html": "document.querySelectorAll('#list tr').length>1", "drift.html": "document.querySelectorAll('#seats tr').length===23", "turf.html": "document.querySelectorAll('#dots circle').length>100", "causal.html": "document.querySelectorAll('#sum tr').length===7&&document.querySelector('#ans').textContent.length>20", "cliffs.html#m=zone&k=22": "document.querySelectorAll('#t1 tr').length===23", "profile.html": "document.querySelectorAll('#trend svg path').length>7", "catalog.html": "document.querySelectorAll('#list article').length===22", "referendum.html": "document.querySelectorAll('#all tr').length===24&&document.querySelectorAll('#svg path').length===368", "redraw.html": "document.querySelectorAll('#all rect').length>0&&document.querySelectorAll('#tie tr').length===7", "model.html": "document.querySelectorAll('#coef tr').length===7&&document.querySelectorAll('#svg path').length===368", "bellwether.html#k=PLR": "document.querySelectorAll('#top tr').length>20&&!!document.querySelector('#err path')",
         "village.html#c=" + quote("新竹市"): "document.querySelector('#msg').hidden&&cells.length&&DATA[S.c].full"}


def prefer(p, theme, cvd):
    p.add_init_script(f"localStorage.setItem('theme','{theme}');localStorage.setItem('cvd','{cvd}')")


@pytest.mark.parametrize("theme,cvd", [("dark", 0), ("dark", 1), ("light", 1)])
@pytest.mark.parametrize("url", PAGES)
def test_theme_is_accessible(tab, base, url, theme, cvd):
    for width in (320, 1280):
        p = tab(width, 800)
        prefer(p, theme, cvd)
        p.goto(base + url)
        until(p, PAGES[url])
        assert p.evaluate("[document.documentElement.dataset.theme,PREF.cvd]") == [theme, bool(cvd)]
        clean(p, url)
        fits(p, url)
        scan(p, f"{url} {theme} {cvd}")


@pytest.mark.parametrize("url", PAGES)
def test_theme_buttons(tab, base, url):
    """預設跟系統；按了馬上變、記得住；切回來畫面跟原本相同；畫面出來前就決定好顏色。"""
    p = tab()
    p.emulate_media(color_scheme="dark")
    p.add_init_script("addEventListener('DOMContentLoaded',()=>window.first=getComputedStyle(document.body).backgroundColor)")
    p.goto(base + url)
    until(p, PAGES[url])
    dark = "rgb(21, 20, 18)"
    assert p.evaluate("first") == dark and p.get_attribute("[data-pref=theme]", "aria-pressed") == "true"
    p.emulate_media(color_scheme="light")
    until(p, "document.documentElement.dataset.theme==='light'")
    legend = "(e=>e.innerHTML+[...e.querySelectorAll('i')].map(i=>getComputedStyle(i).backgroundColor))(document.querySelector('#legend')||document.querySelector('#arc')||document.querySelector('.legend')||document.querySelector('#dots'))"
    if "catalog" in url:  # 沒有圖表，只看底色
        legend = "getComputedStyle(document.querySelector('pre')).backgroundColor"
    if "drift" in url:  # 圖用樣式變數上色，看實際顯示的顏色
        legend = "getComputedStyle(document.querySelector('#per rect')).fill"
    if "runoff" in url:
        legend = "getComputedStyle(document.querySelector('#dots circle')).fill"
    before = p.evaluate(legend)
    p.click("[data-pref=theme]")
    assert p.evaluate("getComputedStyle(document.body).backgroundColor") == dark and p.evaluate(legend) != before
    p.reload()
    until(p, PAGES[url])
    assert p.evaluate("first") == dark
    p.click("[data-pref=theme]")
    if "twins" not in url and "bellwether" not in url and "flow" not in url and "history" not in url and "model" not in url and "redraw" not in url and "referendum" not in url and "catalog" not in url and "local-power" not in url and "stations" not in url and "cliffs" not in url and "causal" not in url and "drift" not in url and "runoff" not in url and "turnout" not in url and "gender" not in url and "careers" not in url and "third-party" not in url and "sntv-game" not in url:  # 這幾頁的圖例只有一種色系，沒有政黨色
        p.click("[data-pref=cvd]")
        assert p.evaluate(legend) != before
        p.click("[data-pref=cvd]")
    assert p.evaluate(legend) == before


def test_patterns_are_drawn(tab, base):
    """色盲模式：首頁 SVG 與村里畫布上真的有網紋。"""
    p = tab()
    prefer(p, "light", 1)
    p.goto(base + "index.html#ds=P&y=2024&c=*")
    until(p, "document.querySelectorAll('#svg path').length>300")
    assert p.evaluate("[...document.querySelectorAll('#svg path')].filter(x=>/url/.test(x.style.fill)).length") == p.evaluate("[...document.querySelectorAll('#svg path')].filter(x=>/柯文哲/.test(x.getAttribute('aria-label'))).length") > 0
    village(p, base, "#c=" + quote("新竹縣"))
    shades = """()=>{const c=cells.find(c=>c.pt==='dots'),s=D.s*(cv.width/D.w),x=(c.at[0]-D.x)*s+cv.width/2,y=(c.at[1]-D.y)*s+cv.height/2,d=g.getImageData(x-15,y+14,30,30).data,o=new Set();for(let i=0;i<d.length;i+=4)o.add(d[i]);return o.size}"""
    p.evaluate("()=>{const c=cells.find(c=>c.pt==='dots');V.x=c.at[0];V.y=c.at[1];zoom(12);paint()}")
    assert p.evaluate(shades) > 3
    p.click("[data-pref=cvd]")
    assert p.evaluate("cells.every(c=>!c.pt)")


# ---------- 存圖、下載資料 ----------
def save(p, kind, tmp_path):
    with p.expect_download() as d:
        p.click(f"[data-kind={kind}]")
    f = tmp_path / d.value.suggested_filename
    d.value.save_as(f)
    return f


def rows_of(f):
    raw = f.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True))
    assert len({len(r) for r in rows}) == 1 and len(set(rows[0])) == len(rows[0]), f"{f.name} 欄位數不一致或欄名重複"
    return rows


# 網址、圖卡有幾個形狀、表格幾列、圖卡裡一定要有的字
SAVES = [("index.html#ds=P&y=2024", 22, 22, ["2024 總統", "民進黨 14", "國民黨 8", "領先最多"]),
         ("index.html#ds=P&y=2024&c=*&cmp=" + quote("P|2020|party"), 736, 368, ["對照", "2020 總統", "第一名政黨不同的地方"]),
         ("index.html#ds=R&view=hex", 22, 22, ["同意較多", "全台：同意"]),
         ("index.html#ds=P&m=swing&view=pop", 22, 22, ["消長", "增減最高"]),
         ("index.html#ds=P&m=lisa&c=*", 368, 368, ["高得票區"]),
         ("index.html#ds=L&m=pv", 22, 22, ["政黨票"]),
         ("index.html#ds=P&m=tri&c=*", 368, 368, ["民眾黨比全國高", "民眾黨比例最高", "國民黨"]),
         ("index.html#ds=P&m=bi", 22, 22, ["投票率"]),
         ("index.html#ds=P&m=bi&s=i&c=*&b=21", 368, 368, ["所得中位數", "只看：民進黨多 10 點以上", "民國 112 年", "財政部"]),
         ("index.html#ds=V&m=female", 22, 22, ["女性里長占比最高"]),
         ("twins.html", 368, 367, ["大安區", "3 以下"]),
         ("flow.html#p=k&y=2012-2016", 368, 368, ["國民黨 2012 → 2016", "得票率造成的增減", "少 30 以上"]),
         ("history.html#m=t", 368, 368, ["在哪裡明顯轉向", "往下，比較穩固", "名單對算法很敏感"]),
         ("stations.html", 368, 368, ["同一個里內差多少", "9 票以上", "809"]),
         ("local-power.html", 368, 368, ["里長連續 4 屆以上沒有對手", "515", "20% 以上"]),
         ("referendum.html#k=2021-18", 368, 368, ["第 18 案", "禁止萊豬進口", "高 5 以上"]),
         ("model.html#p=k", 368, 368, ["國民黨", "鄰近效應", "高 15 以上"])]


@pytest.mark.parametrize("url,shapes,rows,words", SAVES)
def test_save_card_and_table(tab, base, tmp_path, url, shapes, rows, words):
    p = tab()
    p.goto(base + url)
    until(p, PAGES[url.split("#")[0]])
    until(p, f"document.querySelectorAll('.map svg path[style*=fill],.map svg path[fill],.map svg path.nodata').length>={shapes}")
    assert p.evaluate("!window.EXPORT"), "存圖的程式應該按了才載入"
    table = rows_of(save(p, "csv", tmp_path))
    assert len(table) == rows + 1 and len(set(table[0])) == len(table[0])
    svg = save(p, "svg", tmp_path).read_text(encoding="utf-8")
    root = ElementTree.fromstring(svg)
    ns = "{http://www.w3.org/2000/svg}"
    maps = [m for m in root.findall(f"{ns}svg") if not m.get("viewBox").startswith("0 0 240 ")]  # 240 寬的是另外畫的圖例
    assert len(root.findall(f"{ns}svg")) - len(maps) == ("m=tri" in url or "m=bi" in url)
    assert sum(len(m.findall(f"{ns}path")) for m in maps) == shapes
    text = "".join(root.itertext())
    for w in [*words, "election.kbs0830.com", "中央選舉委員會", "政府資料開放授權條款", "非官方公告"]:
        assert w in text, w
    assert "var(--" not in svg and "class=" not in svg and all(m.get("fill") or "fill:" in m.get("style", "") for m in root.iter(f"{ns}path"))
    png = save(p, "png", tmp_path).read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and int.from_bytes(png[16:20]) == 2160 and int.from_bytes(png[20:24]) == 2 * int(root.get("height"))
    data = json.loads(save(p, "json", tmp_path).read_text(encoding="utf-8"))
    assert [f["name"] for f in data["fields"]] == table[0][:-1] and len(data["rows"]) == rows


@pytest.mark.parametrize("url", [u for u in PAGES if 'data-save="png' in (Path(__file__).parents[2] / "site" / u.split("#")[0]).read_text(encoding="utf-8")])
def test_every_page_saves_a_picture(tab, base, tmp_path, url):
    """每一個有「存成圖片」的頁面都真的存一次；沒有圖例的頁面（drift、turf）以前會失敗。"""
    p = tab()
    p.goto(base + url)
    until(p, PAGES[url])
    kinds = p.eval_on_selector_all(".save [data-kind]", "b=>b.map(x=>x.dataset.kind)")
    png = save(p, "png", tmp_path).read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and int.from_bytes(png[16:20]) == 2160 and len(png) > 20000
    if "svg" in kinds:
        root = ElementTree.fromstring(save(p, "svg", tmp_path).read_text(encoding="utf-8"))
        assert "election.kbs0830.com" in "".join(root.itertext()) and len(list(root.iter())) > 20


def test_save_keeps_the_page(tab, base, tmp_path):
    """存圖不改畫面；表格的數字跟頁面上的一樣；圖卡在手機上也是同樣大小。"""
    p = tab(375, 800)
    p.goto(base + "index.html#ds=P&y=2024&u=" + quote("台北市"))
    until(p, PAGES["index.html"])
    before = p.evaluate("document.querySelector('#svg').outerHTML")
    row = next(r for r in rows_of(save(p, "csv", tmp_path)) if r[0] == "台北市")
    png = save(p, "png", tmp_path).read_bytes()
    assert int.from_bytes(png[16:20]) == 2160 and p.evaluate("document.querySelector('#svg').outerHTML") == before
    assert row[2:5] == ["賴清德", "民主進步黨", "38.13"] and "641" in row and "641" in p.inner_text("#panel")


@pytest.mark.parametrize("query,rows,head", [("#c=" + quote("新竹市"), 122, "當選人政黨"), ("#c=" + quote("新竹市") + "&m=lead&y=2016", 122, "有效票"), ("#c=" + quote("新竹市") + "&m=swing", 122, "國民黨得票率增減(百分點)")])
def test_village_save(tab, base, tmp_path, query, rows, head):
    p = tab()
    village(p, base, query)
    until(p, "exportSpec()!==null")
    table = rows_of(save(p, "csv", tmp_path))
    assert len(table) == rows + 1 and head in table[0]
    png = save(p, "png", tmp_path)
    assert int.from_bytes(png.read_bytes()[16:20]) == 2160
    colours = p.evaluate("""async b=>{const i=new Image();i.src="data:image/png;base64,"+b;await i.decode();const c=document.createElement("canvas");c.width=c.height=100;const g=c.getContext("2d");g.drawImage(i,300,300,1500,1500,0,0,100,100);const d=g.getImageData(0,0,100,100).data,s=new Set();for(let k=0;k<d.length;k+=4)s.add(d[k]>>4);return s.size}""", base64.b64encode(png.read_bytes()).decode())
    assert colours > 2, "圖卡上沒有地圖"


def test_save_failure_can_retry(tab, base):
    p = tab()
    p.allow = "Failed to load|ERR_FAILED|export.js"
    p.goto(base + "index.html")
    until(p, PAGES["index.html"])
    p.route("**/export.js*", lambda r: r.abort())
    p.click("[data-kind=csv]")
    until(p, "document.querySelector('.save span').textContent.includes('沒有成功')")
    p.unroute("**/export.js*")
    with p.expect_download():
        p.click("[data-kind=csv]")


def test_village_label_outline(tab, base):
    """地名的外框是紙的顏色。顏色變數要是 6 碼，後面才能接透明度；3 碼會失效，外框變成前一個用過的顏色。"""
    p = tab()
    village(p, base, "#c=" + quote("新竹市"))
    for _ in range(2):
        paper = p.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--card').trim()")
        assert p.evaluate("(()=>{const c=document.createElement('canvas').getContext('2d');let last;const o=c.strokeText;c.strokeText=function(...a){last=this.strokeStyle;return o.apply(this,a)};sketch(c,300,150,1);zoom(9);sketch(c,300,150,1);return last})()").startswith("rgba(" + ", ".join(str(int(paper[i:i + 2], 16)) for i in (1, 3, 5)))
        p.click("[data-pref=theme]")


# ---------- 三黨比例、兩個指標 ----------
@pytest.mark.parametrize("ds,years", [("P", ["2024"]), ("L", ["2020", "2024"])])
def test_three_party_map(tab, base, ds, years):
    """三角形圖例跟著選到的地方移動；三黨都跟全國一樣就是灰色；數字跟明細一致。"""
    p = tab()
    p.goto(base + f"index.html#ds={ds}&m=tri&c=*")
    until(p, "document.querySelectorAll('#svg path').length>300&&!document.querySelector('#key').hidden")
    assert p.evaluate("avail()") == years
    assert p.evaluate("PREF.contrast(triCol(triNat()),PREF.div[3])") < 1.02
    assert p.evaluate("units().every(k=>xval(k)?.every(v=>v>0&&v<100))")
    seen = set()
    for k in ("新竹市/東區", "花蓮縣/鳳林"):
        p.evaluate("k=>{S.sel=k;hoverRender()}", p.evaluate("k=>units().find(x=>x.startsWith(k))", k[:5]))
        seen.add(p.evaluate("[...document.querySelectorAll('#key path')].at(-1).getAttribute('d')"))
        shown = [float(x) for x in re.findall(r"([\d.]+)%", p.inner_text("#key"))]
        assert shown == p.evaluate("xval(S.sel).map(v=>+v.toFixed(1))") and p.inner_text("#key b") in p.inner_text("#panel h2")
    assert len(seen) == 2


@pytest.mark.parametrize("sub", ["t", "i", "c", "a"])
def test_two_measures_map(tab, base, sub):
    """九格的數量加起來＝地方數，每格都對得上切點；按一格只留那一類，網址記得住，再按取消。"""
    p = tab()
    p.goto(base + f"index.html#ds=P&m=bi&s={sub}&c=*")
    until(p, "document.querySelectorAll('.nine button').length===9&&document.querySelectorAll('#svg path').length>300")
    counts = {b.get_attribute("data-b"): int(b.inner_text()) for b in p.query_selector_all(".nine button")}
    assert sum(counts.values()) == 368 == p.evaluate("units().length")
    assert all(abs(sum(v for k, v in counts.items() if k[1] == r) - 368 / 3) <= 8 for r in "012"), counts
    cell = max(counts, key=counts.get)
    p.click(f"[data-b='{cell}']")
    bright = "[...document.querySelectorAll('#svg path')].filter(x=>!x.style.opacity).length"
    until(p, f"{bright}===" + str(counts[cell]))
    until(p, f"location.hash.includes('b={cell}')")
    p.reload()
    until(p, f"document.querySelectorAll('.nine button').length===9&&{bright}===" + str(counts[cell]))
    p.click(f"[data-b='{cell}']")
    until(p, f"{bright}===368")


def test_two_measures_levels(tab, base):
    """縣市：投票率、學歷、高齡都有數字；所得只有鄉鎮，自動換到全台鄉鎮；看單一縣市用全台的切點。"""
    p = tab()
    p.goto(base + "index.html#ds=P&m=bi&view=hex")
    for sub in "tca":
        until(p, "document.querySelectorAll('.nine button').length===9")
        p.click(f"#subSeg [data-s={sub}]")
        until(p, f"S.sub==='{sub}'")
        assert p.evaluate("Object.values(tally).reduce((a,b)=>a+b,0)") == 22
    p.click("#subSeg [data-s=i]")
    until(p, "S.county==='*'&&S.sub==='i'")
    whole = p.evaluate("Object.fromEntries(units().filter(k=>k.startsWith('台南市')).map(k=>[k.split('/')[1],xval(k).cell]))")
    p.evaluate("go({county:'台南市',sel:null})")
    until(p, "S.county==='台南市'")
    assert p.evaluate("Object.fromEntries(units().map(k=>[k,xval(k).cell]))") == whole
    p.click("#crumb [data-l=c]")
    until(p, "S.county===null&&S.sub==='t'&&S.metric==='bi'")


# ---------- 章魚哥 ----------
def test_bellwether_towns(tab, base, tmp_path):
    """前 20 名加對照的士林區；換選票、排法會重排；點一列看那個地方，網址還原得回來；CSV 是全部 368 個。"""
    p = tab()
    p.goto(base + "bellwether.html")
    until(p, "document.querySelectorAll('#top tr').length===22")
    assert "士林區" in p.inner_text("#top tr.gap") and not p.evaluate("!!window.BELL_V")
    first = p.inner_text("#top tr:nth-child(2)")
    p.select_option("#o", "s")
    until(p, "location.hash.includes('o=s')")
    assert p.evaluate("list.every((r,i)=>!i||list[i-1].s<=r.s)") and p.inner_text("#top tr:nth-child(2)") != first
    p.select_option("#k", "R")
    until(p, "S.k==='R'")
    assert p.input_value("#o") == "e" and p.evaluate("$('#o').options[2].disabled") and "公投沒有兩黨差距" in p.inner_html("#gap")
    p.click("#top tr:nth-child(4) button")
    name = p.inner_text("#me")
    assert name in p.inner_text("#top tr.me") and p.evaluate("document.activeElement.textContent") == name
    rows = rows_of(save(p, "csv", tmp_path))
    assert len(rows) == 369 and name == rows[3][1] + rows[3][2]
    p.reload()
    until(p, "document.querySelectorAll('#top tr').length>20")
    assert p.inner_text("#me") == name


def test_bellwether_villages(tab, base):
    """搜尋才載入村里；臺／台都找得到；沒列入排行的說明原因；手機不會左右捲。"""
    p = tab(320, 700)
    p.goto(base + "bellwether.html")
    until(p, "document.querySelectorAll('#top tr').length>20")
    p.fill("#q", "臺北市 天玉")
    until(p, "document.querySelectorAll('#found button').length===1")
    p.press("#q", "Enter")
    until(p, "S.l==='v'&&document.querySelector('#me').textContent==='台北市士林區天玉里'")
    assert p.evaluate("list.length===BELL.split.v.n&&document.activeElement.id==='me'") and "天玉里" in p.inner_text("#top tr.me")
    assert p.evaluate("document.querySelectorAll('#each tr').length") == 6
    fits(p, "章魚哥村里")
    scan(p, "章魚哥村里")
    p.evaluate("pick([...V].find(([,v])=>v.length===2)[0])")
    until(p, "document.querySelector('#mine').textContent.includes('沒有列入')")
    p.evaluate("pick([...V].find(([,v])=>v[11])[0])")
    until(p, "document.querySelector('#mine').textContent.includes('不排名')")
    scan(p, "章魚哥不排名")


@pytest.mark.parametrize("h", ["#t=不存在", "#t=台北市/士林/沒有這個里", "#%", "#l=x&k=x&o=x", "#t=<img src=x>"])
def test_bellwether_bad_url(tab, base, h):
    p = tab()
    p.goto(base + "bellwether.html" + h)
    until(p, "document.querySelectorAll('#top tr').length>20")
    assert "士林區" in p.inner_text("#me")


def test_bellwether_load_failure(tab, base):
    p = tab()
    p.allow = "ERR_FAILED"
    p.route("**/bellwether-village.js*", lambda r: r.abort())
    p.goto(base + "bellwether.html#l=v")
    until(p, "!!document.querySelector('#again')")
    p.unroute("**/bellwether-village.js*")
    p.click("#again")
    until(p, "document.querySelectorAll('#top tr').length>20")


# ---------- 票去哪了 ----------
def test_flow_split(tab, base):
    """七組屆次、兩黨、五種顏色都畫得出來；全國＝各地相加；選了地方表格跟著換，網址還原得回來。"""
    p = tab()
    p.goto(base + "flow.html")
    until(p, "document.querySelectorAll('#svg path').length===368")
    assert p.evaluate("PAIRS.length") == 7
    for y in p.evaluate("PAIRS"):
        for who in "dk":
            p.evaluate("([y,p])=>{S.y=y;S.p=p;draw()}", [y, who])
            assert p.evaluate("rows.every(r=>(r.r?r.r.every(Number.isFinite):r.a[2]<30)&&Math.abs(r.v[0]+r.v[1]+r.v[2]-r.d)<1e-6)&&Math.abs(rows.reduce((s,r)=>s+r.d,0)-nation.d)<1e-6"), (y, who)
    p.evaluate("S.y='1996-2000';S.p='d';S.me=TI.get('連江縣/莒光');draw()")  # 1996 年 0 票
    assert "—" in p.inner_text("#parts") and "不到 30 票" in p.inner_text("#legend") and "不算比例" in p.get_attribute("#svg path.me", "aria-label")
    for m in "steab":
        p.select_option("#m", m)
        assert p.evaluate("PATHS.every(x=>/^#/.test(x.getAttribute('fill')))")
    p.select_option("#c", "台南市")
    p.select_option("#u", label="七股區")
    assert "台南市七股區" in p.inner_text("#h") and p.evaluate("PATHS[S.me].getAttribute('class')") == "me"
    before = p.inner_text("#parts")
    p.reload()
    until(p, "document.querySelectorAll('#parts tr').length===5")
    assert p.inner_text("#parts") == before and p.input_value("#m") == "b"
    p.focus("#svg path.me")
    p.keyboard.press("ArrowUp")
    p.keyboard.press("Enter")
    assert "七股區" not in p.inner_text("#h") and p.evaluate("document.activeElement.getAttribute('class')") == "me"


def test_flow_ranges(tab, base):
    """流向表只給範圍；太寬或人太少的不強調；圖的兩邊加起來相等；手機不會左右捲。"""
    p = tab(320, 700)
    p.goto(base + "flow.html")
    until(p, "document.querySelectorAll('#cells tr').length===5")
    assert "不是民調" in p.inner_text(".warn") and p.inner_text("#cells tr:nth-child(4)").count("分不出來") == 4
    assert p.evaluate("[...document.querySelectorAll('#cells b')].every(b=>/^\\d+–\\d+$/.test(b.textContent))")
    p.click("[data-f=pv2024]")
    until(p, "location.hash.includes('f=pv2024')&&document.querySelectorAll('#cells th').length===6")
    assert p.evaluate("document.activeElement.dataset.f") == "pv2024"
    fits(p, "流向")
    scan(p, "流向")


@pytest.mark.parametrize("h", ["#t=不存在&y=1&m=x&p=x&f=x", "#%", "#t=<img src=x>"])
def test_flow_bad_url(tab, base, h):
    p = tab()
    p.goto(base + "flow.html" + h)
    until(p, "document.querySelectorAll('#cells tr').length===5")
    assert p.evaluate("[S.y,S.p,S.m,S.me,S.f]") == ["2020-2024", "d", "s", None, "p2024"]


# ---------- 三十年走勢 ----------
def test_stations(tab, base):
    """選縣市才載入明細；頁面算的里內差距跟 build_station.py 相同；每個里都不能出錯；網址還原。"""
    p = tab()
    p.goto(base + "stations.html")
    until(p, PAGES["stations.html"])
    assert p.evaluate("Object.keys(DATA()).length") == 0
    for m in "isg":
        p.select_option("#m", m)
        assert p.evaluate("PATHS.every(x=>/^#/.test(x.getAttribute('fill')))")
    assert p.evaluate("Promise.all(CS.map(load)).then(()=>Object.values(DATA()).flatMap(x=>Object.values(x)).flatMap(x=>Object.values(x)).flat().length)") == 17795
    assert p.evaluate("F.top.every(t=>Math.abs(gap(DATA()[county(t[0])][t[0]][t[1]])[0]-t[2])<=.051)")
    assert p.evaluate("F.towns.every((_,i)=>{S.me=i;const X=here();return['',...Object.keys(X)].every(v=>{S.v=v;side();return!/undefined|NaN|Infinity/.test($('#side').innerHTML+$('#ans').innerText)})})")
    p.evaluate("S.me=null;S.v='';draw()")
    p.locator("#top button").first.click()
    name, say = p.inner_text("#h"), p.inner_text("#ans")
    assert "46.4" in say and p.locator("#side .stack").count() == 2
    p.reload()
    until(p, "document.querySelectorAll('#side .stack').length===2")
    assert p.inner_text("#h") == name and p.inner_text("#ans") == say
    assert p.evaluate("(()=>{const t=exportSpec().table;return t.rows.length>500&&t.rows.every(r=>r.length===t.cols.length)})()")


@pytest.mark.parametrize("h", ["#t=不存在&m=x&v=y", "#%", "#t=<img src=x>", "#m=__proto__&at=x"])
def test_stations_bad_url(tab, base, h):
    p = tab(320, 700)
    p.goto(base + "stations.html" + h)
    until(p, PAGES["stations.html"])
    assert p.evaluate("[S.m,S.me,S.c,S.v]") == ["g", None, "", ""]
    fits(p, "投開票所")


def test_stations_retry(tab, base):
    """縣市的檔讀不到時說清楚，按再試一次會好。"""
    p = tab()
    p.allow = "Failed to load"
    p.route("**/station/*.js*", lambda r: r.abort())
    p.goto(base + "stations.html#t=" + quote("高雄市/左營"))
    until(p, "!!document.querySelector('#more')")
    p.unroute("**/station/*.js*")
    p.click("#more")
    until(p, "document.querySelectorAll('#side button[data-v]').length===39")


def test_local_power(tab, base):
    """四種地圖、每個鄉鎮、每個選區都不能出錯；選區的上限跟 build_local.py 相同；換選區、換黨、網址還原。"""
    p = tab()
    p.goto(base + "local-power.html")
    until(p, PAGES["local-power.html"])
    for m in "oiwv":
        p.select_option("#m", m)
        assert p.evaluate("PATHS.every(x=>/^#/.test(x.getAttribute('fill')))")
        assert p.evaluate("F.towns.every((_,i)=>{S.me=i;side();return!/undefined|NaN/.test($('#side').innerHTML+mo().tell(i))})")
        p.evaluate("S.me=null;draw()")
    assert p.evaluate("A.area.every((_,i)=>{S.da=i;S.dr=A.area[i][0];area();return!/undefined|NaN/.test($('#area').innerHTML+$('#areasay').innerText)})")
    assert p.evaluate("A.fails.every(f=>{const a=A.area.find(a=>a[0]===f[0]&&a[1]===f[1]&&`第 ${a[2]} 選區`===f[2]),g=a[4].filter(x=>A.parties[x[1]]===BIG[f[4]]);return most(sum(g.map(x=>x[2])),a[4].filter(x=>!g.includes(x)).map(x=>x[2]),a[3])===f[7]&&g.filter(x=>x[4]).length===f[6]})")
    p.evaluate("draw()")
    p.click("#savedh")
    p.locator("#saved button").first.click()
    assert "雲林縣第 1 選區" in p.inner_text("#areasay") and "因為婦女保障名額當選" in p.inner_text("#areasay")
    p.click("[data-p='1']")
    p.select_option("#m", "i")
    p.select_option("#c", "澎湖縣")
    say, table = p.inner_text("#ans"), p.inner_text("#seat")
    assert "澎湖縣" in say and "澎湖縣" in p.inner_text("#key")
    p.reload()
    until(p, PAGES["local-power.html"])
    assert p.evaluate("[S.m,S.c,S.p]") == ["i", "澎湖縣", 1] and p.inner_text("#ans") == say and p.inner_text("#seat") == table


@pytest.mark.parametrize("h", ["#t=不存在&m=x&d=9-x-y", "#%", "#t=<img src=x>", "#m=__proto__&y=1&at=x"])
def test_local_power_bad_url(tab, base, h):
    p = tab(320, 700)
    p.goto(base + "local-power.html" + h)
    until(p, PAGES["local-power.html"])
    assert p.evaluate("[S.m,S.me,S.c]") == ["v", None, ""]
    fits(p, "地方政治")


def test_local_power_keeps_the_shared_area(tab, base):
    """網址帶著選區：開起來要留著，換語言、換縣市也對。"""
    p = tab()
    h = "#d=2022-台北市-1"
    p.goto(base + "local-power.html" + h)
    until(p, PAGES["local-power.html"])
    assert unquote(p.evaluate("location.hash")) == h
    want = "[S.dr,S.dc,A.area[S.da][2]].join()"
    got = p.evaluate(want)
    assert got == "6,台北市,1"
    p.locator("a.lang").first.click()
    until(p, "location.pathname.includes('/en/')&&typeof S==='object'&&!!S.dc")
    assert p.evaluate(want).split(",")[0::2] == ["6", "1"] and "d=2022" in p.evaluate("location.hash")
    p.goto(base + "local-power.html#d=2022-台北市-99")  # 沒有這一區，就不留在網址
    until(p, PAGES["local-power.html"])
    assert "d=" not in p.evaluate("location.hash")


def test_village_run(tab, base):
    """村里地圖的「連續幾屆沒對手」：全台 4 屆以上的里數跟地方政治頁相同（只算現在畫得出來的里）。"""
    p = tab()
    p.goto(base + "village.html#m=run&c=" + quote("新竹市"))
    until(p, "document.querySelector('#msg').hidden&&cells.length&&DATA[S.c].full")
    assert "連續 5 屆" in p.inner_text("#legend") and p.evaluate("Math.max(...cells.map(c=>run(c)))") <= 4
    assert p.evaluate("exportSpec().table.rows.every(r=>r.length===exportSpec().table.cols.length)")


def test_history(tab, base):
    """兩種顏色、選地方、清單按鈕、網址還原；選過每個地方都不能出錯；沿革表下載得到。"""
    p = tab()
    p.goto(base + "history.html")
    until(p, PAGES["history.html"])
    assert "例子" in p.inner_text("#h") and "很敏感" in p.inner_text("#care")
    for m in "ct":
        p.select_option("#m", m)
        assert p.evaluate("PATHS.every(x=>/^#/.test(x.getAttribute('fill')))")
    assert p.evaluate("F.towns.every((_,i)=>{S.me=i;one();return!/undefined|NaN/.test($('#line').innerHTML+$('#say').innerText+$('#was').innerText)&&(F.turn[i]!==0)===/起跟全國比/.test($('#say').textContent)})")
    n = p.locator("#solid button").count()
    assert n and n + p.locator("#weak button").count() == p.evaluate("F.turn.filter(Boolean).length")
    p.locator("#solid button").first.click()
    until(p, "location.hash.includes('t=')")
    name, say = p.locator("#solid button").first.inner_text(), p.inner_text("#say")
    assert p.inner_text("#h") == name and "也成立" in say
    p.reload()
    until(p, PAGES["history.html"])
    assert p.inner_text("#h") == name and p.inner_text("#say") == say and p.input_value("#m") == "t"
    for a in p.locator(".files a").all():
        r = p.request.get(base + a.get_attribute("href"))
        assert r.ok and r.body().startswith(b"\xef\xbb\xbf")


@pytest.mark.parametrize("h", ["#t=不存在&m=x", "#%", "#t=<img src=x>"])
def test_history_bad_url(tab, base, h):
    p = tab(320, 700)
    p.goto(base + "history.html" + h)
    until(p, PAGES["history.html"])
    assert p.evaluate("[S.m,S.me]") == ["c", None]
    fits(p, "三十年走勢")


@pytest.mark.parametrize("page", ["history", "model", "flow", "referendum"])
def test_map_keeps_one_tab_stop(tab, base, page):
    """選取、取消選取之後，地圖仍然只有一個 Tab 停的位置，而且就是焦點所在（#49）。"""
    p = tab()
    p.goto(base + page + ".html")
    until(p, PAGES[page + ".html"])
    p.focus("#svg path[tabindex='0']")
    for k in ("ArrowDown", "Enter", "Enter", "ArrowDown"):
        p.keyboard.press(k)
        assert p.locator("#svg path[tabindex='0']").count() == 1 and p.evaluate("document.activeElement.tabIndex") == 0, k


def test_profile_every_town(tab, base):
    """368 個鄉鎮都畫得出來，沒有漏字；網址放得進 QR Code。"""
    p = tab()
    p.goto(base + "profile.html#t=" + quote("金門縣/烏坵"))
    until(p, PAGES["profile.html"])
    assert "金門縣烏坵鄉" in p.inner_text("#name")
    bad = p.evaluate("""F.towns.map((t,i)=>{me=i;draw();const s=document.querySelector('main').textContent+document.querySelector('#trend').innerHTML+document.querySelector('#box').innerHTML;
      return /NaN|undefined|null|Infinity/.test(s)||!document.querySelector('#qr path')?t.k:''}).filter(Boolean)""")
    assert bad == []


def test_profile_title(tab, base):
    """沒指定地方時標題是這一頁的（搜尋引擎看到的就是這個），選了地方才換成那個地方。"""
    p = tab()
    p.goto(base + "profile.html")
    until(p, PAGES["profile.html"])
    assert p.title() == "鄉鎮選舉檔案：一頁看完一個地方｜台灣選舉地圖"
    p.evaluate("location.hash='t='+encodeURIComponent('高雄市/鳳山')")
    until(p, "document.title==='高雄市鳳山區選舉檔案'")


def test_profile_prints_light_colours_in_dark_mode(tab, base):
    """深色模式按列印：線條先換成淺色模式的顏色，列印期間不寫入標記（瀏覽器暫停頁面時會失敗）。"""
    p = tab()
    p.goto(base + "profile.html")
    until(p, PAGES["profile.html"])
    ink = "getComputedStyle(document.querySelector('#trend circle')).fill"
    light = p.evaluate(ink)
    p.click("[data-pref=theme]")
    dark = p.evaluate(ink)
    p.evaluate(f"addEventListener('beforeprint',()=>window.paperInk={ink})")
    p.click("#print")
    until(p, "window.paperInk")
    assert p.evaluate("paperInk") == light != dark


def test_profile_prints_on_white_a4(tab, base):
    p = tab()
    p.emulate_media(color_scheme="dark")
    p.goto(base + "profile.html#t=" + quote("高雄市/鳳山"))
    until(p, PAGES["profile.html"])
    pdf = p.pdf(prefer_css_page_size=True, print_background=True)
    assert 1 < len(re.findall(rb"/Type\s*/Page\b", pdf)) <= 3 and re.search(rb"/MediaBox\s*\[\s*0 0 59[45][.\d]* 84[12]", pdf)
    p.emulate_media(media="print", color_scheme="dark")
    assert p.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(255, 255, 255)" and not p.is_visible("#print")


@pytest.mark.parametrize("url", ["twins.html#t=", "flow.html#t=", "history.html#t=", "model.html#t=", "referendum.html#t=", "bellwether.html#t=", "village.html#c=" + quote("高雄市") + "&t=", "index.html#ds=P&y=2024&c=" + quote("高雄市") + "&u="])
def test_every_page_opens_the_profile(tab, base, url):
    p = tab()
    p.goto(base + url + quote("鳳山" if "c=" in url else "高雄市/鳳山"))
    if "index" in url:
        p.locator("a.go[href*='profile.html']").first.wait_for()
        p.locator("a.go[href*='profile.html']").first.click()
    else:
        p.wait_for_selector("#file:not([hidden])")
        assert "鳳山區" in p.inner_text("#file")
        p.click("#file")
    until(p, PAGES["profile.html"])
    assert "高雄市鳳山區" in p.inner_text("#name")


def test_catalog_citations(tab, base):
    p = tab()
    p.goto(base + "catalog.html")
    until(p, PAGES["catalog.html"])
    p.select_option("#what", "0")
    for style, want in (("apa", "president_town.csv"), ("bib", "@misc{election_tw_president_town,"), ("news", "資料來源：中央選舉委員會；")):
        p.select_option("#style", style)
        assert want in p.inner_text("#cite")
    p.select_option("#style", "news")   # 每一檔寫的機關，要剛好是來源欄裡有的那幾個
    files = p.evaluate("CATALOG.files.map(f=>f.source)")
    seen = set()
    for i, source in enumerate(files):
        p.select_option("#what", str(i))
        want = "、".join(o for o in ("中央選舉委員會", "內政部", "財政部") if o in source)
        assert want and f"資料來源：{want}；整理" in p.inner_text("#cite"), source
        seen.add(want)
    assert len(seen) == 4 and "資料來源：內政部、財政部；" in " ".join(f"資料來源：{s}；" for s in seen)
    p.click("#copy")
    until(p, "document.querySelector('#done').textContent!==''")


def test_referendum(tab, base):
    """換案子、換地方：地圖、排行、總表、網址一起變。"""
    p = tab()
    p.goto(base + "referendum.html")
    until(p, PAGES["referendum.html"])
    assert "同性婚姻" in p.inner_text("#top") and p.locator("#rank g[data-i]").count() == 23
    p.click("#all button[data-k='17']")   # 2021 第 18 案
    assert "k=2021-18" in p.url and "禁止萊豬進口" in p.inner_text("#ans") and p.evaluate("document.activeElement.dataset.k") == "17"
    assert "萊克多巴胺" in p.evaluate("document.querySelector('#topic').textContent") and p.locator("#rank g.on").count() == 1
    p.select_option("#c", "金門縣")
    assert "金門縣" in p.inner_text("#ans") and "金門縣" in p.inner_text("#sh") and "金門縣" in p.inner_text("#turn")
    p.select_option("#m", "y")
    assert "m=y" in p.url and "全國同意率" in p.inner_text("#note")
    labels = p.evaluate("[...document.querySelectorAll('#load g text')].map(t=>{const b=t.getBoundingClientRect();return[b.x,b.y+3,b.right,b.bottom-3]})")
    assert len(labels) == 23 and not any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for i, a in enumerate(labels) for b in labels[:i])


def test_redraw_never_rounds_to_certain(tab, base):
    """不是百分之百就不能印成 100%（#52）。"""
    p = tab()
    p.goto(base + "redraw.html")
    until(p, PAGES["redraw.html"])
    assert p.evaluate("C.every(c=>['main','loose','wide'].every(k=>Object.values(F[c][k].seats).flat().every(v=>v>=1||v<=0||pc(v)!=='100%')))")
    p.goto("about:blank")
    p.goto(base + "redraw.html#r=7")
    until(p, PAGES["redraw.html"])
    assert "99.5%" in p.inner_text("#n2") or "99.6%" in p.inner_text("#n2")
    assert "100%" not in p.inner_html("#s2") and ">99%" in p.evaluate("document.querySelector('#s2').textContent")


@pytest.mark.parametrize("url,want", [("history.html#m=t&x=%", "S.m==='t'"), ("model.html#p=k&x=%", "S.p===1"), ("redraw.html#r=3&x=%", "S.r===3"), ("referendum.html#k=2022-1&x=%", "C[S.k].id==='2022-1'"), ("flow.html#p=k&x=%", "S.p==='k'"),
                                      ("bellwether.html#l=v&x=%", "S.l==='v'"), ("history.html#t=" + quote("嘉義縣/布袋") + "&x=%", "F.towns[S.me][0]==='嘉義縣/布袋'")])
def test_cut_off_links_keep_the_rest(tab, base, url, want):
    """網址尾巴被截斷留下一個 %，前面的設定要保留（#53）。"""
    p = tab()
    p.goto(base + url)
    until(p, want)


def test_export_notes_match_the_view(tab, base):
    p = tab()
    p.goto(base + "history.html")
    until(p, PAGES["history.html"])
    assert "前三屆" in p.evaluate("exportSpec().note")
    p.select_option("#m", "t")
    assert "90%" in p.evaluate("exportSpec().note") and "前三屆" not in p.evaluate("exportSpec().note")
    p.goto(base + "model.html#m=y")
    until(p, PAGES["model.html"])
    assert p.evaluate("exportSpec().note.includes(f1(mean())+'%')") and "所得中位數（對數）" in p.inner_text("#coef") and "取對數" in p.inner_text("main")
    p.goto(base + "seats.html")
    assert p.locator("main a[href='redraw.html']:not(.nav a)").count() == 1


# ---------- 群聚的多重比較校正 ----------
def test_lisa_correction(tab, base):
    """預設是校正後；換成校正前，標色的鄉鎮只會變多；換選舉再回來也正常；說明的數字跟圖一致。"""
    p = tab()
    p.goto(base + "index.html#ds=P&m=lisa&c=*")
    until(p, "document.querySelectorAll('#svg path').length===368&&S.sub==='0'")
    marked = "units().filter(k=>xval(k)!=='NS')"
    after = p.evaluate(marked)
    note = p.inner_text("#note")
    assert f"校正後剩 {len(after)} 個" in note and "這張圖是校正後" in note
    p.click("#subSeg [data-s='0r']")
    until(p, "S.sub==='0r'")
    before = p.evaluate(marked)
    assert set(after) < set(before) and f"有 {len(before)} 個" in p.inner_text("#note")
    p.goto("about:blank")
    p.goto(base + "index.html#ds=P&m=lisa&c=*&s=0r&y=2020")
    until(p, "document.querySelectorAll('#svg path').length===368&&S.sub==='0r'&&S.cyc==='2020'")
    p.click("#subSeg [data-s='1r']")
    until(p, "location.hash.includes('1r')")
    p.reload()
    until(p, "document.querySelectorAll('#svg path').length===368&&S.sub==='1r'")
    p.evaluate("go({metric:'resid'})")
    until(p, "S.metric==='resid'&&S.sub==='0'")


# ---------- 安全規則 ----------
@pytest.mark.parametrize("page", ["index", "twins", "seats", "village", "bellwether", "flow", "history", "model", "redraw", "referendum", "profile", "catalog", "local-power", "stations", "scenario", "needle", "cliffs", "causal", "personal-vote", "turf", "drift", "runoff", "turnout", "gender", "careers", "third-party", "sntv-game"])
def test_injected_code_is_blocked(tab, base, page):
    """就算有人把程式塞進網頁，也不會執行：<script>、onerror=、javascript: 連結三種都試，寫 innerHTML 和一個一個建立元素都試。"""
    p = tab()
    p.allow = "Content Security Policy|violates|404|Trusted"
    p.goto(base + page + ".html")
    until(p, "document.readyState==='complete'")
    p.evaluate("""()=>{const go=f=>{try{f()}catch{}},s=document.createElement('script'),d=document.createElement('div'),i=document.createElement('img'),a=document.createElement('a');document.body.append(d);
      go(()=>s.textContent='window.HIT=1');go(()=>s.append('window.HIT=1'));go(()=>document.body.append(s));
      go(()=>d.innerHTML='<img src="nothing.png" onerror="window.HIT=2">');go(()=>i.setAttribute('onerror','window.HIT=2'));i.src='nothing.png';a.href='javascript:window.HIT=3';d.append(i,a);a.click()}""")
    p.wait_for_timeout(400)
    assert p.evaluate("window.HIT") is None


BAD = quote('"><img src=x onerror=alert(1)><svg/onload=alert(1)>')


@pytest.mark.parametrize("page", ["index", "twins", "seats", "village", "bellwether", "flow", "history", "model", "redraw", "referendum", "profile", "catalog", "local-power", "stations", "scenario", "needle", "cliffs", "causal", "personal-vote", "turf", "drift", "runoff", "turnout", "gender", "careers", "third-party", "sntv-game"])
def test_bad_links_do_not_inject(tab, base, page):
    """網址裡每個參數都塞 HTML：不能變成元素，頁面照常開。"""
    p = tab()
    p.goto(base + page + ".html#" + "&".join(f"{k}={BAD}" for k in ("ds", "y", "m", "c", "t", "f", "l", "s", "w", "v", "p", "u", "sel", "q", "a", "b", "r", "x")))
    until(p, "document.readyState==='complete'")
    p.wait_for_timeout(600)
    assert p.evaluate("document.querySelectorAll('img[src=x],[onerror],[onload]').length") == 0
    assert "onerror" not in p.evaluate("document.body.innerText")


@pytest.mark.parametrize("page", ["index", "village", "bellwether"])  # 有搜尋框的頁
def test_bad_search_does_not_inject(tab, base, page):
    p = tab()
    p.goto(base + page + ".html")
    until(p, "document.readyState==='complete'")
    box = p.locator("input:not([type=checkbox]):not([type=range]):visible").first
    box.fill('"><img src=x onerror=alert(1)>')
    p.wait_for_timeout(500)
    box.press("Enter")
    p.wait_for_timeout(300)
    assert p.evaluate("document.querySelectorAll('img[src=x],[onerror]').length") == 0


def test_privacy_note_is_true(tab, base):
    """頁尾寫的隱私說明要跟實際一致：只存兩個顏色設定、沒有 cookie、不連到別的網站；每一頁都有連結。"""
    p, out = tab(), []
    p.on("request", lambda r: r.url.startswith((base, "data:", "blob:")) or out.append(r.url))
    stored = "[Object.keys(localStorage).sort(),Object.keys(sessionStorage),document.cookie]"
    for page in ("index", "twins", "seats", "village", "bellwether", "flow", "history", "model", "redraw", "referendum", "profile", "catalog", "local-power", "stations", "scenario", "needle", "cliffs", "causal", "personal-vote", "turf", "drift", "runoff", "turnout", "gender", "careers", "third-party", "sntv-game"):
        p.goto(base + page + ".html")
        until(p, "document.readyState==='complete'")
        p.wait_for_timeout(500)
        assert p.locator("footer a[href='https://kbs0830.com/privacy']").count() == 1 and "不用 cookie" in p.inner_text("footer")
        assert p.evaluate(stored) == [[], [], ""], page
    for b in p.locator("[data-pref]").all():
        b.click()
    assert p.evaluate(stored) == [["cvd", "theme"], [], ""]
    assert not p.context.cookies() and not out, out


# ---------- 村里群聚、選區畫法 ----------
def test_village_clusters(tab, base):
    p = tab()
    village(p, base, "#c=高雄市&m=lisa")
    until(p, "S.m==='lisa'&&document.querySelector('#legend').innerText.includes('不明顯')")
    marked = "cells.filter(c=>!'.-'.includes(group(c))).length"
    after = p.evaluate(marked)
    assert p.locator("#y").is_hidden() and "校正後剩" in p.inner_text("#note") and "這張圖是校正後" in p.inner_text("#note")
    p.click("#g button:nth-child(4)")
    assert p.evaluate(marked) > after and "這張圖是校正前" in p.inner_text("#note")
    clean(p, "村里群聚")
    scan(p, "村里群聚")
    rows = p.evaluate("exportSpec().table.rows.length")
    assert rows == p.evaluate("cells.length") and "校正前" in p.evaluate("exportSpec().title")
    p.reload()
    ready(p)
    assert p.evaluate("S.g") == "中國國民黨*"
    p.click("#m [data-m='split']")
    assert p.evaluate("S.g") == "中國國民黨"


@pytest.mark.parametrize("width", [390, 1280])
def test_redraw(tab, base, width):
    """選區畫法：六都 × 滑桿從頭拉到尾都不能壞，現在的畫法與分布都要畫出來。"""
    p = tab(width)
    p.goto(base + "seats.html")
    until(p, "document.querySelectorAll('#rhist rect').length>0")
    assert p.locator("#rc button").count() == 6
    for city, v in [(c, v) for c in ("台北市", "新北市", "桃園市", "台中市", "台南市", "高雄市") for v in (-20, -12, -5, 0, 10)]:
        p.click(f"#rc [data-v='{city}']")
        n = p.evaluate("ALLR[S.c].seats")
        assert p.evaluate("S.c") == city and p.locator("#rhist rect").count() == n + 1 and p.locator("#rband circle").count() == n
        words = p.locator("#redraw").inner_text()
        assert not any(x in words for x in ("NaN", "undefined", "null"))
        p.evaluate(f"()=>{{const r=document.querySelector('#r');r.value={v};r.dispatchEvent(new Event('input'))}}")
        assert p.evaluate("S.r") == v and "▲現在" in p.locator("#rhist").text_content()
        clean(p, f"選區畫法 {city} {v}")
        fits(p, f"選區畫法 {city} {v}")
        assert p.evaluate("[...document.querySelectorAll('#rband text,#rhist text')].every(t=>{const a=t.getBoundingClientRect(),b=t.ownerSVGElement.getBoundingClientRect();return a.left>=b.left-1&&a.right<=b.right+1})")
    assert p.locator("#rtbl tr").count() == 5
    scan(p, "選區畫法")
    p.goto("about:blank")
    p.goto(base + "seats.html#y=2024&r=-12&c=台中市")
    until(p, "S.r===-12&&S.c==='台中市'")
    p.evaluate("location.hash='c=__proto__'")
    until(p, "S.c==='新北市'")


@pytest.mark.parametrize("width", (1280, 390))
def test_home_links_to_other_pages(tab, base, width):
    """首頁頁尾要看得到其他五頁的連結（曾經跟手機的「更多」按鈕撞名，桌機整排消失）。"""
    p = tab(width)
    p.goto(base + "index.html")
    until(p, PAGES["index.html"])
    links = p.locator("footer nav a")
    assert links.count() == 26 and all(links.nth(i).is_visible() for i in range(26))
    assert p.evaluate("getComputedStyle(document.querySelector('footer nav')).borderRadius") == "0px"


@pytest.mark.parametrize("m", ("lisa", "lead", "swing", "split"))
def test_village_tables_with_missing_rows(tab, base, tmp_path, m):
    """有些村里沒有 2024 的票（後來改制），表格每一列的欄數仍要一樣。"""
    p = tab()
    village(p, base, f"#c=高雄市&m={m}")
    until(p, f"S.m==='{m}'&&!!exportSpec()")
    assert p.evaluate("mine().some(c=>!votes(c,'2024'))")
    rows = rows_of(save(p, "csv", tmp_path))
    data = json.loads(save(p, "json", tmp_path).read_text(encoding="utf-8"))
    assert len({len(r) for r in rows}) == 1 and len(set(rows[0])) == len(rows[0])
    assert len(data["rows"]) == len(rows) - 1 and all(len(r) == len(data["fields"]) for r in data["rows"])


def test_saved_map_keeps_the_picked_town(tab, base, tmp_path):
    """票去哪了：選到的鄉鎮存圖時要留著資料的顏色；雙胞胎頁自己那一格本來就是底色。"""
    p = tab()
    for url, plain in (("flow.html#t=台南市/七股", False), ("twins.html#t=台南市/七股", True)):
        p.goto(base + url)
        until(p, "!!document.querySelector('.map path.me')")
        d, fill, card = p.evaluate("""(()=>{const e=document.querySelector('.map path.me'),x=document.createElement('i');x.style.color=getComputedStyle(document.documentElement).getPropertyValue('--card');document.body.append(x);
          return[e.getAttribute('d'),getComputedStyle(e).fill,getComputedStyle(x).color]})()""")
        svg = save(p, "svg", tmp_path).read_text(encoding="utf-8")
        got = svg.split(f'<path d="{d}" fill="')[1].split('"')[0]
        assert got == fill and (fill == card) == plain, url


def test_year_button_keeps_focus(tab, base):
    p = tab()
    village(p, base, "#c=台北市&m=lead")
    until(p, "!!document.querySelector('#y [data-y=\"2020\"]')")
    p.click("#y [data-y='2020']")
    assert p.evaluate("document.activeElement.dataset.y") == "2020"


def test_seats_curve_is_not_recomputed_while_dragging(tab, base):
    p = tab()
    p.goto(base + "seats.html#y=2008&s=mmp&t=0&m=dhondt&l=1")
    until(p, "S.y==='2008'&&memo.rs.length===41")
    assert p.evaluate("(()=>{const a=memo.rs;$('#w').value='3';$('#w').oninput({target:$('#w')});return a===memo.rs&&S.w===3})()")
    assert p.evaluate("(()=>{const a=memo.rs;$('#t').value='5';$('#t').oninput({target:$('#t')});return a!==memo.rs})()")


def test_redraw_share_is_one_outcome(tab, base):
    """「跟現在一樣」是現在那個席次的比例，不能把不同席次的加起來。"""
    p = tab()
    p.goto(base + "seats.html#r=-13&c=高雄市")
    until(p, "S.r===-13&&S.c==='高雄市'")
    want = p.evaluate("pc(ALLR[S.c].main.seats['-13'][ALLR[S.c].now.seats['-13']])")
    assert f"有 {want} 結果一樣" in p.inner_text("#rans")


PLAIN = {u.split("#")[0]: js for u, js in reversed(PAGES.items())}  # 同一頁有好幾種看法時用第一個
CARRY = {"index.html": "c=高雄市&u=左營", "village.html": "c=高雄市&t=左營", "redraw.html": "c=高雄市&at=高雄市/左營", "scenario.html": "at=高雄市/左營", "needle.html": "at=高雄市/左營", "cliffs.html": "at=高雄市/左營", "causal.html": "at=高雄市/左營", "personal-vote.html": "at=高雄市/左營", "turf.html": "at=高雄市/左營", "drift.html": "at=高雄市/左營", "runoff.html": "at=高雄市/左營", "turnout.html": "at=高雄市/左營", "gender.html": "at=高雄市/左營", "careers.html": "at=高雄市/左營", "third-party.html": "at=高雄市/左營", "sntv-game.html": "at=高雄市/左營", "seats.html": "at=高雄市/左營", "catalog.html": "at=高雄市/左營"}


def nav_hashes(p) -> dict[str, str]:
    return p.evaluate("Object.fromEntries([...document.querySelectorAll('.nav a')].map(a=>[a.getAttribute('href').split('#')[0],decodeURIComponent(a.getAttribute('href').split('#')[1]||'')]))")


@pytest.mark.parametrize("url", list(PLAIN))
def test_nav_carries_the_town(tab, base, url):
    """在哪一頁都一樣：帶著左營來，導覽列每個連結都帶著左營走。"""
    p = tab()
    p.goto(base + url + "#" + quote(CARRY.get(url, "t=高雄市/左營"), safe="=&/"))
    until(p, PLAIN[url])
    want = {u: CARRY.get(u, "t=高雄市/左營") for u in PLAIN}
    for _ in range(50):
        if nav_hashes(p) == want:
            break
        p.wait_for_timeout(100)
    assert nav_hashes(p) == want


@pytest.mark.parametrize("url", list(PLAIN))
def test_nav_does_not_carry_a_default(tab, base, url):
    """沒選過地方時，頁面自己挑的例子（大安區、天玉里…）不能當成使用者選的。"""
    p = tab()
    p.goto(base + url)
    until(p, PLAIN[url])
    p.wait_for_timeout(300)
    assert set(nav_hashes(p).values()) == {""}


def test_nav_walks_through_pages(tab, base):
    """在走勢頁換地方，一路點過去；中間經過沒有鄉鎮的席次頁也不會掉。"""
    p = tab()
    p.goto(base + "history.html")
    until(p, PAGES["history.html"])
    p.evaluate("location.hash='t=高雄市/左營'")
    for group, url in (("選制", "seats.html"), ("地方", "twins.html"), ("選制", "redraw.html"), ("地圖", "village.html"), ("地圖", "index.html"), ("地方", "profile.html")):
        until(p, f"document.querySelector(`.nav a[href^='{url}']`).getAttribute('href').includes('左營')")
        p.click(f".nav button:text-is('{group}')")
        p.click(f".nav a[href^='{url}']")
        p.wait_for_url(re.compile(url.replace(".html", "")))
        until(p, PLAIN[url])
    assert "高雄市左營區" in p.inner_text("#name")


@pytest.mark.parametrize("width", [320, 768, 1080])
def test_nav_opens_and_closes(tab, base, width):
    p = tab(width)
    p.goto(base + "history.html")
    until(p, PAGES["history.html"])
    b = p.locator(".nav button:visible").first
    link = p.locator(".nav a[href='village.html']")
    assert not link.is_visible()
    b.focus()
    p.keyboard.press("Enter")
    assert link.is_visible() and b.get_attribute("aria-expanded") == "true"
    scan(p, f"導覽列打開 {width}px")
    p.keyboard.press("Escape")
    assert not link.is_visible() and b.evaluate("e=>e===document.activeElement")
    b.click()
    p.mouse.click(3, 500)
    assert not link.is_visible()


@pytest.mark.parametrize("url", list(PLAIN))
def test_nav_fits_the_first_row(tab, base, url):
    """導覽列跟右上角兩個鈕同一列，不把內容往下推；最窄的手機也不溢出。"""
    p = tab(320)
    p.goto(base + url)
    until(p, PLAIN[url])
    p.click(".nav button:visible")
    assert p.evaluate("(q=>[document.documentElement.scrollWidth-innerWidth,q('.nav').top-q('.prefs').top])(s=>document.querySelector(s).getBoundingClientRect())") == [0, 0]
    box = p.evaluate("(({left,right,bottom})=>[left>=0,right<=innerWidth,bottom<=innerHeight])(document.querySelector('#nav-all').getBoundingClientRect())")
    assert box == [True, True, True]


def test_scenario(tab, base, tmp_path):
    p = tab()
    p.goto(base + "scenario.html")
    until(p, PAGES["scenario.html"])
    assert "不是預測" in p.inner_text(".warn") and "2020 年超出" in p.inner_text("#backsay") and p.locator("#reset").is_hidden()
    first = p.inner_text("#ans")
    p.focus("#g")
    for _ in range(6):
        p.keyboard.press("ArrowRight")
    until(p, "S.g===3&&document.querySelector('#gv').textContent.startsWith('+3')")
    assert p.inner_text("#ans") != first and p.evaluate("location.hash") == "#g=3"
    three = p.evaluate("[R.most[0],R.most[1],R.most[2],R.n]")
    assert three[1] > three[0] and p.evaluate("R.wins.every(w=>w.reduce((a,b)=>a+b)===R.n)")
    p.fill("#y", "10")
    until(p, "document.querySelector('#hint').textContent.includes('20–39')")
    p.select_option("#yl", "2")
    until(p, "!document.querySelector('#hint').textContent")
    p.locator("#map circle.d").first.focus()  # 鍵盤走到別的選區再選
    p.keyboard.press("ArrowDown")
    p.keyboard.press("Enter")
    until(p, "S.d>=0&&document.querySelector('#one b')")
    assert p.evaluate("document.activeElement.getAttribute('aria-pressed')") == "true"
    p.locator("#tip button").nth(3).click()
    assert p.evaluate("document.activeElement.dataset.d===String(S.d)&&document.querySelector('#d').value===String(S.d)")
    link, said = p.url, p.inner_text("#ans")
    q = tab(390)
    q.goto(link)
    until(q, PAGES["scenario.html"])
    assert q.inner_text("#ans") == said  # 同一個網址在別的裝置看到一樣的結果
    fits(q, "情境沙盤 390px")
    rows = rows_of(save(p, "csv", tmp_path))
    assert len(rows) == 74 and abs(sum(float(r[6]) for r in rows[1:]) - 100) < 5
    svg = save(p, "svg", tmp_path).read_text(encoding="utf-8")
    assert svg.count("<circle") >= 73 and "不是預測" in svg and "過半 57 席" in svg and "民進黨 +3" in svg
    save(p, "png", tmp_path)
    p.click("#reset")
    assert p.inner_text("#ans") == first


@pytest.mark.parametrize("h", ["#b=99&g=abc&w=&n=1e9&y=NaN&yl=7&e=5&d=沒有這一區", "#%", "#d=<img src=x>", "#b=__proto__&e=constructor"])
def test_scenario_bad_url(tab, base, h):
    p = tab()
    p.goto(base + "scenario.html" + h)
    until(p, PAGES["scenario.html"])
    assert p.evaluate("['b','g','w','n','y','o','e'].every(k=>S[k]===0)&&S.d===-1")
    clean(p, h)


def test_scenario_over_the_limit(tab, base):
    """三黨加起來超過 100%：寫出實際用多少，沒動的黨政黨票不變；全部下降：說明那些票沒有給小黨。"""
    p = tab()
    p.goto(base + "scenario.html")
    until(p, PAGES["scenario.html"])
    tpp = p.inner_text("#wv")
    assert p.inner_text("#limit") == ""
    p.goto(base + "scenario.html#b=15&g=15")
    p.reload()
    until(p, PAGES["scenario.html"])
    assert "超過 100%" in p.inner_text("#limit") and "國民黨 +3.6、民進黨 +3.6" in p.inner_text("#limit") and p.inner_text("#wv") == tpp
    p.goto(base + "scenario.html#b=-15&g=-15&w=-15")
    p.reload()
    until(p, PAGES["scenario.html"])
    assert "少了 45 點" in p.inner_text("#limit") and "19.6%" in p.inner_text("#bv")


def test_needle(tab, base, tmp_path):
    p = tab()
    p.goto(base + "needle.html")
    until(p, PAGES["needle.html"])
    assert "不是即時開票" in p.inner_text("#warn") and "不等於有問題或舞弊" in p.inner_text("main")
    assert p.evaluate("S.k") == 10 and p.locator("#rtbl a").count() > 0 and p.evaluate("location.hash") == ""
    p.focus("#k")
    p.keyboard.press("ArrowRight")
    assert p.evaluate("location.hash") == "#k=11" and "11%" in p.inner_text("#live")
    until(p, "document.querySelector('#rsay').textContent.includes(num(RUN.M[10]))")  # 拖滑桿時名單晚一點才算，停下來要跟上
    p.click("#call")
    k = p.evaluate("S.k")
    assert p.evaluate("Math.max(...RUN.step[S.k-1].p)>.99") and p.evaluate(f"RUN.step.slice(0,{k - 1}).every(s=>Math.max(...s.p)<=.99)")
    p.click("#flip")
    assert p.evaluate("topOf(RUN.step[S.k-1].naive)===topOf(RUN.step[99].naive)&&(S.k===1||topOf(RUN.step[S.k-2].naive)!==topOf(RUN.step[99].naive))")
    p.select_option("#speed", "60")
    p.click("#go")
    until(p, "S.k===100&&!playing")
    assert p.inner_text("#go") == "從頭播放" and p.evaluate("RUN.step[99].all.cov.every(x=>Math.abs(x)<1e-15)")
    cells = p.locator("#tbl tr").nth(1).locator("td").all_inner_texts()
    assert cells[0].strip() == "賴清德" and cells[2] == "40.1%" and cells[5] == "40.05%"  # 開完就是官方結果
    p.click("#go")
    until(p, "S.k>5")
    p.click("#go")
    assert p.inner_text("#go") == "播放"
    link = base + "needle.html#r=L&o=K&k=5"
    p.goto(link)
    until(p, "RUN.key==='LK'&&RUN.done")
    said = p.inner_text("#ans")
    q = tab(390)
    q.goto(link)
    until(q, PAGES["needle.html"])
    assert q.inner_text("#ans") == said
    fits(q, "開票之夜 390px")
    rows = rows_of(save(p, "csv", tmp_path))
    assert len(rows) == 24 and rows[1][0] == "全國"
    svg = save(p, "svg", tmp_path).read_text(encoding="utf-8")
    assert "不是即時開票" in svg and svg.count("<path") >= 12
    save(p, "png", tmp_path)


def test_needle_feed(tab, base, tmp_path):
    """下載的進度檔讀回來，推估要跟重播同一個進度完全一樣；壞檔案不會弄壞畫面。"""
    p = tab()
    p.goto(base + "needle.html#k=5")
    until(p, PAGES["needle.html"])
    want = p.evaluate("RUN.step[4].all")
    with p.expect_download() as d:
        p.click("#out")
    f = tmp_path / "feed.json"
    d.value.save_as(f)
    data = json.loads(f.read_text(encoding="utf-8"))
    assert data["format"] == "needle-1" and len(data["boxes"]) == 890
    said = p.inner_text("#ans")
    for bad in ("不是 JSON", "null", "[]", '{"format":"needle-1","race":"__proto__","boxes":[]}', json.dumps({**data, "boxes": data["boxes"][:20]}), json.dumps({**data, "boxes": [[*data["boxes"][0][:4], -1, 0, 0, 0, 0], *data["boxes"][1:]]})):
        b = tmp_path / "bad.json"
        b.write_text(bad, encoding="utf-8")
        p.set_input_files("#file", b)
        until(p, "document.querySelector('#feed').textContent.startsWith('讀不進去')")
        assert p.inner_text("#ans") == said
        p.evaluate("document.querySelector('#feed').textContent=''")
    f.write_text(json.dumps({**data, "boxes": [*data["boxes"], ["沒有", "這個", "<img src=x>", 1, 1, 1, 1, 1, 1]]}, ensure_ascii=False), encoding="utf-8")
    p.set_input_files("#file", f)
    until(p, "RUN.key.startsWith('feed')&&RUN.done")
    got = p.evaluate("RUN.step[RUN.step.length-1].all")
    assert all(abs(a - b) < 1e-12 for a, b in zip(got["share"] + got["cov"], want["share"] + want["cov"]))
    assert "讀進 890 個投開票所，另外 1 筆" in p.inner_text("#feed") and p.locator("#warn").is_visible() and "非官方" in p.inner_text("#warn") and "最後結果" not in p.inner_text("#tbl")
    p.click("#back")
    until(p, "RUN.key==='Psize'&&RUN.done")
    assert p.locator("#warn").is_visible() and p.evaluate("S.k") == 10
    clean(p, "讀進開票檔")


def test_needle_feed_without_valid_votes(tab, base, tmp_path):
    """剛開票時可能還沒有有效票：前面的步驟、整個縣市都是 0，畫面不能壞；一張都沒有就說讀不進去。"""
    p = tab()
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.goto(base + "needle.html#k=5")
    until(p, PAGES["needle.html"])
    said, rule = p.inner_text("#ans"), p.inner_text("#oksay")
    f = tmp_path / "zero.json"

    def feed(race, rows):
        f.write_text(json.dumps({"format": "needle-1", "race": race, "boxes": rows}, ensure_ascii=False), encoding="utf-8")
        p.set_input_files("#file", f)

    every = p.evaluate("Array.from({length:D.n},(_,i)=>{const q=place(i),V=D.races.L;return[q.c,q.t,q.v,q.no,V[0][i],V[1][i],V[2][i],V[3][i],V[4][i]]})")
    empty = lambda r: [*r[:4], 0, 0, 0, 0, 5]  # noqa: E731
    feed("L", [empty(r) for r in every[:150]])
    until(p, "document.querySelector('#feed').textContent.startsWith('讀不進去')")
    assert "有效票" in p.inner_text("#feed") and p.inner_text("#ans") == said and p.inner_text("#oksay") == rule and not p.locator("#order").is_disabled()
    home = [r for r in every if r[0] == "連江縣"]  # 全部開完、全部沒有有效票的縣市
    feed("L", [*map(empty, home), *map(empty, every[:400]), *(r for r in every[400:2000] if r[0] != "連江縣")])
    until(p, "RUN.key.startsWith('feed')&&RUN.done")
    assert p.inner_text("#oksay") != rule and p.input_value("#race") == "L"  # 換了選舉，準不準的說明也要換
    row = p.locator("#ctbl tr", has_text="連江縣").inner_text()
    assert row.count("—") == 6 and "黨" not in row
    for k in range(1, p.evaluate("RUN.M.length") + 1):
        p.evaluate("k=>go(k)", k)
        assert p.evaluate("RUN.step[S.k-1].naive.every(Number.isFinite)&&!/NaN/.test($('#curve').innerHTML+$('#dial').innerHTML+JSON.stringify(exportSpec().table)+JSON.stringify(RUN.step[S.k-1].county))")
        clean(p, f"零有效票 第 {k} 步")
    assert not errors


@pytest.mark.parametrize("h", ["#r=__proto__&o=constructor&v=9&k=999", "#k=0", "#k=-3&r=<b>", "#%"])
def test_needle_bad_url(tab, base, h):
    p = tab()
    p.goto(base + "needle.html" + h)
    until(p, PAGES["needle.html"])
    assert p.evaluate("[S.r,S.o,S.v,S.k].join()") == "P,size,1,10"
    clean(p, h)


def test_cliffs(tab, base, tmp_path):
    p = tab()
    p.goto(base + "cliffs.html")
    until(p, PAGES["cliffs.html"])
    assert p.locator("#list tr").count() == 31 and p.evaluate("location.hash") == ""
    assert "內惟里" in p.inner_text("#h") and "沒有一條" in p.inner_text("#test")
    p.click("#more")
    assert p.locator("#list tr").count() == 201
    p.focus("#map .cut[tabindex='0']")
    p.keyboard.press("ArrowDown")
    assert p.evaluate("document.activeElement.dataset.e") == p.evaluate("String(F.metric.three.list[1][0])") and "e=" in p.evaluate("location.hash")
    p.keyboard.press("ArrowUp")
    p.keyboard.press("ArrowUp")
    assert p.evaluate("document.activeElement.dataset.e") == p.evaluate("String(F.metric.three.list[199][0])")
    p.select_option("#f", "2")
    n = p.evaluate("rows().length")
    assert p.locator("#map .cut").count() == n == p.evaluate("F.metric.three.kind[2]")
    p.select_option("#c", "高雄市")
    assert 0 < p.evaluate("rows().length") < n and p.evaluate("map.getAttribute('viewBox')!==F.vb.join(' ')")
    p.locator("#list button").nth(1).click()
    link, said = p.evaluate("location.href"), p.inner_text("#h")
    q = tab(390)
    q.goto(link)
    until(q, "document.querySelectorAll('#list tr').length>1")
    assert q.inner_text("#h") == said
    fits(q, "斷崖 390px")
    p.select_option("#x", "mix")
    p.select_option("#f", "")
    p.select_option("#c", "")
    rows = rows_of(save(p, "csv", tmp_path))
    assert len(rows) == 201 and rows[1][0] == "1"
    assert save(p, "svg", tmp_path).read_text(encoding="utf-8").count("<path") > 700
    save(p, "png", tmp_path)
    p.select_option("#c", "澎湖縣")
    p.select_option("#f", "0")
    assert "沒有前 200 名" in p.inner_text("#list") and p.locator("#side").is_hidden()
    clean(p, "斷崖")


@pytest.mark.parametrize("pick", ["c=高雄市", "f=0"])
def test_cliffs_link_to_a_filtered_out_cliff(tab, base, pick):
    """網址指定的斷崖不在篩選結果裡：改看第一條，地圖仍然可以用鍵盤進去。"""
    p = tab()
    p.goto(base + "cliffs.html#" + pick)
    until(p, "document.querySelectorAll('#map .cut').length>0")
    first, said = p.evaluate("String(rows()[0].e)"), p.inner_text("#h")
    out = p.evaluate("(()=>{const s=new Set(rows().map(r=>r.e));return keyOf(F.metric.three.list.find(r=>!s.has(r[0]))[0])})()")
    p.goto("about:blank")
    p.goto(base + f"cliffs.html#{pick}&e={quote(out)}")
    until(p, "document.querySelectorAll('#map .cut').length>0")
    on = p.locator("#map .cut[tabindex='0']")
    assert on.count() == 1 and on.get_attribute("data-e") == first and p.inner_text("#h") == said and "e=" not in p.evaluate("location.hash")


def test_cliff_regions_and_geojson(tab, base, tmp_path):
    p = tab()
    p.goto(base + "cliffs.html#m=zone&b=same&k=4")
    until(p, "document.querySelectorAll('#t1 tr').length===5")
    assert "不是" in p.inner_text("#river") and p.locator("#setcut").is_hidden()
    p.focus("#k")
    p.keyboard.press("ArrowRight")
    assert p.locator("#t1 tr").count() == 6 and p.evaluate("location.hash") == "#m=zone&b=same&k=5"
    p.select_option("#b", "long")
    assert "南投和雲林" in p.inner_text("#river")
    p.select_option("#b", "same")
    for k in range(4, 23):  # 區號不能疊在一起
        p.evaluate("k=>{S.k=k;draw()}", k)
        assert p.evaluate("(b=>b.length===S.k&&b.every((x,i)=>b.slice(i+1).every(y=>x.right<=y.left||y.right<=x.left||x.bottom<=y.top||y.bottom<=x.top)))([...document.querySelectorAll('#map text')].map(t=>t.getBoundingClientRect()))"), k
    p.evaluate("S.k=5;S.b='long';draw()")
    # GeoJSON：外環逆時針、洞順時針，座標都在台灣
    def geo(name):
        with p.expect_download() as d:
            p.click("#geo")
        d.value.save_as(tmp_path / name)
        return json.loads((tmp_path / name).read_text(encoding="utf-8"))
    z = geo("z.geojson")
    assert len(z["features"]) == 348 and {f["properties"]["區"] for f in z["features"]} == set(range(1, 6))
    for f in z["features"]:
        for poly in f["geometry"]["coordinates"]:
            for i, r in enumerate(poly):
                assert r[0] == r[-1] and all(119 < x < 122.2 and 21.8 < y < 25.4 for x, y in r)
                turn = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:]))
                assert (turn > 0) == (i == 0)
    p.click("[data-mode=cut]")
    c = geo("c.geojson")
    assert len(c["features"]) == 200 and all(119 < x < 122.2 and 21.8 < y < 25.4 for f in c["features"] for line in f["geometry"]["coordinates"] for x, y in line)
    clean(p, "分區")


@pytest.mark.parametrize("h", ["#x=__proto__&f=9&c=constructor&e=a,b", "#m=zone&b=toString&k=99", "#k=-1&m=<b>", "#%"])
def test_cliffs_bad_url(tab, base, h):
    p = tab()
    p.goto(base + "cliffs.html" + h)
    until(p, "document.querySelector('#ans').textContent.length>20")
    assert p.evaluate("[S.x,S.f,S.c,S.b,S.k].join()") == "three,,,long,10"
    clean(p, h)


# 量看得見的文字與方塊離內容邊界多遠。故意的不算：表格、圖、選單、清單按鈕、可以左右滑的列、浮在地圖上的東西；地圖頁手機版的地圖與表格是滿版
EDGES = r"""()=>{const m=document.querySelector('main'),b=m.getBoundingClientRect(),c=getComputedStyle(m),L=b.left+parseFloat(c.paddingLeft),R=b.right-parseFloat(c.paddingRight),bad=[];
const boxy=s=>s.backgroundColor!=='rgba(0, 0, 0, 0)'||(s.borderLeftStyle!=='none'&&parseFloat(s.borderLeftWidth)>0),slides=e=>{for(let p=e.parentElement;p&&p!==m;p=p.parentElement)if(/auto|scroll/.test(getComputedStyle(p).overflowX))return true;return false};
for(const e of m.querySelectorAll('*')){if(e.closest('svg,table,canvas,script,style,select,noscript,nav,.map,.maps,.panel,button.row')||!e.checkVisibility({opacityProperty:true,visibilityProperty:true})||slides(e))continue;const s=getComputedStyle(e),q=e.getBoundingClientRect();if(q.width<2||q.height<2||/fixed|absolute/.test(s.position))continue;
let l=null,r=null;if(boxy(s)){l=q.left;r=q.right}else for(const n of e.childNodes)if(n.nodeType===3&&n.data.trim()){const g=document.createRange();g.selectNodeContents(n);for(const x of g.getClientRects())if(x.width>1)l=Math.min(l??1e9,x.left)}
if(l===null)continue;let box=null;for(let p=e.parentElement;p&&p!==m;p=p.parentElement)if(boxy(getComputedStyle(p))){box=p;break}
let a=L,z=R;if(box){const k=box.getBoundingClientRect(),y=getComputedStyle(box);if(k.width<150)continue;a=k.left+parseFloat(y.borderLeftWidth)+parseFloat(y.paddingLeft);z=k.right-parseFloat(y.borderRightWidth)-parseFloat(y.paddingRight)}
if(e.matches('.tblwrap')&&innerWidth<820)continue;const who=e.tagName+(e.id?'#'+e.id:'')+(e.className?'.'+e.className:'')+' '+e.textContent.trim().slice(0,12);
if(l-a<-1||(l-a>1&&l-a<=10))bad.push(['左',+(l-a).toFixed(1),who]);if(r!==null&&(r-z>1||(z-r>1&&z-r<=10&&/block|grid|flex/.test(s.display)&&!e.matches('button,a,label,i,b,span'))))bad.push(['右',+(z-r).toFixed(1),who])}
return{gutter:[L,document.documentElement.clientWidth-R].map(x=>+x.toFixed(1)),over:document.documentElement.scrollWidth-innerWidth,bad}}"""


@pytest.mark.parametrize("url", [u for u in PAGES if "#" not in u] + ["bellwether.html", "village.html"])
def test_edges(tab, base, url):
    """每一頁的頁首、內容、頁尾切齊同一條線（差 1px 內），左右留白每頁一樣，最窄 320 也不會左右滑。"""
    p = tab()
    p.goto(base + url, wait_until="load")
    until(p, PAGES.get(url, "document.querySelector('main').innerText.length>200"))
    for w, gutter in ((320, 14), (390, 15.6), (768, 24), (1440, 144), (1920, 384)):
        p.set_viewport_size({"width": w, "height": 900})
        p.wait_for_timeout(150)
        r = p.evaluate(EDGES)
        assert r["over"] <= 0 and not r["bad"], (url, w, r)
        assert all(abs(g - gutter) <= 1 for g in r["gutter"]), (url, w, r["gutter"])
        if url == "index.html" and w < 820:  # 底部面板跟上面的內容同一條線
            assert abs(p.evaluate("document.querySelector('#panel>*').getBoundingClientRect().left") - gutter) <= 1


def test_drift(tab, base):
    """實際年份與推估分開標；選縣市會換說明與鄉鎮表；網址記得住。"""
    p = tab()
    p.goto(base + "drift.html")
    until(p, PAGES["drift.html"])
    assert "不是預測" not in p.inner_text("#kind") and "機率" not in p.inner_text("#seats")
    p.select_option("#w", "2017")
    assert "跟現行的分法一樣" in p.inner_text("#ans")
    p.select_option("#w", "trend")
    assert "這是推估" in p.inner_text("#kind") and "機率" in p.inner_text("#seats") and "w=trend" in p.url
    p.click("#seats button[data-c=新竹市]")
    assert p.input_value("#c") == "新竹市" and "新竹市" in p.inner_text("#ans") and p.locator("#towns tr").count() == 4
    p.goto(base + "drift.html#w=__proto__&c=x")
    p.reload()
    until(p, PAGES["drift.html"])
    assert p.input_value("#w") == "2026" and p.input_value("#c") == ""


def test_careers(tab, base):
    """點表格的數字換名單、全部列出、換縣市與屆次；網址記得住，亂給不會壞。"""
    p = tab()
    p.goto(base + "careers.html")
    until(p, PAGES["careers.html"])
    assert "43,092" in p.inner_text("#ans") and p.locator("#jobs tr").count() == 16
    p.click("[data-j='3-4']")
    assert "縣市長 → 總統" in p.inner_text("#jobhead") and "韓國瑜" in p.inner_text("#jobs") and "高雄市長（國民黨）" in p.inner_text("#jobs")
    p.click("[data-t='2-0']")
    assert "無黨籍 → 國民黨" in p.inner_text("#turnhead") and "362 次裡" in p.inner_text("#turnnote")
    p.click("[data-all=ta]")
    assert p.locator("#turns tr").count() > 200 and p.locator("#jobs tr").count() < 16
    p.select_option("#c", "花蓮縣")
    p.select_option("#y", label="2018")
    assert "花蓮縣 2018 年：33 席" in p.inner_text("#here")
    p.reload()
    until(p, "document.querySelector('#c').value==='花蓮縣'")
    assert "縣市長 → 總統" in p.inner_text("#jobhead") and "無黨籍 → 國民黨" in p.inner_text("#turnhead") and "2018" in p.inner_text("#townhead")
    p.click("[data-c='台南市']")
    assert p.input_value("#c") == "台南市"
    p.goto(base + "careers.html#j=0-0&t=9-9&c=__proto__&y=1997/98")
    p.reload()
    until(p, PAGES["careers.html"])
    assert "縣市議員 → 立委" in p.inner_text("#jobhead") and p.input_value("#c") == "" and "2026" in p.inner_text("#here")


def test_gender(tab, base):
    """換層級、政黨、屆次、增減與地方都會跟著變；沒參選過的政黨不能選；網址記得住，亂給不會壞。"""
    p = tab()
    p.goto(base + "gender.html")
    until(p, PAGES["gender.html"])
    assert "23.0%" in p.inner_text("#ans") and "看不出" in p.inner_text("#test") and "123 席" in p.inner_text("#quota")
    assert p.locator("#one tr").count() == 9 and p.locator("#svg path").count() == 368
    p.click("#who [data-w=c]")
    assert "候選人" in p.get_attribute("#lines", "aria-label")
    p.select_option("#p", "2")
    assert "民眾黨" in p.inner_text("#say") and p.locator("#one tr").count() == 3
    p.select_option("#l", "C")
    assert "縣市長" in p.inner_text("#say") and p.input_value("#p") == "2"
    p.select_option("#l", "L")
    p.select_option("#p", "")
    assert p.locator("#one tr").count() == 10 and "79" in p.inner_text("#one")
    p.select_option("#c", "高雄市")
    p.select_option("#u", label="楠梓區")
    assert "高雄市楠梓區：37 位裡有 18 位女性" in p.inner_text("#here") and "at=高雄市/楠梓" in unquote(p.url)
    p.select_option("#m", "d")
    assert "增加最多" in p.inner_text("#ends") and p.locator("#y option[disabled]").count() == 2
    p.reload()
    until(p, "document.querySelector('#m').value==='d'")
    assert "楠梓區" in p.inner_text("#here") and p.input_value("#l") == "L"
    p.goto(base + "gender.html#w=x&l=__proto__&p=99&y=1&m=z&at=__proto__")
    p.reload()
    until(p, PAGES["gender.html"])
    assert [p.input_value("#" + k) for k in "lpym"] == ["T", "", "2026", "s"]


def test_turnout(tab, base):
    """換選舉、換屆、換政黨、換地方都會跟著變；斜率跟表一樣；同日的按鈕會換地圖；網址記得住，亂給不會壞。"""
    p = tab()
    p.goto(base + "turnout.html")
    until(p, PAGES["turnout.html"])
    assert "不是因果" in p.inner_text("main") and p.locator("#svg path").count() == 368 == p.locator("#dots circle").count()
    slope = "+(+document.querySelector('#dots').dataset.b).toFixed(2)"
    assert p.evaluate(slope) == .67 and "+0.67" in p.inner_text("#one")
    p.select_option("#p", "d")
    assert p.evaluate(slope) == -.49
    p.focus("#fx [data-y='2004-2008']")
    p.keyboard.press("Enter")
    assert "2004 → 2008" in p.inner_text("#h") and p.evaluate(slope) == .31 and p.evaluate("document.activeElement.dataset.y") == "2004-2008"
    p.click("#tabs [data-l=V]")
    assert not p.is_visible("#spot") and "7,488 個村里" in p.inner_text("#one")
    p.click("#tabs [data-l=M]")
    assert p.locator("#dots circle").count() == 302 and p.locator("#fx [data-y]").count() == 3
    p.select_option("#c", "高雄市")
    p.select_option("#u", label="左營區")
    assert "高雄市左營區" in p.inner_text("#say") and "at=高雄市/左營" in unquote(p.url)
    p.select_option("#b", "-")
    assert "差" not in p.inner_text("#rank tr >> nth=0")
    p.click("#same [data-b=R2022]")
    assert p.input_value("#a") == "M2022" and "18 歲" not in p.inner_text("#say") and "2022 修憲複決" in p.inner_text("#rank")
    p.click("#same [data-b=R7]")
    assert "18 歲" in p.inner_text("#say")
    p.reload()
    until(p, "document.querySelector('#b').value==='R7'")
    assert "左營區" in p.inner_text("#say") and p.get_attribute("#tabs [data-l=M]", "aria-pressed") == "true"
    p.goto(base + "turnout.html#l=x&y=__proto__&p=1&a=toString&b=constructor&m=z&at=__proto__")
    p.reload()
    until(p, PAGES["turnout.html"])
    assert [p.input_value("#" + k) for k in "pabm"] == ["k", "P2020", "R17", "b"]


def test_runoff(tab, base):
    """調比例會重算；點圖或清單會換一場；席次表跟著變；網址記得住；亂給的網址不會壞。"""
    p = tab()
    p.goto(base + "runoff.html")
    until(p, PAGES["runoff.html"])
    assert "不是預測" in p.inner_text("main") and p.locator("#dots circle").count() == 158 and "2024 總統" in p.inner_text("#oh")
    p.fill("#p", "50")
    assert "有 0 場會換人" in p.inner_text("#ans") and "→ 36（0）" in p.inner_text("#seats")
    p.fill("#p", "100")
    assert "有 158 場會換人" in p.inner_text("#ans") and "103 個換人" in p.inner_text("#seatsay")
    p.select_option("#t", "C")
    p.select_option("#c", "台北市")
    assert p.inner_text("#oh") == "2018 台北市" and p.locator("#dots circle").count() == 3
    p.click("#list button[data-r=C1994台北市]")
    assert p.inner_text("#oh") == "1994 台北市" and "r=C1994台北市" in unquote(p.url)
    p.reload()
    until(p, "document.querySelectorAll('#dots circle').length===3")
    assert p.input_value("#p") == "100" and p.inner_text("#oh") == "1994 台北市"
    p.goto(base + "runoff.html#t=__proto__&c=x&p=999&a=7&r=x")
    p.reload()
    until(p, PAGES["runoff.html"])
    assert [p.input_value("#" + k) for k in "tcpa"] == ["", "", "60", "0"]


def test_turf(tab, base):
    """選舉種類、屆別、選區；點圖上的點會換選區；同黨比較與距離圖跟著換；網址記得住。"""
    p = tab()
    p.goto(base + "turf.html")
    until(p, PAGES["turf.html"])
    assert p.input_value("#y") == "2026" and p.locator("#size tr").count() == 5
    p.select_option("#d", "台中市第2選區")
    assert "台中市第2選區" in p.inner_text("#ans") and p.locator("#heat tr").count() > 4 and "重疊" in p.inner_text("#pairs")
    p.select_option("#t", "L")
    assert p.input_value("#y") == "2024" and p.locator("#d option").count() == 48 and "t=L" in p.url
    before = p.inner_text("#nearnote")
    p.select_option("#n", "3")
    assert p.inner_text("#nearnote") != before and p.locator("#near circle").count() > 20
    p.goto(base + "turf.html#t=x&y=1999&d=__proto__&n=9999")
    p.reload()
    until(p, PAGES["turf.html"])
    assert p.input_value("#t") == "T" and p.input_value("#d") == "" and p.input_value("#n") == "0"


def test_personal_vote(tab, base):
    """選屆別、政黨、選區；點圖上的點與排名都會換到那一區；網址記得住。"""
    p = tab()
    p.goto(base + "personal-vote.html")
    until(p, PAGES["personal-vote.html"])
    before = p.locator("#dots circle").count()
    p.select_option("#p", "k")
    assert 0 < p.locator("#dots circle").count() < before
    p.select_option("#d", "高雄市第3選區")
    assert "李柏毅" in p.inner_text("#ans") and p.locator("#towns tr").count() == 3 and "p=k" in p.url
    assert "台東" not in p.inner_text("#best") and "花蓮" not in p.inner_text("#best") + p.inner_text("#least")  # 兩張票的選民不同，差距不準
    p.click("#best button >> nth=0")
    assert p.input_value("#p") == "all" and p.input_value("#y") in p.inner_text("#dh") and p.locator("#who tr.me").count() == 1
    p.goto(base + "personal-vote.html#y=1999&p=x&k=9&d=__proto__")
    p.reload()
    until(p, PAGES["personal-vote.html"])
    assert p.input_value("#y") == "2024" and p.input_value("#d") == ""


def test_causal(tab, base, tmp_path):
    p = tab()
    p.goto(base + "causal.html")
    until(p, PAGES["causal.html"])
    assert p.evaluate("location.hash") == "" and "沒有一個過關" in p.inner_text("#main") and "看不出影響" in p.inner_text("#ans")
    for e in ("all", "airport", "khh", "circular", "green", "lrt"):  # 每一種看法都有字、沒有壞掉的數字
        for m in ("did", "scm"):
            for r in ("500", "1000", "2000", "ring"):
                for y in ("dpp", "turnout", "electors", "young"):
                    p.evaluate("([e,m,r,y])=>{Object.assign(S,{e,m,r,y});draw()}", [e, m, r, y])
                    said = p.evaluate("document.querySelector('main').textContent")
                    assert "NaN" not in said and "undefined" not in said and "null" not in said, (e, m, r, y)
                    assert p.locator("#gap").is_visible() == p.evaluate("!!pickOne()")
    p.evaluate("Object.assign(S,BASE);draw()")
    p.click("#sum button[data-e='green']")
    p.select_option("#y", "turnout")
    assert "通車前兩組就走得不一樣" in p.inner_text("#ans") and p.locator("#raw tr").count() == 5
    q = tab(320)
    q.goto(p.evaluate("location.href"))
    until(q, PAGES["causal.html"])
    assert q.inner_text("#ans") == p.inner_text("#ans")
    fits(q, "軌道通車 320px")
    p.select_option("#e", "circular")
    p.select_option("#m", "scm")
    p.select_option("#y", "dpp")
    assert "不能用" in p.inner_text("#ans") and "看不出影響" not in p.inner_text("#ans") and p.locator("#mix tr").count() > 1 and p.locator("#raw").is_hidden()
    rows = rows_of(save(p, "csv", tmp_path))
    assert len(rows) == 577  # 19 個有結果的事件距離 × 6 × 4 次，加合計 4 × 6 × 5，加表頭
    save(p, "svg", tmp_path)
    save(p, "png", tmp_path)
    clean(p, "軌道通車")


@pytest.mark.parametrize("h", ["#m=scm", "#e=airport&m=scm&y=electors", "#e=circular&r=2000"])
def test_causal_export_without_a_chart(tab, base, tmp_path, h):
    """沒有圖可以畫的時候，圖卡只放文字，還是要存得下來。"""
    p = tab()
    p.goto(base + "causal.html" + h)
    until(p, "document.querySelectorAll('#sum tr').length===7&&document.querySelector('#ans').textContent.length>10")
    assert p.locator("#gap").is_hidden()
    svg = save(p, "svg", tmp_path).read_text(encoding="utf-8")
    assert not re.search(r"Infinity|NaN", svg) and 200 < int(re.search(r'height="(\d+)"', svg)[1]) < 1000 and p.inner_text("#ans")[:8] in svg
    assert save(p, "png", tmp_path).stat().st_size > 5000


@pytest.mark.parametrize("name,pick", [("index.html", "#dsSeg button"), ("cliffs.html", ".tabs button"), ("village.html", "#m button")])
def test_forced_colors(tab, base, name, pick):
    """高對比模式：看得出按了哪個鈕，色塊和長條的顏色還在。"""
    p = tab()
    p.emulate_media(forced_colors="active")
    p.goto(base + name)
    until(p, PAGES.get(name, "cells.length&&document.querySelectorAll('#m button').length>1"))
    color = "e=>getComputedStyle(e).backgroundColor"
    on, off = p.locator(pick + "[aria-pressed=true]").first, p.locator(pick + "[aria-pressed=false]").first
    assert on.evaluate(color) != off.evaluate(color)
    marks = p.locator("main i[style*=background],main span[style*=background],main .track,main .meter")
    assert marks.count() and marks.evaluate_all("a=>a.every(e=>getComputedStyle(e).forcedColorAdjust==='none')")


def test_view_transition_between_pages(tab, base):
    """站內換頁有轉場；要求減少動態的人直接換頁。"""
    p = tab()
    p.add_init_script("addEventListener('pagereveal',e=>{window.moved=!!e.viewTransition})")
    for motion, moved in (("no-preference", True), ("reduce", False)):
        p.emulate_media(reduced_motion=motion)
        p.goto(base + "seats.html")
        until(p, PAGES["seats.html"])
        p.evaluate("()=>{setTimeout(()=>{location.href='model.html'})}")
        p.wait_for_url("**/model.html*")
        until(p, PAGES["model.html"])
        assert p.evaluate("window.moved") is moved, motion


def test_causal_picks_the_line_near_the_town(tab, base):
    """導覽列帶著鄉鎮來，就先看那裡的通車；附近沒有新車站的維持五次合在一起。"""
    p = tab()
    for at, want in (("台中市/西屯", "green"), ("桃園市/大園", "airport"), ("新北市/永和", "circular"), ("花蓮縣/玉里", "all")):
        p.goto("about:blank")
        p.goto(base + "causal.html#at=" + quote(at, safe="/"))
        until(p, PAGES["causal.html"])
        assert p.evaluate("S.e") == want


@pytest.mark.parametrize("h", ["#e=__proto__&y=constructor&r=9&m=x", "#at=toString", "#%"])
def test_causal_bad_url(tab, base, h):
    p = tab()
    p.goto(base + "causal.html" + h)
    until(p, PAGES["causal.html"])
    assert p.evaluate("[S.e,S.y,S.r,S.m].join()") == "all,dpp,1000,did"
    clean(p, h)


def test_forced_colors_leaves_text_cells_alone(tab, base):
    """高對比模式：有字的表格格子用系統的字色與底色，只有色塊保留原色。"""
    p = tab()
    p.emulate_media(forced_colors="active")
    p.goto(base + "turf.html")
    until(p, PAGES["turf.html"])
    p.select_option("#d", index=3)
    got = p.evaluate("[...document.querySelectorAll('#heat td')].map(e=>getComputedStyle(e).forcedColorAdjust)")
    assert len(got) > 5 and set(got) == {"auto"}
    assert p.evaluate("getComputedStyle(document.querySelector('#heat i.dot')).forcedColorAdjust") == "none"


@pytest.mark.parametrize("page", ["", "en/"])
def test_trusted_types(tab, base, page):
    """線上版只能寫入檢查過的標記、只能載入自己的程式檔；一般的表格與圖照常。"""
    p = tab()
    p.allow = "Content Security Policy|TrustedTypePolicy"  # 故意違規，瀏覽器會印在 console
    p.goto(base + page + "runoff.html")
    until(p, PAGES["runoff.html"])
    p.evaluate("window.ran=0;window.box=document.createElement('div');document.body.append(box)")
    html = "(s=>{box.textContent='';try{box.innerHTML=s}catch(e){return e.name}return box.childNodes.length})"
    for bad in ("<script>ran=1</script>", "<img src=x onerror=ran=1>", "<svg/onload=ran=1>", '<img title=">" onerror="ran=1">', "<IFRAME src=x>", '<a href="javascript:ran=1">x</a>', '<a href="data:text/html,x">x</a>', '<p srcdoc="x">'):
        assert p.evaluate(html, bad) == "TypeError" and p.evaluate("box.childNodes.length") == 0, bad
    assert p.evaluate(html, '<table><tr><td style="color:red" data-r="1">版本 1.0：A=B</td></tr></table>') == 1
    src = "(u=>{const s=document.createElement('script');try{s.src=u}catch(e){return e.name}return 'ok'})"
    for bad in ("https://example.com/a.js", "//example.com/export.js", "javascript:ran=1", "data:text/javascript,ran=1", "../../export.js", "data/../../x.js", "other.js", "station/x.js#/../y", "blob:x"):
        assert p.evaluate(src, bad) == "TypeError", bad
    for good in ("export.js", "../export.js", "data/m/2022.js?v=ab%2B1&r=2", "../station/63000.js", "villages.js?v=abc", "village/names.js?v=a-2"):
        assert p.evaluate(src, good) == "ok", good
    assert p.evaluate("(()=>{try{trustedTypes.createPolicy('other',{})}catch(e){return e.name}})()") == "TypeError"
    assert p.evaluate("ran") == 0


@pytest.mark.parametrize("name", [n for n in dict.fromkeys(u.split("#")[0] for u in PAGES)])
@pytest.mark.parametrize("up", ["", "en/"])
def test_search_opens_everywhere(tab, base, up, name):
    """每一頁中英文都能用 Ctrl+K 打開，中文和拼音都找得到；Esc 關閉後焦點回到原本的地方。"""
    p = tab()
    p.goto(base + up + name)
    until(p, "document.readyState==='complete'")
    p.focus("[data-find]")
    p.keyboard.press("Control+k")
    until(p, "document.querySelector('.seek[open]')&&document.activeElement.role==='combobox'")
    assert p.locator(".seek [role=option]").count() >= 22
    for q in ("zuoying", "左營"):
        p.fill(".seek input", q)
        first = p.inner_text(".seek [aria-selected=true]")
        assert ("Zuoying" if up else "左營區") in first and p.locator(".seek [role=option]").count() == 3
    p.keyboard.press("Escape")
    assert not p.is_visible(".seek") and p.evaluate("document.activeElement.matches('[data-find]')")


def test_search_keyboard_and_jump(tab, base):
    """上下鍵移動、Enter 前往；輸入法選字時的 Enter 不算；選的地方會帶過去；設定可以直接切換。"""
    p = tab()
    p.goto(base + "seats.html")
    until(p, PAGES["seats.html"])
    p.click("[data-find]")
    until(p, "document.querySelector('.seek[open]')")
    p.fill(".seek input", "鳳山")
    on = "(()=>{const i=document.querySelector('.seek input'),e=document.getElementById(i.getAttribute('aria-activedescendant'));return[e.getAttribute('aria-selected'),e.textContent]})()"
    assert p.evaluate(on)[0] == "true" and "鄉鎮檔案" in p.evaluate(on)[1] and p.inner_text(".seek [role=status]") == "3 個結果"
    p.keyboard.press("ArrowUp")
    assert "村里地圖" in p.evaluate(on)[1]
    p.keyboard.press("ArrowDown")
    p.evaluate("document.querySelector('.seek input').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',isComposing:true,bubbles:true}))")
    assert p.is_visible(".seek")
    p.keyboard.press("Enter")
    p.wait_for_url(lambda u: "profile.html#t=" in u, wait_until="commit")
    until(p, PAGES["profile.html"])
    assert "鳳山" in p.inner_text("#name")
    p.keyboard.press("Control+k")   # 同一頁換地方
    until(p, "document.querySelector('.seek[open]')")
    p.fill(".seek input", "台中 大安")
    p.keyboard.press("Enter")
    until(p, "document.querySelector('#name').textContent.includes('台中市大安')")
    p.keyboard.press("Control+k")
    p.fill(".seek input", "夜間")
    p.keyboard.press("Enter")
    assert p.evaluate("document.documentElement.dataset.theme") == "dark" and not p.is_visible(".seek")
    p.keyboard.press("Control+k")
    p.fill(".seek input", "沒有這個東西")
    assert "找不到" in p.inner_text(".seek [role=status]") and p.locator(".seek [role=option]").count() == 0
    p.keyboard.press("Enter")
    p.mouse.click(5, 5)  # 按外面關閉
    assert not p.is_visible(".seek")


@pytest.mark.parametrize("up", ["", "en/"])
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_search_fits_and_is_accessible(tab, base, up, scheme):
    """320 寬不超出畫面；無障礙檢查 0 項；高對比模式看得出選到哪一個。"""
    p = tab(320, 640)
    p.emulate_media(color_scheme=scheme)
    p.goto(base + up + "runoff.html")
    until(p, PAGES["runoff.html"])
    p.click("[data-find]")
    until(p, "document.querySelector('.seek[open]')")
    p.fill(".seek input", "高雄")
    r = p.evaluate("(r=>[r.left,r.right,r.bottom])(document.querySelector('.seek').getBoundingClientRect())")
    assert r[0] >= 0 and r[1] <= 320 and r[2] <= 640 and p.evaluate("document.documentElement.scrollWidth") <= 320
    scan(p, up + scheme)
    p.emulate_media(forced_colors="active")
    assert p.evaluate("getComputedStyle(document.querySelector('.seek [aria-selected=true]')).outlineStyle") == "solid"


def test_search_reports_a_failed_load(tab, base):
    """搜尋的檔案載入失敗時按鈕會說，再按一次就重試。"""
    p = tab()
    p.allow = "Failed to load|ERR_FAILED|search"
    p.goto(base + "runoff.html")
    until(p, PAGES["runoff.html"])
    p.route("**/search.js*", lambda r: r.abort())
    p.click("[data-find]")
    until(p, "document.querySelector('[data-find] .tx').textContent==='再按一次'")
    p.unroute("**/search.js*")
    p.click("[data-find]")
    until(p, "document.querySelector('.seek[open]')")
    assert p.inner_text("[data-find] .tx") == "搜尋"


def test_third_party(tab, base):
    p = tab()
    p.goto(base + "third-party.html")
    until(p, PAGES["third-party.html"])
    assert "7.2%" in p.inner_text("#ans") and "16.4%" in p.inner_text("#ans")
    assert p.locator("#life svg").count() == 8 and "+0.16" in p.inner_text("#lift") and "台灣團結聯盟 2008→2012" in p.inner_text("#lift")
    p.focus("#t")
    for _ in range(4):
        p.keyboard.press("ArrowLeft")
    until(p, "S.t===3")
    row = p.inner_text("#sim tr:nth-child(4)")   # 2016 年：新黨 4.18%，門檻 3% 的話分得到
    assert "新黨 +" in row and p.evaluate("location.hash") == "#t=3" and "3%" in p.inner_text("#simsay")
    p.select_option("#y", "2020")
    p.select_option("#m", "5")
    assert "台灣基進" in p.inner_text("#here") and "447,286" in p.inner_text("#here")
    p.select_option("#y", "2012")   # 那一屆沒有台灣基進，退回沒過門檻的票
    assert p.input_value("#m") == "w" and "841,483" in p.inner_text("#here")
    p.goto(base + "third-party.html#y=1999&m=9&t=77&at=__proto__")
    p.reload()
    until(p, PAGES["third-party.html"])
    assert p.evaluate("[S.y,S.m,S.t,S.me]") == ["2024", "w", 5, None]


def test_sntv_game(tab, base):
    p = tab()
    p.goto(base + "sntv-game.html")
    until(p, PAGES["sntv-game.html"])
    assert "11.3%" in p.inner_text("#ans") and "1,088" in p.inner_text("#sum") and "852" in p.inner_text("#flowsay")
    n = p.evaluate("S.g.n+1")
    assert p.locator("#grid g[data-c]").count() == n * n and p.locator("#grid g[tabindex='0']").count() == 1
    p.focus("#grid g[tabindex='0']")
    p.keyboard.press("ArrowDown")
    p.keyboard.press("Enter")
    assert p.evaluate("document.activeElement.dataset.c===String(S.pick)") and p.locator("#grid g[aria-pressed='true']").count() == 1
    p.locator("#grid g[data-c='1,1']").click()
    assert "國民黨派 1 人、民進黨派 1 人" in p.inner_text("#cell")
    p.click("#mode [data-m='e']")
    assert "m=e" in p.evaluate("location.hash") and p.get_attribute("#mode [data-m='e']", "aria-pressed") == "true"
    p.select_option("#y", "2001/02")
    p.select_option("#c", "台中市")   # 合併前的台中縣也在裡面，要寫清楚
    assert "台中縣" in p.inner_text("#d") and p.locator("#w").is_hidden()
    h = p.evaluate("location.href")
    s = p.inner_text("#say")
    p.goto(base + "index.html")
    p.goto(h)
    until(p, PAGES["sntv-game.html"])
    assert p.inner_text("#say") == s
    p.goto(base + "sntv-game.html#y=1&c=__proto__&d=x&m=q&w=99&at=高雄市/沒有")
    p.reload()
    until(p, PAGES["sntv-game.html"])
    assert p.evaluate("[S.m,S.w,S.at]") == ["h", 0, None] and p.evaluate("!!S.g")
