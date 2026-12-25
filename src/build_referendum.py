"""23 案全國性公投跟藍綠版圖的關係 → site/referendum-data.js（公投專題頁）

  政黨綁定度  各鄉鎮的同意率，有多少差異能從「時間最近的總統選舉」民進黨、國民黨得票率看出來（加權 R²，權重是有效票）
  投票綁定度  同樣的算法，改看投票率。2004、2008 年藍綠的差別在去不去領票，不在同意率
  區間        整個縣市一起重抽 1,000 次的 5–95%（同縣市的鄉鎮不獨立）
  兩條軸      23 案同意率的加權相關矩陣做主成分，取兩個，varimax 轉軸。方向：第一軸跟民進黨得票率同向，第二軸跟第 14 案（同性婚姻）同意率同向

REF = {vb, shape, towns, cases:[{id, date, no, name, topic, pass, agree, turn, base, r2, ci, r2pv, r2turn, r, sd, rest, r2demo, demo:[殘差跟五個條件的相關], load:[軸一, 軸二]}],
       y:[案][鄉鎮] 同意率×10, e:[案][鄉鎮] 實際−照藍綠版圖估計×10, score:[[軸一, 軸二]×100], eig, same, axis, turnout}
用法：python src/build_referendum.py（要先跑 prepare_demographics.py、cartogram.py；約 5 秒）
"""
import json

import numpy as np
import pandas as pd

from datasets import DIST
from paths import PROCESSED, ROOT

OUT = ROOT / "site" / "referendum-data.js"
DPP, KMT = "民主進步黨", "中國國民黨"
BASE = {"2004": "2004-03-20", "2008": "2008-03-22", "2018": "2020-01-11", "2021": "2020-01-11", "2022": "2024-01-13", "2025": "2024-01-13", "2026": "2024-01-13"}
PV = {**BASE, "2004": "2008-01-12", "2008": "2008-01-12"}  # 不分區政黨票 2008 年才有
DEMO = {"age65": "65 歲以上占比", "young": "20–39 歲占比", "college": "大專以上占比", "income_median": "所得中位數（對數）", "indigenous": "原住民占比"}
NAME = {("2004-03-20", 1): "增購反飛彈裝備", ("2004-03-20", 2): "兩岸協商互動架構", ("2008-01-12", 3): "追討國民黨黨產", ("2008-01-12", 4): "追究國家領導人責任",
        ("2008-03-22", 5): "以台灣名義加入聯合國", ("2008-03-22", 6): "務實名稱重返聯合國", ("2018-11-24", 7): "火力發電每年降 1%", ("2018-11-24", 8): "停建燃煤電廠",
        ("2018-11-24", 9): "維持禁止日本核災地區食品", ("2018-11-24", 10): "民法婚姻限一男一女", ("2018-11-24", 11): "國中小不實施同志教育", ("2018-11-24", 12): "民法婚姻以外保障同性",
        ("2018-11-24", 13): "以台灣名義參加東京奧運", ("2018-11-24", 14): "民法婚姻保障同性", ("2018-11-24", 15): "性平教育納入同志教育", ("2018-11-24", 16): "廢除 2025 非核條文",
        ("2021-12-18", 17): "核四商轉", ("2021-12-18", 18): "禁止萊豬進口", ("2021-12-18", 19): "公投綁大選", ("2021-12-18", 20): "三接遷離藻礁", ("2022-11-26", 1): "18 歲公民權修憲",
        ("2025-08-23", 21): "核三繼續運轉", ("2026-11-28", 22): "用核電、廢除非核家園"}
PAIR = ["county", "tkey"]
LATE = "2018"  # 穩健性檢查：只看這一年以後的


def r2(x: np.ndarray, y: np.ndarray, w: np.ndarray) -> tuple[float, np.ndarray]:
    """加權迴歸的 R² 與殘差。"""
    x, s = np.c_[np.ones(len(y)), x], np.sqrt(w)
    e = y - x @ np.linalg.lstsq(x * s[:, None], y * s, rcond=None)[0]
    return float(1 - (w * e ** 2).sum() / (w * (y - np.average(y, weights=w)) ** 2).sum()), e


def corr(a: np.ndarray, b: np.ndarray, w: np.ndarray) -> float:
    c = np.cov(a, b, aweights=w)
    return float(c[0, 1] / np.sqrt(c[0, 0] * c[1, 1]))


