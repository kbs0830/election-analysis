"""368 個鄉鎮市區的檔案（把各頁已經算好的結果整理成一鄉鎮一份）→ site/profile-data.js；可下載的 CSV 與目錄 → site/download/、site/catalog-data.js

這裡不另外做研究，只有百分位、排名與雙胞胎的名單是在這裡算的（算法跟原本那一頁相同）：
  百分位  其他 367 個鄉鎮市區裡，有幾 % 比這裡低
  雙胞胎  跟投票雙胞胎頁的預設相同（總統、政黨票、公投三類平均），只找外縣市
  村里    2024 總統，直接用中選會的村里開票；合併開票的幾個里算一個，有效票不到 100 張的不列入最高的三個里

PROFILE = {vars, unit, nat:[[日期, 民進黨, 國民黨, 投票率]], cases:[[id, 名稱, 全國同意率]], towns:[{k, n, pop, x, xp, P, M, L, C, turn, model, like, far, bell, flow, split, ref, v}]}
  P=[[民進黨, 國民黨, 投票率]×8]；M／L／C=[[日期, 民進黨, 國民黨]]（縣市長、區域立委、議員）；model=三黨各 [實際, 照人口條件估計, 鄰近效應, 自己的差異]
  bell=[平均誤差, 名次, 同步, 名次, 第一名相同幾次]；flow=兩黨各 [票數變化, 選舉人數, 投票率, 得票率]；split=三黨的總統減政黨票（百分點）
  ref={s:[兩軸百分位], top:[[第幾案, 同意率, 比預期多幾點]]}；v={n, few, q:三黨各 [最低, 1/4, 中位, 3/4, 最高], top:三黨各 [[村里, 得票率, 得票, 村里地圖上有沒有]]}
用法：python src/build_profile.py（最後跑，要先有 bym2、trajectory、build_twins、build_bellwether、build_flow、build_referendum、build_village_site 的輸出；約 5 秒）
"""
import hashlib
import json

import numpy as np
import pandas as pd

import slices
from build_flow import split
from build_twins import distances
from build_village_site import JOIN, president
from paths import PROCESSED, ROOT

SITE = ROOT / "site"
OUT, CATALOG, DOWNLOAD = SITE / "profile-data.js", SITE / "catalog-data.js", SITE / "download"
TRIO = ["民主進步黨", "中國國民黨", "台灣民眾黨"]
CANDS = ["賴清德", "侯友宜", "柯文哲"]  # 2024 總統，順序同 TRIO
UNIT = ["歲", "%", "千元", "%", "%", "‰"]
FEW = 100  # 有效票不到這麼多的里，得票率跳動太大
CEC, MOI, MOF = "中央選舉委員會選舉資料庫", "內政部戶政司", "財政部財政資訊中心"
PLACE = [("縣市", "現在的縣市名稱；升格、合併前的已換成現在的"), ("鄉鎮市區", "現在的名稱")]


def read(name: str) -> dict:
    t = (SITE / name).read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


def percentile(v: np.ndarray) -> list[int]:
    """其他地方裡有幾 % 比這裡低。"""
    return [round(float((v < x).sum() / (len(v) - 1) * 100)) for x in v]


def ranks(v: list[float]) -> list[int]:
    return [1 + sum(y < x for y in v) for x in v]


def lines(t: pd.DataFrame) -> dict[str, list]:
    """每次選舉兩黨得票率：{鄉鎮: [[日期, 民進黨, 國民黨]]}。那個黨在當地沒有候選人就是 None，不是 0%。"""
    n = t.groupby(["county", "tkey", "date"]).votes.sum()
    g = pd.DataFrame({p: t[t.party == p].groupby(["county", "tkey", "date"]).votes.sum().reindex(n.index) / n * 100 for p in TRIO[:2]})
    out: dict[str, list] = {}
    for (c, k, d), a, b in zip(g.index, g[TRIO[0]], g[TRIO[1]]):
        out.setdefault(f"{c}/{k}", []).append([d, *(None if np.isnan(v) else round(v, 1) for v in (a, b))])
    return out


