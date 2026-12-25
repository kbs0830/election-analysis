"""村里地圖（site/village.html）的資料：一個縣市三個檔，點了才載入：
site/village/<縣市代碼>.js 是界線與最新一屆里長，先載入就看得到地圖；<縣市代碼>-r.js 是 2024 總統與歷屆里長，隨後補上；<縣市代碼>-p.js 是 2012–2020 總統與 2024 政黨票，看得到的時候才載入（格式見 village_history.py）。

要先有 build_village_geo.py（界線）、build_village_lisa.py（群聚檢定）、prepare_village_detail.py（里長）、cartogram.py（鄉鎮全名）的輸出。用法：python src/build_village_site.py

VILLAGES("63000", {
  n: 縣市, cand: [[總統候選人, 政黨序號]×3（依號次）], cycles: [里長輪次], party: [[名稱, 簡稱, 顏色]],
  arcs, rings: 界線，見 topology()；村里依 towns 的順序,
  towns: {鄉鎮鍵: {n: 全名, v: [村里名], r: {最新輪次: [里長，格式見 prepare_village_detail.py 的 pack()]}}}
})
VILLAGES_R("63000", {
  towns: {鄉鎮鍵: {p: [2024 總統：[三人得票, 有效票, 投票數, 選舉人數] 或 0（沒有資料）；合併計票的多一項：合併的村里名], r: {其他輪次}, g: 2024 群聚類型兩串（build_village_lisa.py）}},
  g: {perms, n, count} 群聚檢定的全台數字,
  left: {"P": [[鄉鎮全名, 名稱, 有效票]], 輪次: [[鄉鎮全名, 村里名]]}   有開票但現在的村里界畫不出來的
})
names.js 是搜尋用的全台名單，點進搜尋框才載入：VILLAGE_NAMES({縣市代碼: {鄉鎮鍵: [全名, "村里,村里"]}})
"""
import json
from collections import defaultdict

import pandas as pd

import slices
import village_history
from datasets import DIST, PARTY_COLOR, PARTY_SHORT
from fetch_village_map import PRES
from paths import PROCESSED, RAW, ROOT
from prepare_town import norm, town_key
from prepare_village import code_to_county, first
from prepare_village_detail import pack, private

LISA = ROOT / "dist" / "village-lisa.json"
GEO, OUT = ROOT / "dist" / "village-geo", ROOT / "site" / "village"
OTHER = "#b9a98a"  # 沒有專屬顏色的政黨與無黨籍，同首頁
JOIN = "、"
MOVE = {("金門縣", "烏坵"): (-117_180, 46_960), ("連江縣", "東引"): (-39_400, 14_500), ("連江縣", "莒光"): (0, -12_700)}  # 離本島太遠的鄉移到旁邊的空白海面（示意位置），單位同界線；要是 GRID 的倍數
GRID = 5  # 界線座標再取整到幾格（build_village_geo.py 的 1 格約 1 公尺；界線本來就簡化到約 20 公尺）


def chars(values: list[int]) -> str:
    """整數串壓成文字：正負交錯編碼後每 5 位元一個字，字碼 63～126（跟 Google polyline 同一種寫法）。"""
    out = []
    for v in values:
        v = v * 2 if v >= 0 else -v * 2 - 1
        while v >= 32:
            out.append(chr(63 + (32 | v & 31)))
            v >>= 5
        out.append(chr(63 + v))
    return "".join(out)


def moved(county: str, tk: str, shapes: dict[str, list[list[int]]]) -> dict[str, list[list[int]]]:
    """離島的鄉整個平移。環是差分的，只要改第一點。"""
    dx, dy = MOVE.get((county, tk), (0, 0))
    return {v: [[r[0] + dx, r[1] + dy, *r[2:]] for r in rs] for v, rs in shapes.items()}


def snap(ring: list[int]) -> list[tuple[int, int]]:
    """差分的環 → 取整後的點，去掉連續重複的點。"""
    x = y = 0
    out: list[tuple[int, int]] = []
    for i in range(0, len(ring), 2):
        x, y = x + ring[i], y + ring[i + 1]
        p = (round(x / GRID), round(y / GRID))
        if not out or p != out[-1]:
            out.append(p)
    while len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return out


