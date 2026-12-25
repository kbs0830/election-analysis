"""議員配票、婦女保障名額、沒有對手的里長 → site/local-power-data.js（local-power.html 用）。用法：python src/build_local.py

議員（1998–2026，區域＋原住民選區；1998 年指 1 月的縣市議員與 12 月的北高市議員）
  當選人    2009 年起用中選會的當選註記（* 當選、! 婦女保障名額當選）。1998–2006 沒有標婦女保障，2005 還有標錯人，
            改用「選區官方當選人數＋其中女性幾人」還原：得票前 N 名裡女性不夠，才換上得票次高的女性、換下得票最低的男性。
  保障席次  得票排在應選名額之外、靠女性名額當選的人。2009 年起推算結果必須跟官方註記逐人相同，不同就停。
            不能只看「票數比最高票落選男性低」：花蓮縣 2009 年第 1 選區那樣算會多出一席。
  配票      把一個黨在選區的票平均分給 k 個人，都還贏得過別人，k 最大是幾席＝最多能拿幾席；跟實際席次的差就是少拿的。
            別人的票固定不變、不管婦女名額，是事後的上限，不是真的做得到的配票。無黨籍不是一個黨，不算。
  不平均    同黨候選人之間，每 100 票要換幾票才會一樣多。
村里長（2010–2026；2010 只有五都）
  連續沒有對手：從 2026 年往回數，每一屆都只有 1 人參選；名字對不起來就停在那裡，所以是下限。
"""
import json
from collections import Counter, defaultdict

import numpy as np
import pandas as pd

from cec_rows import rows_of
from datasets import DIST
from paths import PROCESSED, ROOT
from prepare_council import COUNCIL, current, official
from prepare_ref import to_current
from prepare_town import norm, town_key
from prepare_village import V, code_to_county, first
from registry import m_cycle
from village_history import canon

OUT = ROOT / "site" / "local-power-data.js"
IND = "無黨籍及未經政黨推薦"
BIG = ["民主進步黨", "中國國民黨", "台灣民眾黨"]
VILLAGE_DATES = ["2010-11-27", "2014-11-29", "2018-11-24", "2022-11-26", "2026-11-28"]
# 得票第 11 名的女性沒有當選（原因不明），官方是 9 男 2 女：照官方男女人數各取得票最高的
BY_SEX = {("2002-01-26", "台中市", "06", "T1")}
KIND = {"T1": "", "T2": "平地原住民", "T3": "山地原住民"}


def mark(r: dict) -> str:
    return (r["is_victor"] or "").strip()


def biggest(rows: list[dict], key: str) -> dict:
    """同一人（或同一選區）重複出現時，留票數（或當選人數）最大的那一列，也就是整個選區的合計。"""
    size = "ticket_num" if key == "cand_id" else "elected_num"
    best: dict = {}
    for r in rows:
        if r[key] not in best or r[size] > best[r[key]][size]:
            best[r[key]] = r
    return best


def elect(cands: list[dict], n: int, women: int) -> tuple[list[dict], list[dict], list[dict]]:
    """選區應選 n 席、女性當選 women 人 → (當選人, 靠保障名額當選的, 因此落選的)。cands 依得票由高到低。"""
    top, rest = cands[:n], cands[n:]
    need = women - sum(r["cand_sex"] == "2" for r in top)
    if need < 0:
        raise ValueError(f"得票前 {n} 名的女性比官方女性當選人數多 {-need} 人")
    up = [r for r in rest if r["cand_sex"] == "2"][:need]
    down = [r for r in reversed(top) if r["cand_sex"] == "1"][:need]
    if len(up) != need or len(down) != need:
        raise ValueError("女性候選人不夠")
    gone = {r["cand_id"] for r in down}
    return [r for r in top if r["cand_id"] not in gone] + up, up, down


def most(total: int, others: list[int], n: int) -> int:
    """這個黨在應選 n 席的選區共 total 票，平均分給 k 人都還能當選，k 最大是多少。others＝其他候選人的票。"""
    w = sorted(others, reverse=True)
    return max((k for k in range(1, n + 1) if n - k >= len(w) or total / k > w[n - k]), default=0)


