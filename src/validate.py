"""驗證 dist/election/*.json：對每個資料集、每一屆都跑同一套檢查，不寫死年份。新增一屆（例：2028）後自動套用。

錯誤（exit 1）：資料不可能是對的 — 縣市層級跟鄉鎮加總對不起來、得票率加起來超過 100%、地圖找不到對應的縣市／鄉鎮、輪次沒排序、任何一屆缺縣市或缺鄉鎮（查過原因的例外列在 KNOWN_MISSING）。
警告（不擋）：值得看一眼 — 某屆沒有鄉鎮資料、第一名與第二名的領先幅度跟票數不一致。
最後印出「每個資料集最新一屆」的摘要，肉眼對一下新聞上的數字。

  python src/validate.py
"""
import json
import sys

import pandas as pd

import slices
from build_site import ref_passed
from datasets import DATASETS, DIST, problems
from paths import PROCESSED, ROOT

NO_POLYGON: set[tuple[str, str]] = set()  # 資料有、地圖上沒有多邊形的 (縣市, 鄉鎮)；2026-12-23 換成內政部界線後沒有例外
MERGED = {"台中市", "台南市", "高雄市"}  # 2010 縣市合併；縣市長、議員在那之前是不同的選舉，不收
FIVE_CITIES = {"台北市", "新北市", "台中市", "台南市", "高雄市"}
# 已知、查過原因的缺縣市：(資料集檔名, 輪次) → 缺的縣市（其餘輪次缺任何一個縣市都算錯誤）
KNOWN_MISSING = {("v", "2009/10"): lambda counties: counties - FIVE_CITIES}  # 2010 年 6 月的縣市村里長，中選會沒有得票資料
errors: list[str] = []
warns: list[str] = []
TRIO = ["民主進步黨", "中國國民黨", "台灣民眾黨"]  # spatial_econ.py 的 TRIO


def load(name: str) -> dict:
    return json.loads((DIST / name).read_text(encoding="utf-8"))


def check_party(name: str, d: dict, counties: set[str], towns: dict, exact: bool, candidate: bool) -> None:
    """縣市長、總統、立委、議員、村里長：[前幾名, 領先, 投票率, 領先票數, 合計, …]。"""
    cycles = d["cycles"]
    if cycles != sorted(cycles, key=lambda c: d["dates"][c]):
        errors.append(f"{name}: cycles 沒有依日期排序 {cycles}")
    for cy in cycles:
        if cy not in d["dates"]:
            errors.append(f"{name}: {cy} 沒有日期")
        if cy not in d["nat"]:
            errors.append(f"{name}: {cy} 沒有縣市層級資料")
            continue
        unknown = set(d["nat"][cy]) - counties
        if unknown:
            errors.append(f"{name} {cy}: 地圖上找不到這些縣市 {sorted(unknown)}")
        for county, rec in d["nat"][cy].items():
            top = rec[0]
            if sum(c[2] for c in top) > 100.05:
                errors.append(f"{name} {cy} {county}: 得票率合計 {sum(c[2] for c in top):.2f}% > 100")
            if len(top) > 1 and rec[0][0][2] < rec[0][1][2] - 1e-9 and candidate:
                warns.append(f"{name} {cy} {county}: 前三名沒有依得票排序")
            # 縣市層級 = 鄉鎮加總（有鄉鎮資料時）
            tdata = d["town"].get(county, {}).get(cy)
            if tdata:
                tsum = sum(t[4] for t in tdata.values())
                if tsum != rec[4]:
                    msg = f"{name} {cy} {county}: 縣市有效票 {rec[4]:,} ≠ 鄉鎮加總 {tsum:,}（差 {rec[4] - tsum:+,}）"
                    (errors if exact else warns).append(msg)
                gone = set(towns.get(county, {}).get("t", {})) - set(tdata)
                if gone:  # 每一屆都查：鄉鎮撞名合併、原始檔漏一個鄉鎮，都會在這裡現形
                    errors.append(f"{name} {cy} {county}: 缺鄉鎮 {sorted(gone)}")
                bad = [k for k in tdata if k not in towns.get(county, {}).get("t", {}) and (county, k) not in NO_POLYGON]
                if bad:
                    errors.append(f"{name} {cy} {county}: 地圖找不到這些鄉鎮 {bad}")
            elif d["town"]:
                warns.append(f"{name} {cy} {county}: 沒有鄉鎮資料")
        allowed = KNOWN_MISSING[name, cy](counties) if (name, cy) in KNOWN_MISSING else (MERGED if name in ("m", "c") and d["dates"][cy] < "2010-01-01" else set())
        lost = counties - set(d["nat"][cy]) - allowed
        if lost:
            errors.append(f"{name} {cy}: 缺縣市 {sorted(lost)}")


