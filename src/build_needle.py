"""開票之夜（site/needle.html）的資料、層級變異與校準 → site/needle-data.js。重播用 2024 年真正的投開票所結果，不是即時開票。

每個投開票所的基準是 2020 總統大選「同一個村里」的得票率與投票率（所號每屆會變，不拿來對）；2020 沒有這個里的用同鄉鎮。
推估方法寫在 site/needle.html 的第一段程式（makeNeedle），這裡只準備資料，並用 src/needle_check.mjs 直接跑同一段程式做兩件事：
  python src/build_needle.py --fit   用 2012→2016、2016→2020 兩次變化估各層變異（最大概似）。HYPER 取兩次裡較大的：只有兩次可參考，寧可保守
  python src/build_needle.py         產生資料，並用 500 組開票順序（另加 250 組地區先開）檢查範圍準不準，結果寫進資料檔給頁面用（約 1 分鐘）
2016、2020 沒有投開票所資料，估變異時把村里照 2024 的所數平分，得票用二項抽樣；同里各所之間的差異因此估不到，改由頁面程式在開票時現場估。
範圍放寬 1.2 倍（WIDEN）只看 2016、2020 決定。但 2024 第一次檢查沒過（小所先開到 50% 時只涵蓋 66%），才加上「現場估同里差異」「所大小」
與「兩次取較大」，所以 2024 不是完全沒看過的考題；政黨票沒有拿來調整過任何東西。

NEEDLE = {counties, towns:[[縣市序, 名稱, [大專, 65 歲以上, 三個地區因子]]], names:[每個鄉鎮的村里], count:[每個村里幾個所], el, no, base:[每個村里民進黨、國民黨得票率與投票率 ×60000],
          race:{P|L:{who:[[名稱, 簡稱, 顏色, 政黨]], votes:[民進黨, 國民黨, 民眾黨, (其他), 無效]}}, H, widen, phase0, check}；el 之類的數列是 base64 的 Uint16（小端）
"""
import base64
import json
import subprocess
import sys

import numpy as np
import pandas as pd

import village_history as vh
from build_scenario import towns
from build_station import read
from datasets import PARTY_SHORT
from fetch_village_map import DATE
from paths import PROCESSED, RAW, ROOT
from prepare_ref import to_current
from prepare_town import norm, town_key
from prepare_village import code_to_county

OUT, CHECK = ROOT / "site" / "needle-data.js", ROOT / "src" / "needle_check.mjs"
MAIN = ["民主進步黨", "中國國民黨", "台灣民眾黨"]
COLOR = {"民主進步黨": "#1b8a3c", "中國國民黨": "#1d4e9e", "台灣民眾黨": "#28a5b5"}
PRES = {"2012": "2012-01-14", "2016": "2016-01-16", "2020": "2020-01-11"}
ORDER = {"2012": (0, 1, 2), "2016": (1, 0, 2), "2020": (2, 1, 0)}  # 號次 → 民進黨、國民黨、第三人
# 變異，以「一個所只有 1 張有效票時的偶然」0.25 為單位：村里、鄉鎮、縣市、人口條件；s＝得票率，u＝投票率。--fit 的結果，兩次取較大
HYPER = {"s": {"n": .25, "v": .00043, "t": .00032, "c": .00096, "b": .007}, "u": {"n": .25, "v": .00078, "t": .00078, "c": .0049, "b": .00012}}
WIDEN = 1.2
FACTORS = 3


def villages() -> tuple[dict, dict]:
    """{(縣市碼, 鄉鎮碼, 里碼): (縣市, 鄉鎮鍵, 里名)} 與 {(縣市, 鄉鎮鍵): [里名…]}"""
    names, now, c2n = {}, {}, code_to_county(DATE)
    for f in sorted((RAW / "village_pres" / DATE).glob("profiles_*.json")):
        code = f.stem.removeprefix("profiles_")
        county = to_current(c2n[code])
        town = {r["dept_code"]: norm(r["area_name"]) for r in vh.rows(RAW / "town" / f"P0_{DATE}" / f"profiles_{code}.json")}
        for r in vh.rows(f):
            k = county, town_key(county, town[r["dept_code"]])
            names[code, r["dept_code"], r["li_code"]] = (*k, norm(r["area_name"]))
            now.setdefault(k, []).append(norm(r["area_name"]))
    return names, now


def baseline(year: str, past: dict, order: list[tuple]) -> tuple[np.ndarray, np.ndarray]:
    """每個村里 [民進黨, 國民黨, 第三人得票率, 有效票 ÷ 選舉人數]，以及是不是直接對到同名村里。"""
    p, o = past[year], ORDER[year]
    total = {t: np.sum(list(x.values()), 0) for t, x in p.items()}
    out, hit = np.empty((len(order), 4)), np.zeros(len(order), bool)
    for i, (county, town, name) in enumerate(order):
        r = p[county, town].get(name)
        hit[i] = r is not None and r[3] > 0
        r = r if hit[i] else total[county, town]
        out[i] = [r[o[0]] / r[3], r[o[1]] / r[3], r[o[2]] / r[3], r[3] / r[5]]
    return out, hit


def factors(before: str, weight: pd.Series) -> pd.DataFrame:
    """那一屆以前的總統選舉，各鄉鎮常常怎麼一起變：相鄰擺盪扣掉全國平均後的前三個主成分（跟情境沙盤同一份資料）。"""
    keys, green, _, _, dates = towns()
    w = weight.reindex(keys).fillna(0).to_numpy()
    w = w / w.sum()
    s = np.diff(green[[i for i, d in enumerate(dates) if d < before]], axis=0)
    s = s - (s @ w)[:, None]
    v = np.linalg.svd(s * np.sqrt(w), full_matrices=False)[2][:FACTORS]
    v = v * np.sign(v[np.arange(FACTORS), np.abs(v).argmax(1)])[:, None]  # 正負號固定，重跑結果才一樣
    return pd.DataFrame(np.clip((v / np.sqrt(w)).T, -4, 4), index=keys)