def uneven(votes: list[int]) -> float:
    """每 100 票要換幾票，同黨候選人才會一樣多。"""
    v = np.array(votes, float)
    return float(np.abs(v - v.mean()).sum() / 2 / v.sum() * 100)


def split(total: int, others: list[int], n: int, seats: int, nominated: int) -> tuple[int, dict[str, int]]:
    """→ (最多能拿幾席, 少拿的席次依原因：few 提名太少、many 提名太多、uneven 人數剛好但票不平均)。"""
    best = max(most(total, others, n), seats)
    lost = best - seats
    few = min(lost, max(0, best - nominated))
    rest = lost - few
    return best, {"few": few, "many": rest if nominated > best else 0, "uneven": 0 if nominated > best else rest}


def districts() -> list[dict]:
    """每一屆每個選區：[{date, kind, county（當時）, now（現在）, area, n, cands, won, up, down, towns}]"""
    out = []
    for f in sorted(COUNCIL.glob("cands_*.json")):
        _, subj, date, legis = f.stem.split("_")
        if date < "1998":
            continue
        names = official(subj, date, legis)[0]
        folder = COUNCIL / f"{subj}_{date}_{legis}"
        for code, name in names.items():
            path = folder / f"A_{code}.json"
            whole = [r for r in rows_of(f) if f"{r['prv_code']}_{r['city_code']}" == code]
            by: dict = defaultdict(list)
            for r in rows_of(path) if path.exists() else whole:
                by[r["area_code"] if path.exists() else r.get("ori_area_code") or r["area_code"]].append(r)  # 1998 原住民只有全國總表，選區在另一欄
            prof = COUNCIL / f"official_{subj}_{date}_{legis}_A_{code}.json"
            want = biggest(rows_of(prof), "area_code") if prof.exists() else {}
            towns: dict = defaultdict(set)
            if (d := folder / f"D_{code}.json").exists():
                for r in rows_of(d):
                    if "選舉區" not in r["area_name"]:
                        towns[r["area_code"]].add(norm(r["area_name"]))
            for area in sorted(set(by) | set(want)):
                c = sorted(biggest(by[area], "cand_id").values(), key=lambda r: (-r["ticket_num"], mark(r) not in ("*", "!")))
                where = f"{date} {norm(name)} 第 {area} 選區 {legis}"
                if not c:
                    print("略過：沒有得票檔", where)
                    continue
                marked = [r for r in c if mark(r) in ("*", "!")]
                if date < "2009" and not (subj == "T1" and legis == "T2" and not want and len(marked) == 1):  # 北高的原住民選區各 1 席，沒有選區概況檔
                    if area not in want:
                        raise SystemExit(f"{where}：沒有官方概況，先跑 fetch_council.py")
                    n, women = want[area]["elected_num"], want[area]["elected_female_num"]
                    if len(marked) == n and any(mark(r) == "!" for r in marked):  # 1998 連江、金門：概況的女性當選人數寫 0，註記有標保障名額
                        women = sum(r["cand_sex"] == "2" for r in marked)
                else:
                    n, women = len(marked), sum(r["cand_sex"] == "2" for r in marked)
                try:
                    if (date, norm(name), area, legis) in BY_SEX:
                        won, up, down = [r for s, m in (("1", n - women), ("2", women)) for r in [x for x in c if x["cand_sex"] == s][:m]], [], []
                    else:
                        won, up, down = elect(c, n, women)
                except ValueError as e:
                    raise SystemExit(f"{where}：{e}") from None
                if date >= "2009" and ({r["cand_id"] for r in won} != {r["cand_id"] for r in marked} or {r["cand_id"] for r in up} != {r["cand_id"] for r in c if mark(r) == "!"}):
                    raise SystemExit(f"{where}：推算的當選人或婦女保障名額跟官方註記不同")
                out.append({"date": date, "kind": legis, "county": norm(name), "now": current(name, date), "area": area, "n": n, "women": women, "cands": c, "won": {r["cand_id"] for r in won},
                            "same": {r["cand_id"] for r in won} == {r["cand_id"] for r in marked}, "up": up, "down": down, "towns": sorted({town_key(to_current(name), t) for t in towns[area]})})
    return out


