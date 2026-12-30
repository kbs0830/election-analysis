"""提名賽局頁 → site/sntv-game-data.js 與 data/processed/council_nomination.csv。用法：python src/build_sntv.py（約 15 秒）

縣市議員選區一人投一票、選好幾席。一個黨提名太多會分票，提名太少會少拿席次，對手也在想同一件事。
  賽局    國民黨、民進黨各自決定提名幾人（1 到應選名額＋1），其他候選人的票照實際結果不變。
          假設各黨在選區的總票數固定，跟提名幾人無關；黨內怎麼分有兩種：
            hist  照過去的不平均：1998–2026 年兩黨提名 k 人時，第 1 名到第 k 名平均各拿幾成（不到 10 個例子的人數用 8 人的形狀推）
            even  完全平均
          票多的人當選，不管婦女保障名額。同票時算給後面的人（其他 > 民進黨 > 國民黨），兩黨不會因為同票占便宜。
  均衡    兩黨都沒辦法只靠改自己的人數多拿席次（純策略納許均衡）。每個選區把整張表算完，不是用迭代找的。
  提名多寡  實際人數比所有均衡裡的人數都多＝多，都少＝少，在中間＝差不多。
  席次流向  把一個黨的票平均分給最多能當選的人數（build_local.most），比實際多拿的席次，是從誰手上拿的。別人的票不變。
  M+1     Cox 的說法：應選 M 席時，有機會的候選人大約是 M+1 位。有效候選人數＝1 ÷ 得票比例平方和。
"""
import csv
import json
from collections import Counter, defaultdict

import numpy as np

from build_local import KIND, districts, most
from build_personal import DPP, KMT, NONE
from paths import PROCESSED, ROOT
from prepare_ref import to_current
from registry import m_cycle

OUT = ROOT / "site" / "sntv-game-data.js"
TPP = "台灣民眾黨"
ENOUGH, BASE = 10, 8


def templates(ds: list[dict], top: int) -> tuple[dict, dict]:
    """→ {k: 第 1 到第 k 名各拿黨票的比例}、{k: 用了幾個例子}"""
    got = defaultdict(list)
    for d in ds:
        for p in (KMT, DPP):
            v = np.array(sorted((c["ticket_num"] for c in d["cands"] if c["party_name"] == p), reverse=True), float)
            if len(v):
                got[len(v)].append(v / v.sum())
    out = {}
    for k in range(1, top + 1):
        if len(got[k]) >= ENOUGH:
            r = np.mean(got[k], axis=0)
        else:
            r = np.interp(np.linspace(0, 1, k), np.linspace(0, 1, BASE), np.mean(got[BASE], axis=0))
        out[k] = [round(float(x), 5) for x in r / r.sum()]
    return out, {k: len(v) for k, v in sorted(got.items())}


def share(mode: str, k: int, hist: dict) -> list[float]:
    return hist[k] if mode == "hist" else [1 / k] * k


def outcome(a: list[float], b: list[float], others: list[float], n: int) -> tuple[int, int]:
    """得票最高的 n 位裡，國民黨、民進黨各幾位。"""
    top = sorted([(-v, 2) for v in a] + [(-v, 1) for v in b] + [(-v, 0) for v in others])[:n]
    return sum(w == 2 for _, w in top), sum(w == 1 for _, w in top)


def matrix(kmt: int, dpp: int, others: list[float], n: int, mode: str, hist: dict) -> np.ndarray:
    """[國民黨 i+1 人][民進黨 j+1 人] → (國民黨席次, 民進黨席次)"""
    A = [[kmt * s for s in share(mode, k, hist)] for k in range(1, n + 2)]
    B = [[dpp * s for s in share(mode, k, hist)] for k in range(1, n + 2)]
    return np.array([[outcome(a, b, others, n) for b in B] for a in A])


def balance(m: np.ndarray) -> list[tuple[int, int]]:
    """兩邊都是最佳反應的格子 → [(國民黨人數, 民進黨人數)]"""
    ok = (m[:, :, 0] == m[:, :, 0].max(0)) & (m[:, :, 1] == m[:, :, 1].max(1)[:, None])
    return [(int(i) + 1, int(j) + 1) for i, j in np.argwhere(ok)]


def side(real: int, ks: list[int]) -> int:
    return 1 if real > max(ks) else -1 if real < min(ks) else 0