def bellwether(b: dict) -> list[list]:
    races = [r for r in b["races"] if r["k"] == "P"]
    e, m = np.array([r["e"] for r in races]) / 100, np.array([r["m"] for r in races]) / 100
    hit = np.array([[int(h) for h in r["h"]] for r in races]).sum(0)
    err, sync = e.mean(0).round(6).tolist(), m.std(0).round(6).tolist()
    return [[round(a, 2), ra, round(s, 1), rs, int(h)] for a, ra, s, rs, h in zip(err, ranks(err), sync, ranks(sync), hit)]


def villages(names: dict[str, str]) -> tuple[dict[str, dict], pd.DataFrame]:
    """直接用中選會的村里開票，不用村里地圖那份：有些里對不到現在的村里界，地圖上沒有。names＝{鄉鎮: 名稱}。"""
    cands, votes = president()
    at = [[p for _, p in cands].index(p) for p in TRIO]
    drawn = {(c, tk): set(t["v"]) for c, code in slices.COUNTY_CODE.items() for tk, t in read(f"village/{code}.js")["towns"].items()}
    out, rows = {}, []
    for (county, tk), all_ in votes.items():
        mine = [(name, [r[i] for i in at], r[-3]) for name, r in all_.items()]
        rows += [[county, names[f"{county}/{tk}"], name, *v, *all_[name][-3:]] for name, v, _ in mine]
        share = np.array([[x / n * 100 for x in v] for _, v, n in mine if n])
        big = [x for x in mine if x[2] >= FEW]
        out[f"{county}/{tk}"] = {"n": sum(len(name.split(JOIN)) for name in all_), "few": len(mine) - len(big), "q": [np.quantile(share[:, i], [0, .25, .5, .75, 1]).round(1).tolist() for i in range(3)],
                                 "top": [[[name, round(v[i] / n * 100, 1), v[i], int(name in drawn[county, tk])] for name, v, n in sorted(big, key=lambda x: -x[1][i] / x[2])[:3]] for i in range(3)]}
    return out, pd.DataFrame(rows, columns=["縣市", "鄉鎮市區", "村里", *CANDS, "有效票", "投票數", "選舉人數"])