def council(ds: list[dict], order: list[str]) -> dict:
    """order＝368 個鄉鎮鍵。"""
    rounds = list(dict.fromkeys(m_cycle(d["date"]) for d in sorted(ds, key=lambda d: d["date"])))
    at, idx = {r: i for i, r in enumerate(rounds)}, {k: i for i, k in enumerate(order)}
    parties = [p for p, _ in Counter(r["party_name"] for d in ds for r in d["cands"]).most_common()]
    seats = [[0, 0, 0] for _ in rounds]  # 席次、女性、靠保障
    ind: dict = defaultdict(lambda: [[0, 0, 0, 0] for _ in rounds])  # 縣市 → 每屆 [無黨籍得票, 總票, 無黨籍席次, 總席次]
    tally: dict = {p: [Counter() for _ in rounds] for p in BIG}
    gaps: dict = {p: defaultdict(list) for p in BIG}
    saved, fails, area, town = [], [], [], Counter()
    where = lambda d: [idx[k] for t in d["towns"] if (k := f"{to_current(d['county'])}/{t}") in idx]
    for d in ds:
        i, c = at[m_cycle(d["date"])], d["cands"]
        seats[i][0] += d["n"]
        seats[i][1] += d["women"]
        seats[i][2] += len(d["up"])
        for key in ["全國", *([d["now"]] if d["now"] else [])]:
            x = ind[key][i]
            if d["kind"] == "T1":  # 原住民選區是另一張選票，得票率不混在一起；席次全部算
                x[0] += sum(r["ticket_num"] for r in c if r["party_name"] == IND)
                x[1] += sum(r["ticket_num"] for r in c)
            x[2] += sum(r["cand_id"] in d["won"] and r["party_name"] == IND for r in c)
            x[3] += d["n"]
        label = f"第 {int(d['area'])} 選區" + (f"（{KIND[d['kind']]}）" if KIND[d["kind"]] else "")
        who = [[r["cand_name"], parties.index(r["party_name"]), r["ticket_num"]] for r in d["up"]], [[r["cand_name"], parties.index(r["party_name"]), r["ticket_num"]] for r in d["down"]]
        if d["up"]:
            here = where(d)
            saved.append([i, d["county"], label, d["n"], *who, here])
            for j in here:
                town[j] += len(d["up"])
        if d["kind"] != "T1":
            continue
        for p in BIG:
            v = [r["ticket_num"] for r in c if r["party_name"] == p]
            if not v or not sum(v):
                continue
            s = sum(r["cand_id"] in d["won"] for r in c if r["party_name"] == p)
            best, why = split(sum(v), [r["ticket_num"] for r in c if r["party_name"] != p], d["n"], s, len(v))
            t = tally[p][i]
            t.update({"votes": sum(v), "districts": 1, "nominated": len(v), "seats": s, "best": best, **why})
            if len(v) > 1:
                gaps[p][min(len(v), 5), i].append(uneven(v))
            if best - s >= 2:
                fails.append([i, d["county"], label, d["n"], BIG.index(p), len(v), s, best, sorted(v, reverse=True)])
        area.append([i, d["county"], int(d["area"]), d["n"], [[r["cand_name"], parties.index(r["party_name"]), r["ticket_num"], int(r["cand_sex"] == "2"), (2 if r in d["up"] else 1) if r["cand_id"] in d["won"] else 0] for r in c], where(d)])
    keys = ("districts", "nominated", "seats", "best", "few", "many", "uneven", "votes")
    return {"rounds": rounds, "parties": parties, "seats": seats, "ind": dict(ind), "saved": saved, "tie": [d["same"] for d in ds].count(False),
            "party": [[[t[k] for k in keys] for t in tally[p]] for p in BIG],
            "gap": [[[n, len(x := [g for (m, _), y in gaps[p].items() if m == n for g in y]), round(float(np.mean(x)), 1)] for n in range(2, 6) if any(m == n for m, _ in gaps[p])] for p in BIG],
            "fails": sorted(fails, key=lambda x: (x[6] - x[7], -x[0])), "area": area, "town": [town[j] for j in range(len(order))]}