def check_ref(d: dict, counties: set[str], towns: dict) -> None:
    for c in d["cases"]:
        k = c["k"]
        nat = d["nat"].get(k, {})
        if len(nat) != len(counties):
            errors.append(f"ref {k}: 縣市數 {len(nat)}（地圖上有 {len(counties)}）")
        for county, rec in nat.items():
            gone = set(towns.get(county, {}).get("t", {})) - set(d["town"].get(county, {}).get(k, {}))
            if gone:
                errors.append(f"ref {k} {county}: 缺鄉鎮 {sorted(gone)}")
            bad = [t for t in d["town"].get(county, {}).get(k, {}) if t not in towns.get(county, {}).get("t", {}) and (county, t) not in NO_POLYGON]
            if bad:
                errors.append(f"ref {k} {county}: 地圖找不到這些鄉鎮 {bad}")
            tsum = [sum(t[i] for t in d["town"].get(county, {}).get(k, {}).values()) for i in range(4)]
            if tsum != rec:
                errors.append(f"ref {k} {county}: 縣市 {rec} ≠ 鄉鎮加總 {tsum}")
            if rec[0] + rec[1] > rec[3]:
                errors.append(f"ref {k} {county}: 同意＋不同意 > 投票數")
        if nat and c["res"] in ("Y", "N"):  # 用法定門檻自己算一次，要跟中選會公告的結果一樣
            tot = [sum(r[i] for r in nat.values()) for i in range(4)]
            if ref_passed(c["rule"], *tot) != (c["res"] == "Y"):
                errors.append(f"ref {k}: 依門檻 {c['rule']} 計算的結果跟公告（{c['res']}）不同 {tot}")
        if c["res"] not in ("Y", "N"):
            warns.append(f"ref {k}: 通過與否欄位是 {c['res']!r}")


def check_ballots(label: str, df: pd.DataFrame) -> None:
    """每個鄉鎮：候選人（或同意＋不同意）得票合計＝有效票；有效票＋無效票＝投票數。df 要有 key、votes、valid、invalid、ballots。"""
    for what, bad in (("得票合計 ≠ 有效票", df[df.votes != df.valid]), ("有效票＋無效票 ≠ 投票數", df[df.valid + df.invalid != df.ballots])):
        for r in bad.itertuples():
            warns.append(f"{label} {r.key}: {what}（得票 {r.votes:,}、有效 {r.valid:,}、無效 {r.invalid:,}、投票數 {r.ballots:,}）")


def check_processed() -> None:
    """清理後的 CSV 還有無效票，網站的 JSON 沒有，所以票數加總在這裡核對。"""
    def csv(name: str) -> pd.DataFrame:
        return pd.read_csv(PROCESSED / name)

    for label, votes, turn, keys in (("縣市長／總統", "town_votes.csv", "town_turnout.csv", ["dataset", "date", "county", "tkey"]),
                                     ("立委政黨票", "leg_pv.csv", "leg_turnout.csv", ["date", "county", "tkey"])):
        if (PROCESSED / turn).exists():
            j = csv(votes).groupby(keys, as_index=False).votes.sum().merge(csv(turn), on=keys)
            check_ballots(label, j.assign(key=j[keys].agg(" ".join, axis=1)))
    if (PROCESSED / "ref_town.csv").exists():
        r = csv("ref_town.csv")
        check_ballots("公投", r.assign(votes=r.agree + r.disagree, key=r.date + "#" + r.case.astype(str) + " " + r.county + " " + r.tkey))


