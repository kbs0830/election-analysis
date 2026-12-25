"""深淺色與色盲友善（site/theme.js、theme.css）：對比夠不夠、色盲模擬下分不分得開。"""
import itertools
import json
import re
import shutil
import subprocess

import pytest

from datasets import FALLBACK_COLOR, PARTY_COLOR
from paths import ROOT

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")
MODES = [(d, c) for d in (False, True) for c in (False, True)]
KMT, DPP, TPP, NONE = "中國國民黨", "民主進步黨", "台灣民眾黨", "無黨籍及未經政黨推薦"

# Machado 等人 2009 的完全色盲模擬（線性 RGB）
CVD = {"紅色盲": [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
       "綠色盲": [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]],
       "藍色盲": [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.303900]]}


SAME = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]


def linear(h):
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))]


def contrast(a, b):
    x, y = (sum(w * c for w, c in zip((0.2126, 0.7152, 0.0722), linear(h))) for h in (a, b))
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def seen(h, m):
    """色盲眼中的顏色（OKLab）。"""
    r, g, b = (max(0, min(1, sum(k * c for k, c in zip(row, linear(h))))) for row in m)
    p, q, s = (v ** (1 / 3) for v in (.4122214708 * r + .5363325363 * g + .0514459929 * b, .2119034982 * r + .6806995451 * g + .1073969566 * b, .0883024619 * r + .2817188376 * g + .6299787005 * b))
    return .2104542553 * p + .793617785 * q - .0040720468 * s, 1.9779984951 * p - 2.428592205 * q + .4505937099 * s, .0259040371 * p + .7827717662 * q - .808675766 * s


def apart(a, b):
    return min(100 * sum((x - y) ** 2 for x, y in zip(seen(a, m), seen(b, m))) ** 0.5 for m in CVD.values())


@pytest.fixture(scope="module")
def js():
    """在 node 裡跑 theme.js，取出四種模式的所有顏色。"""
    parties = {**PARTY_COLOR, "其他黨": FALLBACK_COLOR}
    code = """const out=[];for(const [dark,cvd] of %s){const root={dataset:{},style:{setProperty(){}}};globalThis.window={};
      globalThis.document={documentElement:root,addEventListener(){},querySelectorAll:()=>[]};globalThis.matchMedia=()=>({matches:dark,addEventListener(){}});globalThis.addEventListener=()=>{};globalThis.localStorage={getItem:k=>k==="cvd"&&cvd?"1":null};
      eval(%s);const P=window.PREF,o={theme:root.dataset.theme,yes:P.yes,no:P.no,seq:P.seq,div:P.div,tie:P.tie,none:P.none,nocmp:P.nocmp,party:{},kind:{},tint:{},trio:P.trio,mixed:[[1,0,0],[0,1,0],[0,0,1],[1/3,1/3,1/3],[.5,.5,0],[.5,0,.5],[0,.5,.5]].map(P.blend)};
      for(const [n,c] of Object.entries(%s)){const h=P.party(n,c);o.party[n]=h;o.kind[n]=P.kind(n);o.tint[n]=[.45,.6,.8,1].map(s=>P.tint(h,s))}out.push(o)}console.log(JSON.stringify(out))""" % (
        json.dumps(MODES), json.dumps((ROOT / "site" / "theme.js").read_text(encoding="utf-8")), json.dumps(parties))
    got = json.loads(subprocess.run(["node", "-"], input=code.encode(), capture_output=True, check=True).stdout)
    return dict(zip(MODES, got))


@pytest.fixture(scope="module")
def css():
    """{深色嗎: {變數: 顏色}}"""
    def tokens(t):
        return dict(re.findall(r"--([\w-]+):(#[0-9a-f]{3,6})\b", t))

    def full(h):
        return h if len(h) == 7 else "#" + "".join(c * 2 for c in h[1:])
    theme = (ROOT / "site" / "theme.css").read_text(encoding="utf-8")
    light, dark = (re.search(p, theme)[1] for p in (r":root\{(.*?)\}", r":root\[data-theme=dark\]\{(.*?)\}"))
    page = tokens(re.search(r":root\{(.*?)\}", (ROOT / "site" / "template.html").read_text(encoding="utf-8"))[1])
    base = {k: full(v) for k, v in {**page, **tokens(light)}.items()}
    return {False: base, True: {**base, **{k: full(v) for k, v in tokens(dark).items()}}}