def varimax(v: np.ndarray) -> np.ndarray:
    """回傳轉軸矩陣（正交）。"""
    turn = np.eye(v.shape[1])
    for _ in range(1000):
        m = v @ turn
        a, _, b = np.linalg.svd(v.T @ (m ** 3 - m * (m ** 2).mean(0)))
        new = a @ b
        if np.abs(new - turn).max() < 1e-10:
            break
        turn = new
    return turn


def axes(y: np.ndarray, w: np.ndarray, col: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """（負荷＝每案跟兩條軸的相關, 每個鄉鎮的分數（加權標準差 1）, 每個主成分占的比例）。col＝每案的權重，不給就一樣重。"""
    z = (y - np.average(y, axis=0, weights=w)) / np.sqrt(np.cov(y.T, aweights=w, ddof=0).diagonal())
    q = z * np.sqrt(np.ones(y.shape[1]) if col is None else col)
    val, vec = np.linalg.eigh((q * (w / w.sum())[:, None]).T @ q)
    val, vec = val[::-1], vec[:, ::-1]
    score = q @ vec[:, :2] / np.sqrt(val[:2]) @ varimax(vec[:, :2] * np.sqrt(val[:2]))
    return (z * (w / w.sum())[:, None]).T @ score, score, val / val.sum()


def orient(load: np.ndarray, score: np.ndarray, dpp: np.ndarray, marry: int, w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    c = [corr(score[:, k], dpp, w) for k in (0, 1)]
    o = [0, 1] if abs(c[0]) >= abs(c[1]) else [1, 0]
    load, score = load[:, o], score[:, o]
    sign = np.array([np.sign(c[o[0]]), np.sign(load[marry, 1])])
    return load * sign, score * sign


def likeness(a: np.ndarray, b: np.ndarray) -> float:
    """Tucker 一致係數：兩組負荷像不像，1 是一樣。"""
    return float((a * b).sum() / np.sqrt((a ** 2).sum() * (b ** 2).sum()))


def shares(f: str, keys: pd.MultiIndex) -> dict[str, np.ndarray]:
    t = pd.read_csv(PROCESSED / f)
    if "dataset" in t:
        t = t[t.dataset == "P"]
    n = t.groupby(["date", *PAIR]).votes.sum()
    g = {p: t[t.party == p].groupby(["date", *PAIR]).votes.sum() for p in (DPP, KMT)}
    return {d: np.c_[[(g[p][d].reindex(keys).fillna(0) / n[d].loc[keys] * 100).to_numpy() for p in (DPP, KMT)]].T for d in n.index.levels[0]}


def main() -> None:
    r = pd.read_csv(PROCESSED / "ref_town.csv")
    ids = sorted({(d, int(c)) for d, c in zip(r.date, r.case)})
    if set(ids) != set(NAME):
        raise SystemExit(f"案子對不上，要補 NAME：{set(ids) ^ set(NAME)}")
    keys = pd.MultiIndex.from_tuples(sorted(set(zip(r.county, r.tkey))), names=PAIR)
    wide = {k: r.pivot(index=PAIR, columns=["date", "case"], values=k).loc[keys, ids].to_numpy(float) for k in ("agree", "valid", "ballots", "electors")}
    if any(np.isnan(v).any() for v in wide.values()):
        raise SystemExit("有鄉鎮缺某一案")
    y, turn = wide["agree"] / wide["valid"] * 100, wide["ballots"] / wide["electors"] * 100
    info = pd.read_csv(PROCESSED / "ref_cases.csv").set_index(["date", "case"])
    pres, pv = shares("town_votes.csv", keys), shares("leg_pv.csv", keys)
    demo = pd.read_csv(PROCESSED / "demographics.csv").set_index(PAIR).loc[keys, list(DEMO)]
    demo = demo.assign(income_median=np.log(demo.income_median)).to_numpy()
    county = keys.get_level_values(0).to_numpy()
    blocks, rng = [np.flatnonzero(county == c) for c in np.unique(county)], np.random.default_rng(54)
    draws = [np.concatenate([blocks[j] for j in rng.integers(0, len(blocks), len(blocks))]) for _ in range(1000)]

    late = [i for i, (d, _) in enumerate(ids) if d >= LATE]
    marry = ids.index(("2018-11-24", 14))
    dpp, w = pres["2024-01-13"][:, 0], wide["valid"].mean(1)
    load, score, eig = axes(y, w)
    load, score = orient(load, score, dpp, marry, w)
    wl = wide["valid"][:, late].mean(1)
    a, b, _ = axes(y[:, late], wl)
    a, _ = orient(a, b, dpp, late.index(marry), wl)
    day = np.array([1 / sum(e == d for e, _ in ids) for d, _ in ids])  # 每個投票日一樣重：2018 年一次 10 案，不然會占太多
    c, b, _ = axes(y, w, day)
    c, _ = orient(c, b, dpp, marry, w)

    cases, rest = [], []
    for i, (d, n) in enumerate(ids):
        x, wv, el, q = pres[BASE[d[:4]]], wide["valid"][:, i], wide["electors"][:, i], info.loc[(d, n)]
        fit, e = r2(x, y[:, i], wv)
        rest.append(e)
        ci = np.quantile([r2(x[j], y[j, i], wv[j])[0] for j in draws], [.05, .95])
        cases.append({"id": f"{d[:4]}-{n}", "date": d, "no": "修憲" if q.type == "A" else str(n), "name": NAME[d, n], "topic": " ".join(q.topic.split()), "pass": int(q.result == "Y"),
                      "agree": round(wide["agree"][:, i].sum() / wv.sum() * 100, 1), "turn": round(wide["ballots"][:, i].sum() / el.sum() * 100, 1), "base": BASE[d[:4]][:4],
                      "r2": round(fit, 3), "ci": ci.round(3).tolist(), "r2pv": round(r2(pv[PV[d[:4]]], y[:, i], wv)[0], 3), "r2turn": round(r2(x, turn[:, i], el)[0], 3),
                      "r": round(corr(x[:, 0], y[:, i], wv), 2), "sd": round(float(np.sqrt(np.cov(y[:, i], aweights=wv, ddof=0))), 1), "rest": round(float(np.sqrt(np.average(e ** 2, weights=wv))), 1),
                      "r2demo": round(r2(np.c_[x, demo], y[:, i], wv)[0], 3), "demo": [round(corr(e, demo[:, k], wv), 2) for k in range(len(DEMO))], "load": load[i].round(2).tolist()})
        print(cases[-1]["id"], cases[-1]["name"], *(cases[-1][k] for k in ("r2", "ci", "r2pv", "r2turn", "r", "r2demo", "load")))

    days = sorted({d for d, _ in ids if d >= LATE})
    at = {d: [i for i, (e, _) in enumerate(ids) if e == d] for d in days}
    el = np.c_[[wide["electors"][:, at[d]].mean(1) for d in days]].T
    tt = np.c_[[wide["ballots"][:, at[d]].mean(1) for d in days]].T / el * 100
    step = {k: tt[:, days.index(q)] - tt[:, days.index(p)] for k, p, q in (("2018→2021", "2018-11-24", "2021-12-18"), ("2021→2022", "2021-12-18", "2022-11-26"))}
    g = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))
    names = ["/".join(k) for k in keys]
    out = {"vb": g["vb"], "shape": [g["nation"][k]["d"] for k in names], "towns": [[k, g["nation"][k]["n"]] for k in names], "demo": list(DEMO.values()), "cases": cases,
           "y": (y.T * 10).round().astype(int).tolist(), "e": (np.array(rest) * 10).round().astype(int).tolist(), "score": (score * 100).round().astype(int).tolist(), "eig": eig[:5].round(3).tolist(),
           "same": {"late": [round(likeness(load[late, k], a[:, k]), 2) for k in (0, 1)], "day": [round(likeness(load[:, k], c[:, k]), 2) for k in (0, 1)]},
           "axis": {"dpp": [round(corr(score[:, k], dpp, w), 2) for k in (0, 1)], "demo": [[round(corr(score[:, k], demo[:, j], w), 2) for j in range(len(DEMO))] for k in (0, 1)]},
           "turnout": {"days": days, "nat": [round(float(np.average(tt[:, j], weights=el[:, j])), 1) for j in range(len(days))], "town": tt.round(1).tolist(),
                       "step": {k: {"mean": round(float(np.average(v, weights=el[:, 1])), 1), "demo": [round(corr(v, demo[:, j], el[:, 1]), 2) for j in range(len(DEMO))]} for k, v in step.items()}}}
    print("主成分", out["eig"], "一致", out["same"], "軸", out["axis"], "投票率", out["turnout"]["nat"], out["turnout"]["step"])
    OUT.write_text("window.REF=" + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8", newline="\n")
    print(f"{OUT.name}：{OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