def check_nominal(nominal: dict, m: dict, counties: set[str]) -> None:
    """名義換黨＝同一人連任、政黨欄改變。換了人就是真的換黨，不能寫進 notes.json 的 nominal。"""
    for cy, notes in nominal.items():
        if not isinstance(notes, dict) or set(notes) - counties:
            errors.append(f"nominal[{cy}] 格式不對或有不存在的縣市（要 {{輪次: {{縣市: 說明}}}}）")
            continue
        i = m["cycles"].index(cy)
        for county in notes:
            (a, pa, _), (b, pb, _) = (m["nat"][m["cycles"][k]][county][0][0] for k in (i - 1, i))
            if a != b or pa == pb:
                errors.append(f"nominal[{cy}] {county}: 不是「同一人換政黨欄」（{a} → {b}）")


def check_extra(counties: set[str], towns: dict) -> None:
    """消長、分裂投票、變形地圖、空間分析：每個鍵都要在地圖上，變形地圖與空間分析要一個不漏。"""
    names = [n for n in ("swing", "split", "geo-cartogram", "spatial") if not (DIST / f"{n}.json").exists()]
    if names:
        warns.append(f"沒有 {names}（先跑 swing.py、cartogram.py、spatial_econ.py）")
        return
    full = {f"{c}/{t}" for c, g in towns.items() for t in g["t"]}
    swing, split, carto, spatial = (load(f"{n}.json") for n in ("swing", "split", "geo-cartogram", "spatial"))
    layers = [(f"swing.{d} {cy}", x["nat"][cy], x["town"][cy]) for d, x in swing["ds"].items() for cy in x["nat"]]
    layers += [(f"split.{p['a']}{p['b']} {cy}", x["nat"], x["town"]) for p in split["pairs"] for cy, x in p["cycles"].items()]
    for label, nat, town in layers:
        bad = (set(nat) - counties) | ({f"{c}/{t}" for c, x in town.items() for t in x} - full)
        if bad:
            errors.append(f"{label}: 地圖上沒有 {sorted(bad)[:5]}")
    for ds in DATASETS:  # 相鄰兩屆都有縣市資料，就要有消長
        if ds["id"] in swing["ds"]:
            x = load(f"{ds['file']}.json")
            for a, b in zip(x["cycles"], x["cycles"][1:]):
                lost = set(x["nat"][a]) & set(x["nat"][b]) - set(swing["ds"][ds["id"]]["nat"].get(b, {}))
                if lost:
                    errors.append(f"swing.{ds['id']} {b}: 缺縣市 {sorted(lost)}")
    triples(spatial, counties, full)
    for label, keys, want in (("六角格", carto["hex"], counties), ("縣市圓", carto["circle"][""], counties), ("鄉鎮圓", carto["circle"]["*"], full), ("全台鄉鎮底圖", carto["nation"], full), ("社經資料", spatial["demo"], full), *((f"模型差距 {p}", r, full) for p, r in spatial["resid"].items())):
        if set(keys) != want:
            errors.append(f"{label}: 少 {sorted(want - set(keys))[:5]}、多 {sorted(set(keys) - want)[:5]}")


def triples(spatial: dict, counties: set, full: set) -> None:
    """三元色圖、雙變量地圖的數字：地方齊全，政黨票要跟立委那份資料一樣，切點由小到大。"""
    leg = load("l.json")
    for cy, by in spatial["tri"].items():
        lost = (counties | full) ^ set(by)
        if lost:
            errors.append(f"三黨比例 {cy}: 地方不符 {sorted(lost)[:5]}")
        rows = {**leg["nat"][cy], **{f"{c}/{t}": r for c, x in leg["town"].items() for t, r in x.get(cy, {}).items()}}
        for k, r in rows.items():
            for name, _, pct in (r[7] or [[]])[0]:
                if name in TRIO and abs(by[k][TRIO.index(name)] - pct) > 0.011:
                    errors.append(f"三黨比例 {cy} {k} {name}: {by[k]} ≠ {pct}")
    if set(spatial["demoCounty"]) != counties:
        errors.append("社經資料（縣市）: 縣市不符")
    for name, x in spatial["cut"].items():
        for q in ([c for y in x.values() for c in y.values()] if name == "t" else x.values()):
            if not q[0] < q[1]:
                errors.append(f"切點 {name}: {q}")


