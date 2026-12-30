"""第一名沒過半的選舉，如果前兩名再比一次會怎樣 → site/runoff-data.js（兩輪決選頁用）與 data/processed/runoff.csv。

總統（1996 起）、縣市長（1994 起，含 2010 年合併前的縣市）、區域立委（2008 起）。
只算「其他人的票要有幾成流向第二名才會換人」，不猜選民真的會怎麼投。
"""
import csv
import json
from collections import defaultdict

from paths import PROCESSED, RAW, ROOT

NEW = {"台北縣": "新北市", "桃園縣": "桃園市", "台中縣": "台中市", "台南縣": "台南市", "高雄縣": "高雄市"}  # 現在的縣市
P, C, L = "P", "C", "L"


def need(v1: int, v2: int, rest: int, away: float = 0.0) -> float:
    """其他人的票有 away 成不來投第二輪；剩下的票裡，第二名至少要拿到幾成才會跟第一名平手。"""
    return .5 + (v1 - v2) / (2 * (1 - away) * rest)


def sure(votes: list[int]) -> bool:
    """即時複選制（一輪一輪淘汰最後一名）的最後兩人，一定就是第一輪的前兩名：後面所有人的票全給第三名，也追不上第二名。"""
    return len(votes) < 4 or sum(votes[2:]) < votes[1]


def mayors() -> dict:
    out = defaultdict(list)
    for f in sorted((RAW / "history").glob("C[12]_*.json")):
        for r in next(iter(json.loads(f.read_text(encoding="utf-8")).values())):
            out[int(f.stem[3:7]), r["area_name"].replace("臺", "台")].append((r["cand_name"].strip(), r["party_name"], r["ticket_num"], r["is_victor"].strip() == "*"))
    for r in next(iter(json.loads((RAW / "mayor_chiayi_redo_2022.json").read_text(encoding="utf-8")).values())):  # 2022 年嘉義市候選人過世，延後投票
        out[2022, "嘉義市*"].append((r["cand_name"].strip(), r["party_name"], r["ticket_num"], r["is_victor"].strip() == "*"))
    if out.get((2022, "嘉義市")) and any(x[3] for x in out[2022, "嘉義市"]):
        raise SystemExit("2022 年嘉義市已經有當選人，不能再用延後投票的檔")
    out[2022, "嘉義市"] = out.pop((2022, "嘉義市*"))
    return out


def races() -> list[dict]:
    """每一場選舉：k 種類、y 年、d 名稱、c 現在的縣市、v 候選人 [姓名, 政黨, 得票]（票多到少）。"""
    out = []
    by = defaultdict(lambda: defaultdict(int))
    with open(PROCESSED / "town_votes.csv", encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["dataset"] == "P":
                by[int(r["date"][:4])][r["cand"], r["party"]] += int(r["votes"])
    out += [{"k": P, "y": y, "d": "總統", "c": "", "v": [(*k, n) for k, n in g.items()]} for y, g in by.items()]
    for (y, area), g in mayors().items():
        if sum(x[3] for x in g) != 1 or not max(g, key=lambda x: x[2])[3]:
            raise SystemExit(f"{y} {area} 當選人不是剛好一位最高票")
        out.append({"k": C, "y": y, "d": area, "c": NEW.get(area, area), "v": [x[:3] for x in g]})
    leg = defaultdict(list)
    with open(PROCESSED / "leg_cands.csv", encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            leg[int(r["投票日"][:4]), r["縣市"], int(r["選區"])].append((r["候選人"], r["政黨"], int(r["得票"])))
    many = {(y, c) for y, c, no in leg if no > 1}
    out += [{"k": L, "y": y, "d": c + (f"第{no}選區" if (y, c) in many else ""), "c": NEW.get(c, c), "v": g} for (y, c, no), g in leg.items()]
    for r in out:
        r["v"].sort(key=lambda x: -x[2])
        r["n"] = sum(x[2] for x in r["v"])
    return sorted(out, key=lambda r: ((P, C, L).index(r["k"]), r["y"], r["d"]))


def main() -> None:
    R = races()
    short = [r for r in R if r["v"][0][2] * 2 < r["n"]]
    parties = sorted({x[1] for r in R for x in r["v"][:2]})
    pack = [[r["k"], r["y"], r["d"], r["c"], r["n"], [[x[0], parties.index(x[1]), x[2]] for x in r["v"][:2]], len(r["v"]), int(sure([x[2] for x in r["v"]]))] for r in short]
    seats = {y: {p: sum(r["v"][0][1] == p for r in R if r["k"] == L and r["y"] == y) for p in {r["v"][0][1] for r in R if r["k"] == L and r["y"] == y}} for y in sorted({r["y"] for r in R if r["k"] == L})}
    data = {"parties": parties, "all": {k: sum(r["k"] == k for r in R) for k in (P, C, L)}, "races": pack, "seats": {y: dict(sorted(s.items(), key=lambda q: (-q[1], q[0]))) for y, s in seats.items()}}
    (ROOT / "site" / "runoff-data.js").write_text("window.RUNOFF=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8", newline="\n")
    with open(PROCESSED / "runoff.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["選舉", "年", "選區", "縣市", "第一名", "第一名政黨", "第一名得票", "第二名", "第二名政黨", "第二名得票", "其他人得票", "有效票", "第二名要拿到幾成"])
        for r in short:
            a, b = r["v"][:2]
            rest = r["n"] - a[2] - b[2]
            w.writerow([{P: "總統", C: "縣市長", L: "區域立委"}[r["k"]], r["y"], r["d"], r["c"], *a, *b, rest, r["n"], f"{need(a[2], b[2], rest) * 100:.2f}"])
    q = sorted((need(r["v"][0][2], r["v"][1][2], r["n"] - r["v"][0][2] - r["v"][1][2]), r["y"], r["d"]) for r in short)
    print("選舉", data["all"], "不過半", {k: sum(r["k"] == k for r in short) for k in (P, C, L)}, "複選制決賽一定是前兩名", sum(x[7] for x in pack))
    print("不到 55%", sum(x[0] < .55 for x in q), "55–70%", sum(.55 <= x[0] < .7 for x in q), "70% 以上", sum(x[0] >= .7 for x in q), q[:4])


if __name__ == "__main__":
    main()