def build() -> tuple[dict, pd.DataFrame]:
    model, hist, twins, flow, ref = (read(f"{n}-data.js") for n in ("model", "history", "twins", "flow", "referendum"))
    bell, (vil, vtable) = read("bellwether-data.js"), villages(dict(model["towns"]))
    keys = [t[0] for t in model["towns"]]
    for n, x in (("history", hist), ("twins", twins), ("flow", flow), ("referendum", ref), ("bellwether", bell)):
        if [t[0] for t in x["towns"]] != keys:
            raise SystemExit(f"{n}-data.js 的鄉鎮順序不同")
    votes = pd.read_csv(PROCESSED / "town_votes.csv")
    line = {"M": lines(votes[votes.dataset == "M"]), "L": lines(pd.read_csv(PROCESSED / "leg_town.csv")), "C": lines(pd.read_csv(PROCESSED / "council_town.csv"))}
    pres = lines(votes[votes.dataset == "P"])
    turn = pd.read_csv(PROCESSED / "town_turnout.csv")
    turn = turn[turn.dataset == "P"]
    rate = {(f"{r.county}/{r.tkey}", r.date): round(r.ballots / r.electors * 100, 1) for r in turn.itertuples()}
    pop = pd.read_csv(PROCESSED / "demographics.csv").assign(k=lambda d: d.county + "/" + d.tkey).set_index("k")["pop"]
    pv = pd.read_csv(PROCESSED / "leg_pv.csv")
    pv = pv[pv.date == "2024-01-13"].assign(k=lambda d: d.county + "/" + d.tkey)
    pv = pd.DataFrame({p: pv[pv.party == p].groupby("k").votes.sum() / pv.groupby("k").votes.sum() * 100 for p in TRIO}).loc[keys].to_numpy()

    dist = distances([(r["k"], np.array(r["v"]).T / 1000) for r in twins["races"]])
    county = np.array([k.split("/")[0] for k in keys])
    x = np.array(model["x"])
    xp = [percentile(x[:, j]) for j in range(x.shape[1])]
    axis = [percentile(np.array(ref["score"])[:, j]) for j in (0, 1)]
    e, y = np.array(ref["e"]) / 10, np.array(ref["y"]) / 10
    bells = bellwether(bell)
    f0, f1 = (np.array(flow["t"][c]) for c in ("2020", "2024"))
    towns = []
    for i, k in enumerate(keys):
        away = [j for j in np.argsort(dist[i], kind="stable").tolist() if county[j] != county[i]]
        parts = [split((f0[0, i], f0[1, i], f0[2 + p, i]), (f1[0, i], f1[1, i], f1[2 + p, i])) for p in (0, 1)]
        towns.append({
            "k": k, "n": model["towns"][i][1], "pop": int(pop[k]), "x": model["x"][i], "xp": [q[i] for q in xp],
            "P": [[a, b, rate[k, d]] for d, a, b in pres[k]], **{n: v.get(k, []) for n, v in line.items()}, "turn": hist["turn"][i],
            "model": [[p["y"][i], round(p["y"][i] - p["u"][i] - p["v"][i], 1), p["u"][i], p["v"][i]] for p in model["party"]],
            "like": [[j, round(float(dist[i, j]), 1)] for j in away[:3]], "far": [[j, round(float(dist[i, j]), 1)] for j in away[:-4:-1]],
            "bell": bells[i], "flow": [[int(f1[2 + p, i] - f0[2 + p, i]), *(round(float(q)) for q in parts[p])] for p in (0, 1)],
            "split": [round(model["party"][p]["y"][i] - float(pv[i, p]), 1) for p in range(3)],
            "ref": {"s": [a[i] for a in axis], "top": [[int(c), round(float(y[c, i]), 1), round(float(e[c, i]), 1)] for c in np.argsort(-np.abs(e[:, i]), kind="stable")[:3]]},
            "v": vil[k]})
    g = votes[votes.dataset == "P"]
    n = g.groupby("date").votes.sum()
    nat = [[d, *(round(float(g[(g.date == d) & (g.party == p)].votes.sum() / n[d] * 100), 1) for p in TRIO[:2]), round(float(turn[turn.date == d].ballots.sum() / turn[turn.date == d].electors.sum() * 100), 1)] for d in n.index]
    return {"vars": ["年齡中位數", "大專以上占比", "所得中位數", "原住民占比", "20–39 歲占比", "淨遷入率"], "unit": UNIT, "nat": nat, "cases": [[c["id"], c["name"], c["agree"]] for c in ref["cases"]], "towns": towns}, vtable


ORGS = ["中央選舉委員會", "內政部", "財政部"]  # 引用時要寫的原始機關，從每一檔的來源挑出來