def summary(name: str, label: str, d: dict) -> str:
    last = d["cycles"][-1]
    nat = d["nat"][last]
    tot = sum(r[4] for r in nat.values())
    return f"{label}：{len(d['cycles'])} 屆，最新 {last}（{d['dates'][last]}），{len(nat)} 縣市，有效票合計 {tot:,}"


def check_bellwether() -> None:
    """章魚哥的鄉鎮誤差：從得票檔用另一種寫法重算（Σ 比全國多出來的部分），跟網頁資料逐格比。"""
    text = (ROOT / "site" / "bellwether-data.js").read_text(encoding="utf-8")
    bell = json.loads(text.split("=", 1)[1].rstrip(";\n"))
    pos = {k: i for i, (k, _) in enumerate(bell["towns"])}
    tv, pv, ref = (pd.read_csv(PROCESSED / f"{n}.csv") for n in ("town_votes", "leg_pv", "ref_town"))
    votes: dict[tuple, dict] = {}
    for r in tv[tv.dataset == "P"].itertuples():
        votes.setdefault(("P", r.date, ""), {}).setdefault(f"{r.county}/{r.tkey}", {})[r.cand] = r.votes
    for r in pv.itertuples():
        votes.setdefault(("L", r.date, ""), {}).setdefault(f"{r.county}/{r.tkey}", {})[r.party] = r.votes
    for r in ref.itertuples():
        votes.setdefault(("R", r.date, str(r.case)), {})[f"{r.county}/{r.tkey}"] = {"同意": r.agree, "不同意": r.disagree}
    mine = {}
    for (kind, date, _), places in votes.items():
        total: dict = {}
        for own in places.values():
            for o, n in own.items():
                total[o] = total.get(o, 0) + n
        every, line = sum(total.values()), [None] * len(pos)
        for k, own in places.items():
            here = sum(own.values())
            line[pos[k]] = sum(max(0, own.get(o, 0) / here - n / every) for o, n in total.items()) * 10000
        mine.setdefault((kind, date), []).append(line)
    for r in bell["races"]:
        if not any(None not in x and max(abs(a - b) for a, b in zip(x, r["e"])) < 0.51 for x in mine.get((r["k"], r["d"]), [])):
            errors.append(f"章魚哥 {r['t'][:20]}: 誤差跟得票檔重算的不同（先跑 build_bellwether.py）")
    if len(bell["races"]) != sum(map(len, mine.values())):
        errors.append("章魚哥：選票張數不符")


def main() -> int:
    counties = set(load("geo-county.json")["county"])
    towns = load("geo-town.json")["town"]
    errors.extend(problems())
    lines = []
    for d in DATASETS:
        name = d["file"]
        if not (DIST / f"{name}.json").exists():
            warns.append(f"沒有 {name}.json")
            continue
        x = load(f"{name}.json")
        if d["kind"] == "referendum":
            check_ref(x, counties, towns)
            last = max(x["cases"], key=lambda c: (c["date"], c["no"]))
            lines.append(f"{d['label']}：{len(x['cases'])} 案，最新 {last['date']} 案{last['no']}")
        else:
            check_party(name, x, counties, towns, exact=d.get("exactSums", True), candidate=d["kind"] == "candidate")
            lines.append(summary(name, d["label"], x))
    nominal = load("nominal.json")
    check_nominal(nominal, load("m.json"), counties)
    check_processed()
    check_extra(counties, towns)
    check_bellwether()
    errors.extend(slices.problems(DIST) if (DIST / "SHA256SUMS").exists() else ["沒有 SHA256SUMS（先跑 export_json.py）"])

    print("── 各資料集最新一屆（對一下新聞上的數字）──")
    print("\n".join(lines))
    print(f"\n警告 {len(warns)}、錯誤 {len(errors)}")
    for w in warns[:40]:
        print("  警告:", w)
    if len(warns) > 40:
        print(f"  …還有 {len(warns) - 40} 條警告")
    for e in errors[:40]:
        print("  錯誤:", e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
