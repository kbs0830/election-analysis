"""村里歷屆總統（2012、2016、2020）與 2024 不分區政黨票 → site/village/<縣市代碼>-p.js，需要時才載入。build_village_site.py 會呼叫。

VILLAGES_P("63000", {
  cand: {年: [[候選人, 政黨, 簡稱, 顏色]×3（依號次）]},
  towns: {鄉鎮鍵: {y: {年: [[三人得票, 有效票, 投票數, 選舉人數] 或 0；合併計票多一項村里名]}, pv: [[三黨得票（依 2024 總統號次的政黨）, 有效票] 或 0，同上], cut: {年: [村里序號]}}},
  left: {年 或 "pv": [[鄉鎮全名, 名稱, 有效票]]}   有開票但現在的村里界畫不出來的
})
對名：只認同一個鄉鎮裡、異體字換成同一種寫法後完全相同的名字（canon），桃園市 2014 年底改制前的「村」對現在的「里」。真的改名、整併的不硬配。
cut：跟前一屆之間界線可能調整過的村里，網頁不算增減。鄉鎮裡有村里消失或新增，而且這個村里的選舉人數變化跟全鄉鎮中位數差超過 CUT 才算；
     沒有村里異動的鄉鎮，這種偏離只有約 2%，所以少數可能只是人口真的變多。
"""
import json
import math
import statistics
import unicodedata

from fetch_village_map import DATE, PRES_DATES, PV
from paths import RAW
from prepare_ref import to_current
from prepare_town import norm, town_key
from prepare_village import code_to_county

VARIANT = str.maketrans("売壳槺舘豊晋双峯脚瑶濓萡埧瓊磘", "殼殼糠館豐晉雙峰腳瑤濂箔垻欍瑤")
JOIN = "、"
CUT = math.log(1.15)
TOWNS_CHANGED = ("桃園市", "2014-12-25")  # 升格那天村改成里


def canon(name: str, county: str = "", date: str = "9999") -> str:
    n = unicodedata.normalize("NFKC", name).translate(VARIANT)
    return n[:-1] + "里" if county == TOWNS_CHANGED[0] and date < TOWNS_CHANGED[1] and n.endswith("村") else n


def rows(path) -> list[dict]:
    return [r for rs in json.loads(path.read_text(encoding="utf-8")).values() for r in rs]


def rename(name: str, county: str, date: str, now: list[str]) -> str:
    """那一屆的名字 → 現在的寫法；「甲村、乙村」逐個換，並照現在的順序排。對不到的保留原名。"""
    at: dict[str, list[str]] = {}
    for n in now:
        at.setdefault(canon(n), []).append(n)
    parts = [at.get(canon(p, county, date), []) for p in name.split(JOIN)]
    if any(len(p) != 1 for p in parts):
        return name
    return JOIN.join(sorted((p[0] for p in parts), key=now.index))


def race(folder, towns_from, date: str, now: dict[tuple[str, str], list[str]], keep: list[str] | None = None) -> tuple[list[tuple[str, str]], dict]:
    """→ ([(候選人, 政黨)] 依號次, {(縣市, 鄉鎮鍵): {村里名: [各得票, 有效票, 投票數, 選舉人數]}})。keep＝只留這幾黨（政黨票）。逐鄉鎮核對村里加總＝鄉鎮層級的有效票。"""
    c2n, cands, out = code_to_county(date), {}, {}
    for f in sorted(folder.glob("tickets_*.json")):
        code = f.stem[len("tickets_"):]
        county = to_current(c2n[code])
        town = {r["dept_code"]: r for r in rows(towns_from(code))}
        votes: dict = {}
        names: dict = {}
        for r in rows(f):
            if (r.get("is_vice") or "").strip() == "Y":  # 副總統另列一行，票數跟總統重複
                continue
            k = r["dept_code"], r["li_code"]
            names[k] = norm(r["area_name"])
            who = r["party_name"] if keep else r["cand_no"]
            if not keep:
                cands[who] = (r["cand_name"], r["party_name"])
            votes.setdefault(k, {})[who] = votes.get(k, {}).get(who, 0) + r["ticket_num"]
        total: dict = {}
        for r in rows(folder / f"profiles_{code}.json"):
            k = r["dept_code"], r["li_code"]
            v = votes.pop(k)
            if sum(v.values()) != r["valid_ticket"]:
                raise SystemExit(f"{date} {county} {r['area_name']}：得票合計不等於有效票")
            total[k[0]] = total.get(k[0], 0) + r["valid_ticket"]
            tk = town_key(county, norm(town[k[0]]["area_name"]))
            name = rename(names[k], county, date, now[county, tk])
            line = [v.get(p, 0) for p in keep] + [r["valid_ticket"]] if keep else [v[i] for i in sorted(v)] + [r["valid_ticket"], r["vote_ticket"], r["votable_population"]]
            own = out.setdefault((county, tk), {})
            if name in own:
                raise SystemExit(f"{date} {county}{tk}：{name} 出現兩次")
            own[name] = line
        if votes or any(total[t] != town[t]["valid_ticket"] for t in total) or total.keys() != town.keys():
            raise SystemExit(f"{date} {county}：村里加總跟鄉鎮層級不同")
    return [cands[i] for i in sorted(cands)], out


def moved_borders(a: dict[str, list], b: dict[str, list]) -> set[str]:
    """一個鄉鎮相鄰兩屆 {村里: [..., 選舉人數]} → 界線可能調整過的村里。"""
    def members(x):
        return {p for n in x for p in n.split(JOIN)}
    both = [n for n in a if n in b and a[n][-1] and b[n][-1]]
    if members(a) == members(b) or not both:
        return set()
    grow = {n: math.log(b[n][-1] / a[n][-1]) for n in both}
    mid = statistics.median(grow.values())
    return {n for n, g in grow.items() if abs(g - mid) > CUT}


def load(now: dict[tuple[str, str], list[str]], parties: list[str]) -> tuple[dict, dict, dict]:
    """now＝{(縣市, 鄉鎮鍵): 現在的村里}；parties＝2024 三位候選人的政黨。→ (歷屆候選人, {年: 得票}, 政黨票)"""
    cands, past = {}, {}
    for d in PRES_DATES:
        cands[d[:4]], past[d[:4]] = race(RAW / "village_pres" / d, lambda c, d=d: RAW / "town" / f"P0_{d}" / f"profiles_{c}.json", d, now)
    _, pv = race(PV, lambda c: RAW / "legislator" / f"L4_{DATE}" / f"profiles_D_{c}.json", DATE, now, parties)
    return cands, past, pv