def flows(ds: list[dict]) -> dict:
    """{黨: {原因: {多拿的席次原本是誰的: 席}}}"""
    name = lambda p: {KMT: "k", DPP: "d", NONE: "i"}.get(p, "o")  # noqa: E731
    out = {p: {w: Counter() for w in ("many", "few", "uneven")} for p in "kd"}
    for d in ds:
        now = Counter(name(c["party_name"]) for c in sorted(d["cands"], key=lambda c: -c["ticket_num"])[:d["n"]])
        for p, full in (("k", KMT), ("d", DPP)):
            mine = [c["ticket_num"] for c in d["cands"] if c["party_name"] == full]
            rest = [(c["ticket_num"], name(c["party_name"])) for c in d["cands"] if c["party_name"] != full]
            k = most(sum(mine), [v for v, _ in rest], d["n"]) if mine else 0
            if k <= now[p]:
                continue
            new = Counter(q for _, q in sorted([(sum(mine) / k, p)] * k + rest, key=lambda x: -x[0])[:d["n"]])
            why = "many" if len(mine) > k else "few" if len(mine) < k else "uneven"
            for q in set(now) - {p}:
                out[p][why][q] += now[q] - new[q]
    return {p: {w: {q: c[q] for q in "kdoi" if q != p} for w, c in x.items()} for p, x in out.items()}


def main() -> None:
    ds = [{**d, "now": to_current(d["county"])} for d in districts()]  # 合併前的縣市也用現在的名稱；選區名稱旁邊會寫當時的縣市
    ds.sort(key=lambda d: (d["date"], d["now"], d["county"], d["kind"], d["area"]))
    top = max(d["n"] for d in ds) + 1
    hist, used = templates(ds, top)
    game, rows, tally, cox = [], [], defaultdict(Counter), []
    for d in ds:
        by = defaultdict(list)
        for c in d["cands"]:
            by[c["party_name"] if c["party_name"] in (KMT, DPP, TPP) else "x"].append(c["ticket_num"])
        v = np.array([c["ticket_num"] for c in d["cands"]], float)
        enp, cycle = float(1 / ((v / v.sum()) ** 2).sum()), m_cycle(d["date"])
        cox.append([cycle, d["now"], d["n"], round(enp, 2), len(v)])
        line = [d["date"], d["now"], d["county"], KIND[d["kind"]] or "區域", int(d["area"]), d["n"], len(v), round(enp, 2)]
        if d["n"] < 2 or not by[KMT] or not by[DPP]:
            rows.append([*line, len(by[KMT]), len(by[DPP]), *[""] * 8])
            continue
        others, extra = by[TPP] + by["x"], []
        for mode in ("hist", "even"):
            m = matrix(sum(by[KMT]), sum(by[DPP]), others, d["n"], mode, hist)
            ne = balance(m)
            seats = {tuple(int(x) for x in m[i - 1, j - 1]) for i, j in ne}
            t = tally[mode]
            t["n"] += 1
            t["none"] += not ne
            t["one"] += len(ne) == 1
            t["split"] += len(seats) > 1  # 不同的均衡，席次不一樣
            if ne:
                ks, js = [i for i, _ in ne], [j for _, j in ne]
                for p, real, x in (("k", len(by[KMT]), ks), ("d", len(by[DPP]), js)):
                    t[p, side(real, x)] += 1
                    t[p, cycle, side(real, x)] += 1
                if mode == "hist":
                    s = min(seats)
                    extra = [min(ks), max(ks), min(js), max(js), *s]
        real = outcome(by[KMT], by[DPP], others, d["n"])
        rows.append([*line, len(by[KMT]), len(by[DPP]), *(extra or [""] * 6), *real])
        game.append([d["date"], d["now"], d["area"], d["kind"], d["n"], d["towns"], *(sorted(by[p], reverse=True) for p in (KMT, DPP, TPP, "x")), d["county"], cycle])
    cycles = sorted({c[0] for c in cox})
    total = {mode: {"n": t["n"], "none": t["none"], "one": t["one"], "split": t["split"], **{p: [t[p, s] for s in (1, 0, -1)] for p in "kd"}, "by": {p: [[t[p, y, s] for s in (1, 0, -1)] for y in cycles] for p in "kd"}} for mode, t in tally.items()}
    flow = flows([d for d in ds if d["n"] > 1])
    print(total, flow, used, sep="\n")
    with open(PROCESSED / "council_nomination.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["投票日", "縣市", "當時縣市", "選區類型", "選區", "應選", "參選人數", "有效候選人數", "國民黨提名", "民進黨提名", "國民黨均衡最少", "國民黨均衡最多", "民進黨均衡最少", "民進黨均衡最多", "均衡國民黨席次", "均衡民進黨席次", "實際國民黨席次", "實際民進黨席次"])
        w.writerows(rows)
    x = {"cycles": cycles, "tmpl": hist, "used": used, "game": game, "total": total, "flow": flow, "cox": cox}
    OUT.write_text("window.SNTV=" + json.dumps(x, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8", newline="\n")
    print(f"{OUT.name}：{OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