def heads() -> pd.DataFrame:
    """每屆每個村里：幾人參選、當選人（同票是空的）、女性、是不是現任。村里名照 village_history 的寫法統一。"""
    out = []
    for date in VILLAGE_DATES:
        folder, names = V / f"hist_{date}", code_to_county(date)
        for f in sorted(folder.glob("tickets_*.json")):
            code = f.stem[len("tickets_"):]
            if code not in names or not (county := current(names[code], date)):
                continue
            town = {r["dept_code"]: norm(r["area_name"]) for r in first(folder / f"profiles_{code}.json")}
            by: dict = defaultdict(list)
            for r in rows_of(f):
                by[r["dept_code"], r["li_code"]].append(r)
            for (dept, _), g in by.items():
                w = next((r for r in g if mark(r) in ("*", "!")), None)
                out.append([date, county, town_key(county, town[dept]), norm(g[0]["area_name"]), len(g), w and w["cand_name"] + str(w["cand_birthyear"]), int(bool(w) and w["cand_sex"] == "2"), int(bool(w) and w["is_current"] == "Y")])
    return pd.DataFrame(out, columns=["date", "county", "tkey", "village", "cands", "who", "female", "again"])


def streaks(rows: dict[str, tuple[int, str | None]]) -> tuple[int, int]:
    """一個村里 {投票日: (幾人參選, 當選人)} → (到 2026 年連續幾屆沒有對手, 現在的里長連續當選幾屆)。中間缺一屆就停。"""
    alone = same = 0
    now = rows.get(VILLAGE_DATES[-1])
    for date in reversed(VILLAGE_DATES):
        if date not in rows or rows[date][0] != 1:
            break
        alone += 1
    for date in reversed(VILLAGE_DATES):
        if not now or not now[1] or date not in rows or rows[date][1] != now[1]:
            break
        same += 1
    return alone, same


