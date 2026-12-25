"""席次模擬：網頁裡的換算（site/seats.html）要跟中選會公布的席次逐黨相同。"""
import json
import re
import shutil
import subprocess

import pytest

from paths import ROOT

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")


def run(expr: str):
    html = (ROOT / "site" / "seats.html").read_text(encoding="utf-8")
    core = re.search(r"<script>\n(// 制度換算.*?)</script>", html, re.S)[1]
    data = (ROOT / "site" / "seats-data.js").read_text(encoding="utf-8")
    js = f"const window={{}};{data}\n{core}\nconst D=window.SEATS,by=o=>Object.fromEntries(Object.entries(o).filter(x=>x[1]).map(([p,n])=>[D.party[p][1],n]));console.log(JSON.stringify({expr}))"
    return json.loads(subprocess.run(["node", "-"], input=js.encode(), capture_output=True, check=True).stdout)


# 中選會公布的總席次（區域＋不分區＋原住民）
OFFICIAL = {
    "2008": {"國民黨": 81, "民進黨": 27, "無黨團結聯盟": 3, "親民黨": 1, "無黨籍": 1},
    "2012": {"國民黨": 64, "民進黨": 40, "親民黨": 3, "台灣團結聯盟": 3, "無黨團結聯盟": 2, "無黨籍": 1},
    "2016": {"民進黨": 68, "國民黨": 35, "時代力量": 5, "親民黨": 3, "無黨團結聯盟": 1, "無黨籍": 1},
    "2020": {"民進黨": 61, "國民黨": 38, "民眾黨": 5, "時代力量": 3, "台灣基進": 1, "無黨籍": 5},
    "2024": {"國民黨": 52, "民進黨": 51, "民眾黨": 8, "無黨籍": 2},
}


def test_current_system_gives_the_official_seats():
    got = run("Object.entries(D.years).map(([y,Y])=>{const r=simulate(Y);return[y,by(r.total),by(r.list),by(Object.fromEntries(Y.list)),by(actual(Y)),r.house]})")
    assert {y: t for y, t, *_ in got} == OFFICIAL
    for y, total, party_list, official_list, real, house in got:
        assert party_list == official_list and total == real and house == 113, y


def test_known_example_of_each_method():
    """手算過的小例子；最大餘數法用餘數會改變結果的一組。"""
    v = "{a:100000,b:80000,c:30000,d:20000}"
    assert run(f"share({v},8,'dhondt')") == {"a": 4, "b": 3, "c": 1, "d": 0}
    assert run(f"share({v},8,'sainte')") == {"a": 3, "b": 3, "c": 1, "d": 1}
    assert run("share({a:47000,b:16000,c:15900,d:12000,e:6000,f:3100},10,'hare')") == {"a": 5, "b": 2, "c": 1, "d": 1, "e": 1, "f": 0}


def test_every_setting_adds_up():
    """每一屆 × 制度 × 門檻 × 換邊：席次是整數、合計正確；聯立制不會少給、加平衡席次後各黨跟政黨票的差距在一席內。"""
    bad = run("""(()=>{const bad=[];let n=0;for(const [y,Y] of Object.entries(D.years))for(const sys of ["now","mmp","pr"])for(const method of ["hare","dhondt","sainte"])for(const level of [false,true])for(let pct=0;pct<=10;pct++)for(let swing=-10;swing<=10;swing+=2.5){
      const r=simulate(Y,{sys,pct,method,swing,level}),at=[y,sys,method,level,pct,swing].join();n++;
      if(Object.values(r.total).some(x=>!Number.isInteger(x)||x<0))bad.push(at+" 不是整數");
      if(sys==="mmp"?r.house<113:r.house!==113)bad.push(at+" 合計 "+r.house);
      if(sys==="mmp")for(const p in r.direct)if(r.total[p]<r.direct[p])bad.push(at+" 少給");
      if(sys==="mmp"&&level&&method==="hare"){const ok=Object.entries(r.votes).filter(x=>x[1]/sum(r.votes)*100>=pct&&x[1]>0),all=ok.reduce((a,x)=>a+x[1],0),seats=ok.reduce((a,x)=>a+(r.total[x[0]]||0),0);if(ok.some(([p,v])=>Math.abs((r.total[p]||0)-v/all*seats)>=1))bad.push(at+" 不成比例")}}
      return[n,bad.slice(0,5)]})()""")
    assert bad == [5 * 3 * 3 * 2 * 11 * 9, []]


def test_levelling_matches_adding_one_seat_at_a_time():
    """平衡席次的快速算法，要跟「每加一席就整個重算」逐黨相同。"""
    bad = run("""(()=>{const bad=[];let n=0;for(const [y,Y] of Object.entries(D.years))for(const method of ["hare","dhondt","sainte"])for(const pct of [0,1,3,5])for(let swing=-10;swing<=10;swing+=5){
      const r=simulate(Y,{sys:"mmp",pct,method,swing,level:true}),d=r.direct,ok=Object.fromEntries(Object.entries(r.votes).filter(x=>x[1]/sum(r.votes)*100>=pct&&x[1]>0));
      let k=113-Object.keys(d).filter(p=>!(p in ok)).reduce((a,p)=>a+d[p],0),want=share(ok,k,method);while(Object.keys(ok).some(p=>want[p]<(d[p]||0))&&k<900)want=share(ok,++k,method);
      n++;for(const p in ok)if((r.total[p]||0)!==Math.max(want[p],d[p]||0))bad.push([y,method,pct,swing,p].join())}
      return[n,bad.slice(0,5)]})()""")
    assert bad == [5 * 3 * 4 * 5, []]


def test_distortion_index():
    assert run("gallagher({a:50,b:50},{a:50,b:50})") == 0
    assert run("gallagher({a:60,b:40},{a:100})") == pytest.approx(40)
    assert run("parties({a:1,b:1,c:1})") == pytest.approx(3)
    old = run("Object.entries(D.old).map(([y,x])=>[y,sum(Object.fromEntries(x.s))])")
    assert dict(old) == {"1995": 122, "1998": 168, "2001": 168, "2004": 168}