def downloads(p: dict, vtable: pd.DataFrame) -> list[dict]:
    """乾淨的 CSV（UTF-8 BOM、每列一筆）與欄位說明。"""
    out = []

    def add(name: str, title: str, t: pd.DataFrame, fields: list[tuple[str, str]], source: str, years: str, folder: str = "download") -> None:
        if list(t.columns) != [f[0] for f in fields]:
            raise SystemExit(f"{name} 的欄位跟說明不同：{list(t.columns)}")
        f = SITE / folder / name
        if folder == "download":
            f.write_bytes(t.to_csv(index=False, lineterminator="\n").encode("utf-8-sig"))
        b = f.read_bytes()
        out.append({"file": f"{folder}/{name}", "title": title, "years": years, "rows": len(t), "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest(), "source": source, "orgs": [o for o in ORGS if o in source], "license": "OGDL-Taiwan-1.0", "fields": [{"name": a, "description": d} for a, d in fields]})

    def table(f: str, names: dict[str, str]) -> pd.DataFrame:
        return pd.read_csv(PROCESSED / f).rename(columns=names)

    base = {"date": "投票日", "county": "縣市", "town": "鄉鎮市區", "party": "政黨", "votes": "得票", "cand": "候選人", "electors": "選舉人數", "ballots": "投票數", "valid": "有效票", "invalid": "無效票"}
    day, votes = ("投票日", "西元年-月-日"), ("得票", "張")
    town = table("town_votes.csv", base)
    turn = [("選舉人數", "人"), ("投票數", "張，含無效票"), ("有效票", "張"), ("無效票", "張")]
    order = ["投票日", "縣市", "鄉鎮市區"]
    for ds, name, title, years in (("P", "president", "總統選舉各候選人得票", "1996–2024"), ("M", "mayor", "縣市長選舉各候選人得票", "1994–2026")):
        add(f"{name}_town.csv", f"{title}（鄉鎮市區）", town[town.dataset == ds][[*order, "候選人", "政黨", "得票"]], [day, *PLACE, ("候選人", "總統選舉只列總統候選人"), ("政黨", "推薦政黨；沒有的是無黨籍及未經政黨推薦"), votes], CEC, years)
    add("turnout_town.csv", "總統、縣市長選舉的選舉人數與投票數（鄉鎮市區）", table("town_turnout.csv", base).assign(選舉=lambda d: d.dataset.map({"P": "總統", "M": "縣市長"}))[["選舉", *order, *(a for a, _ in turn)]], [("選舉", "總統或縣市長"), day, *PLACE, *turn], CEC, "1994–2026")
    for f, name, title, years in (("leg_pv.csv", "party_list", "不分區立委政黨票", "2008–2024"), ("leg_town.csv", "legislator", "區域立委各黨得票", "1995–2024"), ("council_town.csv", "council", "縣市議員各黨得票", "1994–2026")):
        add(f"{name}_town.csv", f"{title}（鄉鎮市區）", table(f, base)[[*order, "政黨", "得票"]], [day, *PLACE, ("政黨", "同一黨有好幾位候選人時加在一起"), votes], CEC, years)
    add("legislator_candidates.csv", "區域立委候選人得票與政黨票", pd.read_csv(PROCESSED / "leg_cands.csv", encoding="utf-8-sig"), [day, ("縣市", "選舉當時的名稱"), ("選區", "第幾選區；全縣市一個選區的是 1"), ("候選人", "姓名"), ("政黨", "推薦政黨；沒有的是無黨籍及未經政黨推薦"), votes, ("得票率", "%"), ("政黨票得票率", "%，自己政黨在同一個選區的不分區政黨票；沒有的留空"), ("個人票差", "百分點，得票率減政黨票得票率"), ("當選", "是或否"), ("現任", "投票當時是不是立委"), ("選區類型", "依國民黨、民進黨有沒有提名"), ("政黨票分法", "估計：有鄉鎮市區分在兩個選區，政黨票照區域立委有效票分")], f"{CEC}；本站計算", "2008–2024")
    add("candidate_concentration.csv", "區域議員與區域立委候選人的得票集中度", pd.read_csv(PROCESSED / "turf_cands.csv", encoding="utf-8-sig"), [("年", "西元；2010 包含 2009 年底的縣市議員"), ("選舉", "區域議員或區域立委"), ("縣市", "選舉當時的名稱"), ("選區", "第幾選區；全縣市一個選區的是 1"), ("應選", "席"), ("鄉鎮市區數", "選區裡有幾個，只列 3 個以上的"), ("候選人", "姓名；得票率 3% 以上"), ("政黨", "推薦政黨；沒有的是無黨籍及未經政黨推薦"), votes, ("得票率", "%"), ("集中度", "%，要搬走幾成的票，分布才會跟全部選票一樣"), ("KL 散度", "自然對數，0 是跟全部選票一樣"), ("票最多的鄉鎮市區", "這位候選人得票最多的地方"), ("票最多處占比", "%，占這位候選人得票"), ("當選", "是或否"), ("現任", "投票當時是不是現任")], f"{CEC}；本站計算", "2008–2026")
    add("runoff.csv", "第一名沒過半的選舉與換人門檻", pd.read_csv(PROCESSED / "runoff.csv", encoding="utf-8-sig", keep_default_na=False), [("選舉", "總統、縣市長或區域立委"), ("年", "西元"), ("選區", "當時的名稱"), ("縣市", "現在的名稱；總統是空白"), ("第一名", "姓名"), ("第一名政黨", "推薦政黨"), ("第一名得票", "票"), ("第二名", "姓名"), ("第二名政黨", "推薦政黨"), ("第二名得票", "票"), ("其他人得票", "票"), ("有效票", "票"), ("第二名要拿到幾成", "%；其他人都來投第二輪時，流向第二名的比例要超過這個數")], "中央選舉委員會", "1994–2026")
    add("turnout_effect.csv", "投票率變化與得票率變化的關係", pd.read_csv(PROCESSED / "turnout_effect.csv", encoding="utf-8-sig"), [("範圍", "哪種選舉、用鄉鎮還是村里"), ("前一屆", "西元；「合併」是各屆放在一起"), ("後一屆", "西元；「合併」是各屆放在一起"), ("政黨", "中國國民黨或民主進步黨"), ("地方數", "用了幾個鄉鎮市區或村里"), ("斜率", "投票率多升 1 個百分點的地方，得票率多變幾個百分點；鄉鎮跟同縣市比，村里跟同鄉鎮比"), ("區間下", "95% 區間的下限"), ("區間上", "95% 區間的上限"), ("不分縣市斜率", "直接拿全國的地方比")], "中央選舉委員會", "1996–2026")
    add("gender_level.csv", "各層級男女候選人與當選人", pd.read_csv(PROCESSED / "gender_level.csv", encoding="utf-8-sig"), [("層級", "村里長、縣市議員、區域與原住民立委或縣市長"), ("屆次", "西元；1997/98 等是直轄市與縣市在不同年投票，合成一屆"), ("政黨", "登記參選時的推薦政黨；小黨合成其他政黨"), ("男候選人", "人"), ("女候選人", "人"), ("男當選人", "人"), ("女當選人", "人")], "中央選舉委員會", "1994–2026")
    add("council_turnover.csv", "各縣市議會每屆連任與新人", pd.read_csv(PROCESSED / "council_turnover.csv", encoding="utf-8-sig"), [("縣市", "現在的名稱；縣市合併的，兩個舊議會都算"), ("屆次", "西元；2001/02 等是直轄市與縣市在不同年投票，合成一屆"), ("席次", "席"), ("連任", "席，上屆當選、這屆又當選"), ("回鍋", "席，更早當選過，上屆沒有當選"), ("選過沒上", "席，以前參選過、沒當選過"), ("第一次選", "席，1997/98 年以來第一次選這個議會"), ("上屆當選人", "人"), ("其中再選", "人，上屆當選人裡這屆又參選議員的"), ("連續屆數合計", "屆，從 1997/98 年開始算；除以席次就是平均")], "中央選舉委員會", "1997–2026")
    add("threshold_waste.csv", "各鄉鎮投給沒過 5% 政黨的票", pd.read_csv(PROCESSED / "threshold_waste.csv", encoding="utf-8-sig"), [("年", "立委選舉年"), ("縣市", "現在的名稱"), ("鄉鎮市區", "現在的名稱"), ("政黨票", "票，有效票"), ("投給沒過 5% 政黨的票", "票；全國得票率不到 5% 的政黨加總"), ("占比", "%"), *((f"{p}得票率", "%；空白是沒有登記不分區名單") for p in ["新黨", "台灣團結聯盟", "親民黨", "綠黨", "時代力量", "台灣基進", "台灣民眾黨", "小民參政歐巴桑聯盟"])], "中央選舉委員會", "2008–2024")
    add("council_nomination.csv", "議員選區的提名人數與均衡", pd.read_csv(PROCESSED / "council_nomination.csv", encoding="utf-8-sig", dtype=str, keep_default_na=False), [("投票日", "西元年-月-日"), ("縣市", "現在的名稱"), ("當時縣市", "選舉當時的名稱"), ("選區類型", "區域、平地原住民或山地原住民"), ("選區", "第幾選區"), ("應選", "席"), ("參選人數", "人"), ("有效候選人數", "1 ÷ 得票比例的平方和"), ("國民黨提名", "人"), ("民進黨提名", "人"), ("國民黨均衡最少", "人；兩黨都不想改的人數裡最少的，照過去的分法；空白是沒有算"), ("國民黨均衡最多", "人"), ("民進黨均衡最少", "人"), ("民進黨均衡最多", "人"), ("均衡國民黨席次", "席"), ("均衡民進黨席次", "席"), ("實際國民黨席次", "席，只看得票排名，不算婦女保障名額"), ("實際民進黨席次", "席，只看得票排名，不算婦女保障名額")], "中央選舉委員會", "1998–2026")
    add("seat_apportionment.csv", "區域立委 73 席照每年人口重算", pd.read_csv(PROCESSED / "seat_apportionment.csv", encoding="utf-8-sig").astype({"再多幾人多一席": "Int64", "再少幾人少一席": "Int64"}), [("基準日", "每年 11 月 30 日"), ("縣市", "現在的名稱"), ("非原住民人口", "人"), ("席次", "席，照中選會第 7 屆的算法"), ("現行席次", "席，2020 年起"), ("每席人口", "人"), ("再多幾人多一席", "別的縣市不變；空白是加倍也不會變"), ("再少幾人少一席", "別的縣市不變；空白是不會再少，或減半也不會變")], "中央選舉委員會選舉資料庫；內政部戶政司；本站計算", "2017–2026")
    ref = table("ref_town.csv", {**base, "case": "案號", "agree": "同意票", "disagree": "不同意票"})
    add("referendum_town.csv", "全國性公投（鄉鎮市區）", ref[["投票日", "案號", "縣市", "鄉鎮市區", "同意票", "不同意票", *(a for a, _ in turn)]], [day, ("案號", "2022 年第 1 案是 18 歲公民權修憲複決"), *PLACE, ("同意票", "張"), ("不同意票", "張"), *turn], CEC, "2004–2026")
    cases = table("ref_cases.csv", {"date": "投票日", "case": "案號", "type": "種類", "result": "結果", "topic": "主文"})
    cases = cases.assign(種類=cases.種類.map({"N": "全國性公投", "A": "修憲複決"}), 結果=cases.結果.map({"Y": "通過", "N": "不通過"}), 主文=[" ".join(s.split()) for s in cases.主文])
    add("referendum_cases.csv", "23 案公投的主文與結果", cases[["投票日", "案號", "種類", "結果", "主文"]], [day, ("案號", "同一天內不重複"), ("種類", "全國性公投或修憲複決"), ("結果", "通過或不通過"), ("主文", "換行改成空格")], CEC, "2004–2026")
    add("president_2024_village.csv", "2024 總統選舉（村里）", vtable, [*PLACE, ("村里", "2024 年選舉當時的名稱；用頓號隔開的幾個里是合併開票，票數是合計"), *((n, "張") for n in (*CANDS, "有效票", "投票數")), ("選舉人數", "人")], CEC, "2024")
    demo = pd.read_csv(PROCESSED / "demographics.csv")
    names = {t["k"]: t["n"] for t in p["towns"]}
    demo.insert(1, "鄉鎮市區", (demo.county + "/" + demo.tkey).map(names))
    demo = demo.drop(columns="tkey").rename(columns={"county": "縣市", "pop": "人口", "age_median": "年齡中位數", "age65": "65 歲以上占比", "college": "大專以上占比", "income_median": "所得中位數", "young": "20–39 歲占比", "indigenous": "原住民占比", "move": "淨遷入率"})
    note = {"人口": "人，112 年 12 月", "年齡中位數": "歲", "65 歲以上占比": "%", "大專以上占比": "15 歲以上人口的 %，含肄業與就學中", "所得中位數": "千元，112 年度綜合所得", "20–39 歲占比": "%", "原住民占比": "%", "淨遷入率": "‰，112 年全年"}
    add("demographics_town.csv", "人口與所得（鄉鎮市區）", demo, [*PLACE, *((c, note[c]) for c in demo.columns[2:])], f"{MOI}；{MOF}", "2023")
    rows = [[*t["k"].split("/")[:1], t["n"], *(v for m in t["model"] for v in m[:2]), *t["split"], t["bell"][0], t["bell"][1], *t["ref"]["s"], "；".join(p["towns"][j]["k"].split("/")[0] + p["towns"][j]["n"] for j, _ in t["like"])] for t in p["towns"]]
    f = [*PLACE, *((f"{n}{s}", d) for n in ("民進黨", "國民黨", "民眾黨") for s, d in (("得票率", "%，2024 總統"), ("人口條件估計", "%，社經模型頁照六個條件估計的得票率"))), *((f"{n}總統減政黨票", "百分點，2024 年") for n in ("民進黨", "國民黨", "民眾黨")),
         ("跟全國的平均誤差", "8 次總統，每 100 張票至少要改投幾張才跟全國一樣"), ("誤差名次", "1 是最像全國"), ("公投藍綠軸百分位", "越高越偏民進黨"), ("公投第二軸百分位", "越高越偏支持同性婚姻"), ("最像的外縣市鄉鎮", "前三個")]
    add("profile_town.csv", "368 個鄉鎮市區的分析摘要", pd.DataFrame(rows, columns=[a for a, _ in f]), f, f"{CEC}；{MOI}；{MOF}；本站計算", "1996–2026")
    for name, title, fields in (("towns.csv", "鄉鎮市區改名與升格", None), ("villages.csv", "村里異動推定", None)):
        t = pd.read_csv(SITE / "history" / name, encoding="utf-8-sig")
        about = {"判斷": "標「推定」的是從人數推出來的，不是官方紀錄", "依據": "推定的理由"}
        add(name, title, t, fields or [(c, about.get(c, "見三十年走勢頁的說明")) for c in t.columns], f"{CEC}；本站推定", "1996–2026" if name == "towns.csv" else "2010–2026", "history")
    return out


def main() -> None:
    p, vtable = build()
    OUT.write_text("window.PROFILE=" + json.dumps(p, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8", newline="\n")
    DOWNLOAD.mkdir(exist_ok=True)
    c = {"name": "台灣選舉數據分析", "url": "https://election.kbs0830.com/", "creator": "PINGWEI LI", "encoding": "UTF-8（含 BOM），逗號分隔", "license": {"data": "政府資料開放授權條款第 1 版 https://data.gov.tw/license", "code": "MIT"}, "files": downloads(p, vtable)}
    CATALOG.write_text("window.CATALOG=" + json.dumps(c, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8", newline="\n")
    print(f"{OUT.name}：{OUT.stat().st_size // 1024} KB；下載檔 {len(c['files'])} 個，{sum(f['bytes'] for f in c['files']) // 1024} KB")


if __name__ == "__main__":
    main()