def village(order: list[str]) -> dict:
    df = pd.read_csv(PROCESSED / "village_detail.csv")  # 村里名已經把自造字還原；其他欄位用原始檔
    raw = heads()
    if len(df) != len(raw) or (df.cands.to_numpy() != raw.cands.to_numpy()).any() or (df.tkey != raw.tkey).any():
        raise SystemExit("村里長原始檔跟 village_detail.csv 的順序或參選人數對不起來")
    raw["village"] = [canon(n, c, d) for n, c, d in zip(df.village, df.county, df.date)]
    keep: dict = defaultdict(dict)
    for r in raw.itertuples():
        keep[f"{r.county}/{r.tkey}", r.village][r.date] = (r.cands, r.who)
    show = {(f"{r.county}/{r.tkey}", canon(r.village, r.county, r.date)): r.village for r in df[df.date == VILLAGE_DATES[-1]].itertuples()}
    towns: dict = {k: {"n": 0, "run": [0] * 6, "list": []} for k in order}
    same, runs, full = Counter(), Counter(), 0
    for (tk, name), rows in keep.items():
        if VILLAGE_DATES[-1] not in rows:
            continue
        a, s = streaks(rows)
        t = towns[tk]
        t["n"] += 1
        t["run"][a] += 1
        runs[a] += 1
        same[s] += 1
        full += len(rows) == len(VILLAGE_DATES)
        if a >= 4:
            t["list"].append([show[tk, name], a])
    raw["key"] = raw.county + "/" + raw.tkey
    g = raw.groupby(["key", "date"]).agg(n=("cands", "size"), one=("cands", lambda x: int((x == 1).sum())), female=("female", "sum"))
    five = raw[raw.county.isin(["台北市", "新北市", "台中市", "台南市", "高雄市"])]
    total = lambda x: [[int(len(y)), int((y.cands == 1).sum()), int(y.female.sum()), int(y.again.sum()), int(y.who.notna().sum())] for _, y in x.groupby("date")]
    demo = pd.read_csv(PROCESSED / "demographics.csv")
    demo.index = demo.county + "/" + demo.tkey
    share = np.array([towns[k]["run"][1:] for k in order]).sum(1) / np.array([towns[k]["n"] for k in order])
    long = np.array([sum(towns[k]["run"][4:]) for k in order]) / np.array([towns[k]["n"] for k in order])
    n = np.array([towns[k]["n"] for k in order])
    old = demo.age65.reindex(order).to_numpy()
    size = (demo["pop"].reindex(order) / n).to_numpy()  # 每個村里平均幾人

    def fifths(x: np.ndarray) -> list:
        part = np.argsort(np.argsort(x, kind="stable")) * 5 // len(x)
        return [[round(float(x[part == q].min()), 1), round(float(x[part == q].max()), 1), int(n[part == q].sum()), round(float((share * n)[part == q].sum() / n[part == q].sum() * 100), 1),
                 round(float((long * n)[part == q].sum() / n[part == q].sum() * 100), 1)] for q in range(5)]

    return {"dates": VILLAGE_DATES, "total": total(raw), "five": total(five), "run": [runs[i] for i in range(6)], "same": [same[i] for i in range(6)], "linked": full,
            "towns": [[towns[k]["n"], towns[k]["run"], sorted(towns[k]["list"], key=lambda x: (-x[1], x[0])), [[int(v) for v in g.loc[(k, d)]] if (k, d) in g.index else 0 for d in VILLAGE_DATES]] for k in order],
            "old": fifths(old), "size": fifths(size), "r": [round(float(np.corrcoef(x, share)[0, 1]), 2) for x in (old, np.log(size))]}


def main() -> None:
    g = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8"))
    order = sorted(g["nation"], key=list(g["nation"]).index)
    ds = districts()
    seats = pd.read_csv(PROCESSED / "council_seats.csv")
    seats = seats[seats.date >= "1998"].groupby(["date", "county"]).seats.sum()
    mine = Counter()
    for d in ds:
        if d["now"]:
            mine[d["date"], d["now"]] += d["n"]
    if bad := {k: (v, mine[k]) for k, v in seats.items() if mine[k] != v}:
        raise SystemExit(f"席次跟 council_seats.csv 不同：{bad}")
    c, v = council(ds, order), village(order)
    x = {"vb": g["vb"], "shape": [g["nation"][k]["d"] for k in order], "towns": [[k, g["nation"][k]["n"]] for k in order], "c": c, "v": v}
    OUT.write_text("window.LOCAL=" + json.dumps(x, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8", newline="\n")
    print(f"{OUT.name}：{OUT.stat().st_size // 1024} KB")
    print("屆次 [席次, 女性, 靠保障]", dict(zip(c["rounds"], c["seats"])), "\n註記跟還原不同的選區", c["tie"])
    for p, rows in zip(BIG, c["party"]):
        print(p, "[選區, 提名, 席次, 最多, 提太少, 提太多, 不平均]", rows)
    print("不平均 [提名人數, 選區, 每 100 票換幾票]", c["gap"], "\n少拿 2 席以上", len(c["fails"]), [f[:8] for f in c["fails"][:8]])
    print("無黨籍 全國", c["ind"]["全國"])
    print("里長 [村里, 同額, 女性, 現任連任, 有當選人]", v["total"], "\n五都", v["five"], "\n連續沒對手 0–5 屆", v["run"], "現任連續 0–5 屆", v["same"], "五屆都對得上", v["linked"], "\n老年人口五等分", v["old"], "\n村里大小五等分", v["size"], "r", v["r"])


if __name__ == "__main__":
    main()