@pytest.mark.parametrize("dark", [False, True])
def test_text_and_borders(css, dark):
    c = css[dark]
    for ground in ("bg", "surface", "card"):
        for ink in ("text", "muted", "accent", "gold-text"):
            assert contrast(c[ink], c[ground]) >= 4.5, (ink, ground)
        assert contrast(c["edge"], c[ground]) >= 3, ground
    assert contrast(c["on"], c["accent"]) >= 4.5 and contrast(c["bg"], c["text"]) >= 4.5


@pytest.mark.parametrize("mode", MODES)
def test_labels_and_marks(js, css, mode):
    """地圖上的字（黑或白，取對比高的）、公投的綠橘字、色塊跟底色。"""
    x, c = js[mode], css[mode[0]]
    assert x["theme"] == ("dark" if mode[0] else "light")
    for name, tints in x["tint"].items():
        for t in [x["party"][name], *tints]:
            assert max(contrast(t, "#000000"), contrast(t, "#ffffff")) >= 4.5, (name, t)
    for k in ("yes", "no"):
        assert contrast(x[k], c["card"]) >= 4.5 and contrast(x[k], c["on"]) >= 4.5, k
    for name in (KMT, DPP, TPP, NONE) if not mode[0] else x["party"]:
        # 淺色底的民眾黨青、色盲模式的橘黃本來就淡，旁邊一定有文字；底線 2
        assert contrast(x["party"][name], c["surface"]) >= (3 if mode[0] else 2), name


@pytest.mark.parametrize("dark", [False, True])
def test_two_big_parties_stay_apart(js, dark):
    """國民黨、民進黨不管各自多濃多淡，三種色盲都分得開；原本的配色做不到。"""
    def worst(x):
        return min(apart(a, b) for a, b in itertools.product(x["tint"][KMT], x["tint"][DPP]))
    assert worst(js[dark, True]) >= 10 > worst(js[dark, False])


@pytest.mark.parametrize("dark", [False, True])
def test_every_party_differs_without_color(js, dark):
    """有自己網紋的黨，網紋兩兩不同；一般模式沒有網紋。共用格紋的小黨看圖例與名稱。"""
    kinds = js[dark, True]["kind"]
    own = [k for k in kinds.values() if k and k != "grid"]
    assert len(own) == len(set(own)) == 4 and kinds[KMT] == kinds[DPP] == "" and kinds["其他黨"] == "grid"
    assert not any(js[dark, False]["kind"].values())
    assert apart(js[dark, True]["party"][TPP], js[dark, True]["party"][NONE]) >= 8 or kinds[TPP] != kinds[NONE]


@pytest.mark.parametrize("mode", MODES)
def test_steps(js, mode):
    """消長與深淺色階：三種色盲都看得出增減，深淺順序不會亂。"""
    x = js[mode]
    for a, b in itertools.product(x["div"][:3], x["div"][4:]):
        assert apart(a, b) >= 6, (a, b)
    light = [sum(w * c for w, c in zip((0.2126, 0.7152, 0.0722), linear(h))) for h in x["seq"]]
    assert light == sorted(light, reverse=not mode[0])


@pytest.mark.parametrize("mode", MODES)
def test_three_party_blend(js, mode):
    """三元色圖：純一黨＝那個角的顏色，三黨一樣多＝灰；三個角跟灰、兩兩之間都分得開（色盲模式用色盲眼睛看）。"""
    x = js[mode]
    assert all(abs(int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) <= 1 for a, b in zip([*x["trio"], x["div"][3]], x["mixed"]) for i in (1, 3, 5))
    for a, b in itertools.combinations(x["mixed"][:4], 2):
        assert (apart(a, b) if mode[1] else min(100 * sum((p - q) ** 2 for p, q in zip(seen(a, SAME), seen(b, SAME))) ** 0.5, 99)) >= 10, (a, b)
    for h in x["mixed"]:
        assert max(contrast(h, "#000000"), contrast(h, "#ffffff")) >= 4.5
