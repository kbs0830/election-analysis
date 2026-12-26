"""車站座標（中文維基百科與 Wikidata 的座標）→ config/rail_stations.json。只在要改車站清單時才需要重跑。

events：要分析的通車事件，stations 只列「那一次才第一次有軌道車站的地方」，原本就有台鐵、高鐵或捷運站的轉乘站不算。
other：同一段時間（2012–2024）其他新通車的車站，只用來把附近的村里排除在對照組之外。
每個座標都用村里界核對縣市，對不上或查不到就停，不猜。
"""
import json
from urllib.parse import urlencode

import http_client
from build_cliffs import shapes
from paths import ROOT

OUT = ROOT / "config" / "rail_stations.json"
EVENTS = [
    ("airport", "桃園機場捷運", "2017-03-02", ("新北市", "桃園市"), "新北產業園區 新莊副都心 泰山 泰山貴和 體育大學 長庚醫院 林口 山鼻 坑口 機場第一航廈 機場第二航廈 機場旅館 大園 橫山 領航 桃園體育園區 興南 環北"),
    ("khh", "高雄鐵路地下化", "2018-10-14", ("高雄市",), "內惟 美術館 鼓山 三塊厝 民族 科工館 正義"),
    ("circular", "台北捷運環狀線", "2020-01-31", ("新北市",), "十四張 秀朗橋 景平 中和 橋和 中原 板新 幸福"),
    ("green", "台中捷運綠線", "2021-04-25", ("台中市",), "北屯總站 舊社 四維國小 文心崇德 文心中清 文華高中 文心櫻花 市政府 水安宮 文心森林公園 南屯 豐樂公園 九張犁 九德"),
    ("lrt", "高雄輕軌成圓", "2024-01-01", ("高雄市",), "新上國小 大順民族 灣仔內 高雄高工 樹德家商 聖功醫院"),
]
OTHER = [
    ("台北捷運信義線、松山線", "2013–2014", ("台北市",), "大安森林公園 信義安和 台北101/世貿 象山 北門 松江南京 台北小巨蛋 南京三民 松山"),
    ("頂埔、淡海輕軌、安坑輕軌", "2015–2023", ("新北市",), "頂埔 竿蓁林 淡金鄧公 淡江大學 淡金北新 新市一路 淡水行政中心 濱海義山 濱海沙崙 淡海新市鎮 崁頂 淡水漁人碼頭 沙崙 台北海洋大學 雙城 玫瑰中國城 台北小城 耕莘安康院區 景文科大 安康 陽光運動公園 新和國小"),
    ("高雄輕軌其他路段、岡山高醫", "2012–2022", ("高雄市",), "籬仔內 凱旋瑞田 前鎮之星 凱旋中華 夢時代 經貿園區 軟體園區 高雄展覽館 旅運中心 光榮碼頭 駁二大義 駁二蓬萊 哈瑪星 壽山公園 文武聖殿 鼓山區公所 馬卡道 內惟藝術中心 美術館東 聯合醫院 龍華國小 愛河之心 凱旋公園 衛生局 五權國小 凱旋武昌 凱旋二聖"),
    ("台中鐵路高架新站", "2018", ("台中市",), "栗林 頭家厝 松竹 精武 五權"),
    ("機場捷運老街溪、高鐵苗栗、彰化、雲林", "2015–2023", ("桃園市", "苗栗縣", "彰化縣", "雲林縣"), "老街溪 高鐵苗栗 高鐵彰化 高鐵雲林"),
]
FIX = {"興南": (121.21644, 24.98003), "內惟": (120.28698, 22.66588), "秀朗橋": (121.52490, 24.99033), "景平": (121.51617, 24.99215), "頭家厝": (120.70394, 24.19526), "大順民族": (120.31542, 22.65548)}
# 其他站跟 OpenStreetMap 都差不到 250 公尺；這幾站條目的座標差 0.6 公里以上（或指到別站），改用 OpenStreetMap（© OpenStreetMap contributors，ODbL）
FORMS = "{0}站 (桃園捷運)|{0}站 (台灣)|{0}站 (臺灣)|{0}車站 (台灣)|{0}車站 (臺灣)|{0}站 (高雄市)|{0}站 (高雄捷運)|{0}站 (新北市)|{0}站 (臺中市)|{0}站 (台中捷運)|{0}站 (臺中捷運)|{0}站|{0}車站|{0}|{0}站 (臺北市)|{0}站 (台北捷運)|{0}站 (臺北捷運)|{0}站 (桃園市)|{0}站 (高雄輕軌)|{0}車站 (高雄市)"


