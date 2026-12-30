"""全站搜尋：資料是最新的、每一頁都有關鍵詞；直接執行 search.js 的比對，中英文與拼音都找得到。"""
import json
import re
import shutil
import subprocess

import pytest

import build_search as m
import make_public as mp
from paths import ROOT


def test_data_is_current():
    """search-data.js 跟名稱表、鄉鎮清單一致；新增頁面要補關鍵詞。檔案不能太大。"""
    text = m.OUT.read_text(encoding="utf-8")
    assert json.loads(re.sub(r"^window\.FIND=|;\s*$", "", text)) == m.data()
    assert set(m.WORDS) == {f.removesuffix(".html") for f in mp.PAGES} | {"theme", "cvd", "lang"}
    assert m.OUT.stat().st_size + (ROOT / "site" / "search.js").stat().st_size < 30_000


def find(*queries):
    """用假的導覽列執行 search.js，回傳每個查詢的結果 [名稱, 說明, 去處]。"""
    nav = re.search(r'<nav class="nav".*?</nav>', (ROOT / "site" / "index.html").read_text(encoding="utf-8"), re.S)[0]
    pages = re.findall(r'<a href="([^"]+)"[^>]*>([^<]+)<small>([^<]*)</small>', nav)
    assert len(pages) == len(mp.PAGES)
    js = f"""const el=()=>new Proxy(function(){{}},{{get:(t,k)=>k==='children'?[]:k===Symbol.toPrimitive?()=>'':el(),set:()=>true,apply:()=>el()}});
const P={json.dumps(pages)};globalThis.window=globalThis;window.PREF={{link:(f,a)=>f+'#'+a}};
globalThis.document={{querySelectorAll:q=>q.startsWith('#nav')?P.map(([h,n,s])=>({{getAttribute:()=>h,firstChild:{{textContent:n}},querySelector:()=>({{textContent:s}})}})):[],createElement:el,body:el()}};
{m.OUT.read_text(encoding="utf-8")}
{(ROOT / "site" / "search.js").read_text(encoding="utf-8")}
console.log(JSON.stringify({json.dumps(queries)}.map(q=>FINDER.find(q).map(x=>[x.name,x.sub,x.tail??'']))))"""
    return json.loads(subprocess.run(["node", "-"], input=js, capture_output=True, text=True, encoding="utf-8", check=True).stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")
def test_find():
    q = {"棄保": "選民流動", "公投": "公投", "redistricting": "重劃", "輕軌": "軌道通車", "婦女保障": "地方政治", "席次重分配": "人口與立委席次", "開票重播": "開票之夜", "CSV": "資料", "gerrymander": "重劃", "同婚": "公投"}
    got = dict(zip(q, find(*q), strict=True))
    print({k: v[:2] for k, v in got.items()})
    nav = {f.removesuffix(".html"): n for f, n in re.findall(r'<a href="([^"]+)"[^>]*>([^<]+)<small>', re.search(r'<nav class="nav".*?</nav>', (ROOT / "site" / "index.html").read_text(encoding="utf-8"), re.S)[0])}
    page = {"棄保": "flow", "公投": "referendum", "redistricting": "redraw", "輕軌": "causal", "婦女保障": "local-power", "席次重分配": "drift", "開票重播": "needle", "CSV": "catalog", "gerrymander": "redraw", "同婚": "referendum"}
    for k, f in page.items():
        assert nav[f] in [x[0] for x in got[k][:3]], (k, got[k])


@pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")
def test_find_places():
    """中文、拼音、簡稱、臺台、縣市加鄉鎮；最符合的地方有三個去處；沒有的字回空。"""
    zuo, pin, feng, tai, two, none, empty, dong = find("左營", "zuoying", "鳳山", "臺東市", "台中 大安", "qqqq", "", "東引")
    assert zuo == pin and [x[2] for x in zuo] == ["鄉鎮檔案", "歷年走勢", "村里地圖"] and zuo[0][:2] == ["左營區", "高雄市"]
    assert feng[0][:2] == ["鳳山區", "高雄市"] and tai[0][:2] == ["台東市", "台東縣"] and two[0][:2] == ["大安區", "台中市"] and dong[0][:2] == ["東引鄉", "連江縣"]
    assert none == [] and len(empty) == len(mp.PAGES)