def b64(x) -> str:
    x = np.asarray(x)
    if x.min() < 0 or x.max() > 65535:
        raise SystemExit("超出 Uint16")
    return base64.b64encode(x.astype("<u2").tobytes()).decode()


def pack(order, vi, no, el, base, votes: dict[str, np.ndarray], before: str) -> dict:
    demo = pd.read_csv(PROCESSED / "demographics.csv")
    demo.index = demo.county + "/" + demo.tkey
    keys = list(dict.fromkeys(o[:2] for o in order))
    counties = list(dict.fromkeys(k[0] for k in keys))
    town = ["/".join(k) for k in keys]
    at = {k: i for i, k in enumerate(keys)}
    vt = np.array([at[o[:2]] for o in order])
    if (np.diff(vt) < 0).any() or (np.diff(vi) < 0).any():
        raise SystemExit("投開票所要照鄉鎮、村里排好")
    f = factors(before, pd.Series(np.bincount(vt[vi], el), town))
    names = [[] for _ in keys]
    for o in order:
        names[at[o[:2]]].append(o[2])
    return {"counties": counties, "towns": [[counties.index(k[0]), k[1], [round(float(x), 4) for x in (demo.college[t], demo.age65[t], *f.loc[t])]] for k, t in zip(keys, town)],
            "names": ["、".join(n) if not any("、" in x for x in n) else n for n in names], "count": np.bincount(vi).tolist(), "el": b64(el), "no": b64(no),
            "base": [b64(np.round(base[:, i] * 60000)) for i in (0, 1, 3)], "race": {k: {"votes": [b64(c) for c in v.T]} for k, v in votes.items()}, "H": HYPER, "widen": WIDEN}


def node(mode: str, data: list[dict]) -> dict:
    r = subprocess.run(["node", str(CHECK), mode], input=json.dumps(data).encode(), stdout=subprocess.PIPE, check=True)
    return json.loads(r.stdout)


def main() -> None:
    names, now = villages()
    past = {y: vh.race(RAW / "village_pres" / d, lambda c, d=d: RAW / "town" / f"P0_{d}" / f"profiles_{c}.json", d, now)[1] for y, d in PRES.items()}
    who, pres = read("P0")
    lists, party = read("L4")
    if set(pres) != set(party):
        raise SystemExit("總統票跟政黨票的投開票所不一樣")
    county_no = {c: i for i, c in enumerate(dict.fromkeys(n[0] for n in names.values()))}
    town_no = {t: i for i, t in enumerate(dict.fromkeys(n[:2] for n in names.values()))}
    boxes = sorted(pres, key=lambda k: (county_no[names[k[:3]][0]], town_no[names[k[:3]][:2]], *k))
    codes = list(dict.fromkeys(k[:3] for k in boxes))
    order, vi = [names[c] for c in codes], np.array([{c: i for i, c in enumerate(codes)}[k[:3]] for k in boxes])
    p, q = np.array([pres[k] for k in boxes]), np.array([party[k] for k in boxes])
    no, el = np.array([int(k[3]) for k in boxes]), p[:, -1]

    if "--fit" in sys.argv:
        rng, size = np.random.default_rng(61), np.bincount(vi, el)
        sets = []
        for year, before in (("2016", "2012"), ("2020", "2016")):
            now_, _ = baseline(year, past, order)
            total = np.array([past[year][o[:2]].get(o[2], [0] * 6)[5] for o in order])
            e = np.clip(np.round(el * np.where(total > 0, total / size, 1)[vi]), 20, 60000).astype(int)
            votes = np.array([rng.multinomial(max(5, rng.binomial(n, t)), s / s.sum()) for n, t, s in zip(e, now_[vi, 3], now_[vi, :3])])
            sets.append(pack(order, vi, no, e, baseline(before, past, order)[0], {"P": np.column_stack([votes, 0 * e])}, PRES[year]))
        print(json.dumps(node("fit", sets), indent=1))
        return

    base, hit = baseline("2020", past, order)
    cols = lambda n: [[x[1] for x in n].index(m) for m in MAIN]
    a, b = cols(who), cols(lists)
    other = q[:, :-4].sum(1) - q[:, b].sum(1)
    data = pack(order, vi, no, el, base, {"P": np.column_stack([p[:, a], p[:, -3]]), "L": np.column_stack([q[:, b], other, q[:, -3]])}, DATE)
    data["race"]["P"]["who"] = [[who[i][0], who[i][0], COLOR[m], m] for i, m in zip(a, MAIN)]
    data["race"]["L"]["who"] = [[m, PARTY_SHORT[m], COLOR[m], m] for m in MAIN]
    data["phase0"] = {"boxes": len(boxes), "villages": len(codes), "same": int(hit[vi].sum()), "voters": round(float(el[hit[vi]].sum() / el.sum()), 5)}
    if hit[vi].mean() < .99:
        raise SystemExit("直接對到 2020 同一個村里的投開票所不到 99%")
    data["check"] = node("check", [data])
    OUT.write_text("window.NEEDLE=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8", newline="\n")
    print(f"{OUT.name} {OUT.stat().st_size:,} 位元組；{data['phase0']}")
    for r in data["check"]:
        print(r)


if __name__ == "__main__":
    main()