def api(host: str, **q) -> dict:
    return http_client.get(f"https://{host}/w/api.php?" + urlencode({**q, "format": "json", "formatversion": 2})).json()


def coordinates(titles: list[str]) -> dict[str, tuple[float, float]]:
    """→ {問的名字: (經度, 緯度)}；先看條目座標，沒有再看 Wikidata 的 P625。"""
    out, item = {}, {}
    for i in range(0, len(titles), 45):
        q = api("zh.wikipedia.org", action="query", prop="pageprops|coordinates", ppprop="wikibase_item", colimit="max", titles="|".join(titles[i:i + 45]), redirects=1, converttitles=1)["query"]
        to = {x["from"]: x["to"] for k in ("converted", "normalized", "redirects") for x in q.get(k, [])}
        page = {p["title"]: p for p in q["pages"]}
        for t in titles[i:i + 45]:
            end = t
            for _ in range(4):
                end = to.get(end, end)
            p = page.get(end, {})
            if p.get("coordinates"):
                out[t] = (p["coordinates"][0]["lon"], p["coordinates"][0]["lat"])
            elif w := p.get("pageprops", {}).get("wikibase_item"):
                item[t] = w
    ids = sorted(set(item.values()))
    at = {}
    for i in range(0, len(ids), 45):
        for k, e in api("www.wikidata.org", action="wbgetentities", ids="|".join(ids[i:i + 45]), props="claims")["entities"].items():
            if c := e.get("claims", {}).get("P625"):
                v = c[0]["mainsnak"].get("datavalue", {}).get("value")
                if v:
                    at[k] = (v["longitude"], v["latitude"])
    return out | {t: at[w] for t, w in item.items() if w in at}


def inside(x: float, y: float, rings) -> bool:
    odd = False
    for r in rings:
        a, b = r[:-1], r[1:]
        hit = (a[:, 1] > y) != (b[:, 1] > y)
        a, b = a[hit], b[hit]
        odd ^= bool(((b[:, 0] - a[:, 0]) * (y - a[:, 1]) / (b[:, 1] - a[:, 1]) + a[:, 0] > x).sum() % 2)
    return odd


def main() -> None:
    area = shapes()
    names = {n for g in EVENTS for n in g[4].split()} | {n for g in OTHER for n in g[3].split()}
    found = coordinates(sorted({f.format(n) for n in names for f in FORMS.split("|")}))

    def county(p):
        return next((k[0] for k, rings in area.items() if inside(*p, rings)), "")
    where = {p: county(p) for p in set(found.values())}

    def pick(name: str, counties: tuple) -> list:
        if name in FIX and county(FIX[name]) in counties:
            return [name, *FIX[name]]
        hits = [found[t] for f in FORMS.split("|") if (t := f.format(name)) in found and where[found[t]] in counties]
        if not hits:
            missing.append((name, counties))
            return [name, None, None]
        return [name, round(hits[0][0], 5), round(hits[0][1], 5)]
    missing: list = []
    data = {"source": "中文維基百科與 Wikidata 條目座標，跟 OpenStreetMap 核對，差太多的改用 OpenStreetMap（© OpenStreetMap contributors）；用內政部村里界核對縣市",
            "events": [{"id": i, "name": n, "open": d, "counties": list(c), "stations": [pick(s, c) for s in ss.split()]} for i, n, d, c, ss in EVENTS],
            "other": [{"name": n, "open": d, "stations": [pick(s, c) for s in ss.split()]} for n, d, c, ss in OTHER]}
    if missing:
        raise SystemExit(f"查不到座標：{missing}")
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(OUT.name, {e["name"]: len(e["stations"]) for e in data["events"]}, "其他", sum(len(o["stations"]) for o in data["other"]))


if __name__ == "__main__":
    main()