def topology(villages: list[list[list[int]]]) -> tuple[str, str]:
    """相鄰村里共用的邊只存一次。回傳兩串文字（見 chars()）：
    arcs：每段 [點數, x, y, …]，座標是跟前一點的差（跨段也接著算）。
    rings：每個村里 [環數, 每環 [段數, 段…]]；段 0＝下一條新的，k＞0＝往回數第 k 條、反著走，k＜0＝往回數第 -k 條、順著走。"""
    shapes = []
    for rs in villages:
        pts = [p for p in map(snap, rs) if len(p) > 2]
        if not pts:
            raise SystemExit("有村里取整後沒有面積")
        shapes.append(pts)
    near = defaultdict(set)
    for p in (p for s in shapes for p in s):
        for i, a in enumerate(p):
            near[a] |= {p[i - 1], p[(i + 1) % len(p)]}
    seen: dict[tuple, int] = {}
    arcs, rings, x, y = [], [], 0, 0
    for s in shapes:
        rings.append(len(s))
        for p in s:
            n = len(p)
            cut = [i for i, a in enumerate(p) if len(near[a]) != 2] or [p.index(min(p))]
            rings.append(len(cut))
            for k, i in enumerate(cut):
                m = (cut[(k + 1) % len(cut)] - i) % n or n
                a = tuple(p[(i + q) % n] for q in range(m + 1))
                if a[::-1] in seen:
                    rings.append(len(seen) - seen[a[::-1]])
                elif a in seen:
                    rings.append(seen[a] - len(seen))
                else:
                    rings.append(0)
                    seen[a] = len(seen)
                    arcs.append(len(a))
                    for px, py in a:
                        arcs += [px - x, py - y]
                        x, y = px, py
    return chars(arcs), chars(rings)


def president() -> tuple[list[tuple[str, str]], dict[tuple[str, str], dict[str, list[int]]]]:
    """([(候選人, 政黨)] 依號次, {(縣市, 鄉鎮鍵): {村里名: [各候選人得票, 有效票, 投票數, 選舉人數]}})"""
    c2n, cands, out = code_to_county(PRES.name), {}, {}
    for f in sorted(PRES.glob("tickets_*.json")):
        code = f.stem[len("tickets_"):]
        county = c2n[code]
        town = {r["dept_code"]: norm(r["area_name"]) for r in first(RAW / "village" / "hist_2022-11-26" / f"profiles_{code}.json")}
        votes: dict = {}
        names: dict = {}
        for r in (r for rs in json.loads(f.read_text(encoding="utf-8")).values() for r in rs):
            if r["is_vice"].strip() == "Y":  # 副總統另列一行，票數跟總統重複
                continue
            names[r["dept_code"], r["li_code"]] = r["area_name"]  # 概況檔有兩個里名是自造字，得票檔是正常的字
            cands[r["cand_no"]] = (r["cand_name"], r["party_name"])
            votes.setdefault((r["dept_code"], r["li_code"]), {})[r["cand_no"]] = r["ticket_num"]
        prof = json.loads((PRES / f"profiles_{code}.json").read_text(encoding="utf-8"))
        for r in (r for rs in prof.values() for r in rs):
            v = votes.pop((r["dept_code"], r["li_code"]))
            line = [v[i] for i in sorted(v)]
            if sum(line) != r["valid_ticket"]:
                raise SystemExit(f"{county} {r['area_name']}：得票合計不等於有效票")
            name = norm(names[r["dept_code"], r["li_code"]]).replace("売", "壳")
            if private(name):
                raise SystemExit(f"{county}：村里名有自造字 {name.encode('unicode_escape').decode()}")
            out.setdefault((county, town_key(county, town[r["dept_code"]])), {})[name] = [*line, r["valid_ticket"], r["vote_ticket"], r["votable_population"]]
        if votes:
            raise SystemExit(f"{county}：有得票沒有概況 {list(votes)[:3]}")
    return [cands[i] for i in sorted(cands)], out


def place(have: dict[str, list[int]], names: list[str], valid: int = -3) -> tuple[list, list[tuple[str, int]]]:
    """一個鄉鎮的總統票排成跟村里名同順序。「甲村、乙村」合併計票：成員都沒有自己的票時，每個成員都放合併後的數字並註明；不然就算進畫不出來的。"""
    got, left = {}, []
    for name, x in have.items():
        if name in names:
            got[name] = x
    for name, x in have.items():
        if name in names:
            continue
        parts = name.split(JOIN)
        if len(parts) > 1 and all(p in names and p not in got for p in parts):
            got |= {p: [*x, name] for p in parts}
        else:
            left.append((name, x[valid]))
    return [got.get(n, 0) for n in names], left


def build() -> dict[str, tuple[dict, dict]]:
    """{縣市: (先載入的, 隨後補上的)}"""
    df = pd.read_csv(PROCESSED / "village_detail.csv")
    chief = pack(df)
    cands, pres = president()
    full = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))["nation"]
    out = {}
    for county, code in slices.COUNTY_CODE.items():
        src = chief[county]
        used = sorted({x[0] for t in src["towns"].values() for r in t["r"].values() for x in r if isinstance(x, list)})
        names = [src["parties"][i] for i in used]
        names += [p for _, p in cands if p not in names]
        at = {p: i for i, p in enumerate(names)}
        towns, more, left, shapes_all = {}, {}, {"P": []}, []
        last = src["cycles"][-1]
        for tk, shapes in slices.read(GEO / f"{code}.json")["towns"].items():
            shapes = moved(county, tk, shapes)
            v = sorted(shapes)
            label = full[f"{county}/{tk}"]["n"]
            p, miss = place(pres.pop((county, tk)), v)
            left["P"] += [[label, *m] for m in miss]
            t, r = src["towns"][tk], {}
            where = {n: i for i, n in enumerate(t["v"])}
            for cy, line in t["r"].items():
                r[cy] = [0 if n not in where or line[where[n]] == 0 else 1 if line[where[n]] == 1 else [at[src["parties"][line[where[n]][0]]], *line[where[n]][1:]] for n in v]
                left.setdefault(cy, [])
                left[cy] += [[label, n] for n, x in zip(t["v"], line) if x != 0 and n not in shapes]
            shapes_all += [shapes[n] for n in v]
            towns[tk] = {"n": label, "v": v, "r": {c: x for c, x in r.items() if c == last}}
            more[tk] = {"p": p, "r": {c: x for c, x in r.items() if c != last}}
        arcs, rings = topology(shapes_all)
        out[county] = ({"n": county, "cand": [[n, at[p]] for n, p in cands], "cycles": [c for c in src["cycles"] if any(c in t["r"] for m in (towns, more) for t in m.values())],
                       "party": [[p, PARTY_SHORT.get(p, p), PARTY_COLOR.get(p, OTHER)] for p in names], "arcs": arcs, "rings": rings, "towns": towns}, {"towns": more, "left": left})
    if pres:
        raise SystemExit(f"總統票有鄉鎮沒用到：{list(pres)[:5]}")
    return out


def history(towns: dict[str, dict], cands24: list[tuple[str, str]]) -> dict[str, dict]:
    """歷屆總統與 2024 政黨票，格式見 village_history.py。towns＝{縣市: build() 先載入的那份}"""
    now = {(c, k): t["v"] for c, x in towns.items() for k, t in x["towns"].items()}
    cands, past, pv = village_history.load(now, [p for _, p in cands24])
    years = [y for y in cands if y != "2024"]
    out = {}
    for county, x in towns.items():
        left, by = {y: [] for y in [*years, "pv"]}, {}
        for tk, t in x["towns"].items():
            k, own = (county, tk), {"y": {}, "cut": {}}
            for y in years:
                own["y"][y], miss = place(past[y][k], t["v"])
                left[y] += [[t["n"], *m] for m in miss]
            own["pv"], miss = place(pv[k], t["v"], -1)
            left["pv"] += [[t["n"], *m] for m in miss]
            for a, b in zip(cands, [*cands][1:]):
                hit = village_history.moved_borders(past[a][k], past[b][k])
                if hit:
                    own["cut"][b] = [i for i, n in enumerate(t["v"]) if n in hit]
            by[tk] = own
        out[county] = {"cand": {y: [[n, p, PARTY_SHORT.get(p, p), PARTY_COLOR.get(p, OTHER)] for n, p in cands[y]] for y in years}, "towns": by, "left": left}
    return out


def main() -> None:
    out = build()
    near = slices.read(LISA)
    for county, (first_part, more) in out.items():
        more["g"] = {k: near[k] for k in ("perms", "n", "count")}
        for tk, t in more["towns"].items():
            t["g"] = near["towns"][county][tk]
            if any(len(s) != len(first_part["towns"][tk]["v"]) for s in t["g"]):
                raise SystemExit(f"{county}{tk}：群聚檢定的村里數不對，要重跑 build_village_lisa.py")
    past = history({c: x for c, (x, _) in out.items()}, president()[0])
    out = {c: (*two, past[c]) for c, two in out.items()}
    OUT.mkdir(parents=True, exist_ok=True)
    for county, three in out.items():
        code = slices.COUNTY_CODE[county]
        for name, call, x in zip((code, f"{code}-r", f"{code}-p"), ("VILLAGES", "VILLAGES_R", "VILLAGES_P"), three):
            (OUT / f"{name}.js").write_text(f'{call}("{code}",{json.dumps(x, ensure_ascii=False, separators=(",", ":"))});', encoding="utf-8")
    names = {slices.COUNTY_CODE[c]: {k: [t["n"], ",".join(t["v"])] for k, t in x["towns"].items()} for c, (x, *_) in out.items()}
    (OUT / "names.js").write_text(f"VILLAGE_NAMES({json.dumps(names, ensure_ascii=False, separators=(',', ':'))});", encoding="utf-8")
    size = sum(f.stat().st_size for f in OUT.glob("*.js"))
    print(f"村里地圖 {len(out)} 個縣市、{sum(len(t['v']) for x, *_ in out.values() for t in x['towns'].values())} 個村里，{size / 1e6:.1f} MB；總統票畫不出來的 {sum(m[2] for _, x, _ in out.values() for m in x['left']['P']):,} 張")


if __name__ == "__main__":
    main()
