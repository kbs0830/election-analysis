"""行政區沿革對照：鄉鎮（1994–2026 每次選舉當時的名稱）與村里（2010–2026 相鄰兩屆名冊的差別）→ site/history/towns.csv、villages.csv

全部從中選會選舉資料庫當時的名冊推出來，沒有官方的逐里異動表可以對，所以每一筆都寫「依據」，推不出來的標「不可直接比」：
  改名（推定）   同一個鄉鎮只少一個里、只多一個里，選舉人數接近
  併入（推定）   少了一個里，剛好有一個里多出來的選舉人數跟它接近，而且只有這一種解釋
  拆出（推定）   反過來
  不可直接比     其他。包含名冊只有里名沒有選舉人數的屆次（里長選舉）
「村」改「里」只算改制，不算異動。2010 年只有五都有里長名冊。
用法：python src/admin_history.py
"""
import collections
import csv
import itertools
import statistics

from fetch_village_map import PRES_DATES
from paths import RAW, ROOT
from prepare_ref import to_current
from prepare_town import TOWN, county_names, norm, town_key
from prepare_village import code_to_county
from prepare_village_detail import restore
from village_history import JOIN, canon, rows

OUT = ROOT / "site" / "history"
OLD = {"台北縣": "新北市", "桃園縣": "桃園市", "台中縣": "台中市", "台南縣": "台南市", "高雄縣": "高雄市"}
CLOSE = 0.05  # 選舉人數差多少以內算接近
MANY = 4  # 一個鄉鎮一次動到超過這麼多個里，湊巧對上的機會太高，不推定
NOT_VILLAGE = ("各里平地", "山地原住民")  # 計票的名目，不是里
NO_RACE = {("新北市", "三重", "長安里"), ("新北市", "永和", "永成里"), ("彰化縣", "田尾", "新興村"), ("南投縣", "中寮", "永和村"), ("嘉義縣", "太保", "安仁里")}  # 2026 年資料庫沒有這幾個里的里長選舉，里還在
VILLAGE_DATES = ("2010-11-27", "2014-11-29", "2018-11-24", "2022-11-26", "2026-11-28")


def town_names() -> dict[tuple[str, str], list[tuple[str, str]]]:
    """{(縣市, 鄉鎮鍵): [(從哪次選舉起, 當時的名稱)]}"""
    seen: dict = collections.defaultdict(lambda: collections.defaultdict(set))
    cn = county_names()
    for d in sorted(TOWN.glob("[CP]*_*")):
        code, date = d.name.split("_", 1)
        for f in sorted(d.glob("tickets_*.json")):
            raw = cn.get((code, date, f.stem.split("_", 1)[1]))
            if raw is None:
                continue
            county = OLD.get(norm(raw), norm(raw))
            for r in rows(f):
                n = norm(r["area_name"])
                seen[county, town_key(county, n)][date].add(norm(raw) + n)
    out = {}
    for k, h in seen.items():
        seq: list = []
        for date in sorted(h):
            now = "＋".join(sorted(h[date]))
            if not seq or seq[-1][1] != now:
                seq.append((date, now))
        out[k] = seq
    return out


def rosters() -> dict[str, dict[tuple[str, str], dict[str, tuple[str, int | None]]]]:
    """{投票日: {(縣市, 鄉鎮鍵): {里名的統一寫法: (當時的寫法, 選舉人數或 None)}}}。合併計票的「甲村、乙村」拆成各自的名字，沒有各自的選舉人數。"""
    raw, names = {}, collections.defaultdict(dict)
    for date in sorted({*PRES_DATES, *VILLAGE_DATES}):
        pres = date in PRES_DATES
        folder = RAW / ("village_pres" if pres else "village") / (date if pres else f"hist_{date}")
        c2n, lines = code_to_county(date), {}
        for f in sorted(folder.glob("tickets_*.json")):
            code = f.stem[len("tickets_"):]
            county = to_current(c2n[code])
            towns = {r["dept_code"]: norm(r["area_name"]) for r in rows(TOWN / f"P0_{date}" / f"profiles_{code}.json" if pres else folder / f"profiles_{code}.json")}
            size = {(r["dept_code"], r["li_code"]): r["votable_population"] for r in rows(folder / f"profiles_{code}.json")} if pres else {}
            for r in rows(f):
                key = code, r["dept_code"], r["li_code"]
                names[date][key] = norm(r["area_name"])
                lines[key] = (county, town_key(county, towns[r["dept_code"]])), size.get(key[1:])
        raw[date] = lines
    fixed = restore(names)  # 有幾屆的罕見字是自造字，換回正常的字
    out: dict = {}
    for date, lines in raw.items():
        here = out[date] = collections.defaultdict(dict)
        for key, (k, n) in lines.items():
            parts = fixed[date][key].split(JOIN)
            for v in parts:
                if v not in NOT_VILLAGE:
                    here[k][canon(v, k[0], date)] = v, n if len(parts) == 1 else None
    return out


def explain(a: dict[str, tuple[str, int | None]], b: dict[str, tuple[str, int | None]]) -> list[tuple[str, str, str, str]]:
    """一個鄉鎮相鄰兩屆的名冊 → [(前, 後, 判斷, 依據)]。a、b＝{統一寫法: (寫法, 選舉人數)}"""
    gone, new = sorted(a.keys() - b.keys()), sorted(b.keys() - a.keys())
    if not gone and not new:
        return []
    both = [n for n in a if n in b and a[n][1] and b[n][1]]
    whole = both and all(x[n][1] for x, ns in ((a, gone), (b, new)) for n in ns)
    if not whole:
        why = "名冊沒有各里的選舉人數"
        return [(a[n][0], "", "不可直接比", why) for n in gone] + [("", b[n][0], "不可直接比", why) for n in new]
    mid = statistics.median(b[n][1] / a[n][1] for n in both)
    near = lambda x, y: abs(x / y - 1) <= CLOSE  # noqa: E731
    out, used = [], set()
    if len(gone) + len(new) > MANY:
        why = f"這個鄉鎮一次動到 {len(gone) + len(new)} 個里，分不出誰併到哪裡"
        return [(a[n][0], "", "不可直接比", why) for n in gone] + [("", b[n][0], "不可直接比", why) for n in new]
    if len(gone) == len(new) == 1 and near(b[new[0]][1], a[gone[0]][1] * mid):
        g, n = gone[0], new[0]
        return [(a[g][0], b[n][0], "改名（推定）", f"同鄉鎮只有這一組，選舉人數 {a[g][1]:,} → {b[n][1]:,}")]
    for x, y, ns, flip in ((a, b, gone, False), (b, a, new, True)):
        k = 1 / mid if flip else mid
        claim = collections.defaultdict(list)
        for n in ns:
            # 對面有哪個里，加上這個里之後人數才對得上，不加就對不上
            fit = [m for m in both if near(y[m][1], (x[m][1] + x[n][1]) * k) and not near(y[m][1], x[m][1] * k)]
            if len(fit) == 1:
                claim[fit[0]].append(n)
        for m, who in claim.items():
            if len(who) == 1:  # 好幾個里都說自己併進同一個里，就是互相矛盾，全部不算
                n = who[0]
                used.add(n)
                note = f"{m} {x[m][1]:,}＋{x[n][1]:,} ↔ {y[m][1]:,}"
                out.append((y[m][0], x[n][0], "拆出（推定）", note) if flip else (x[n][0], y[m][0], "併入（推定）", note))
    out += [(a[n][0], "", "不可直接比", "人數對不上，或不只一種解釋") for n in gone if n not in used] + [("", b[n][0], "不可直接比", "人數對不上，或不只一種解釋") for n in new if n not in used]
    return out


def villages(r: dict) -> list[tuple]:
    """總統選舉的名冊有各里選舉人數，所以拿它們互相比；中間的里長選舉名冊只用來看改變最早出現在哪一次。頭尾兩段只有里名。"""
    chain = [min(r), *PRES_DATES, max(r)]
    out = []
    for a, b in itertools.pairwise(chain):
        between = [d for d in r if a < d <= b]
        for k in sorted(r[a].keys() & r[b].keys()):
            back = {x[0]: n for n, x in r[a][k].items()}, {x[0]: n for n, x in r[b][k].items()}
            for old, new, *what in explain(r[a][k], r[b][k]):
                if b == max(r) and (*k, old) in NO_RACE:
                    continue
                gone, come = back[0].get(old), back[1].get(new)
                first = next((d for d in between if k in r[d] and (gone is not None and gone not in r[b][k] and gone not in r[d][k] or come is not None and come not in r[a][k] and come in r[d][k])), b)
                out.append((a, b, first, *k, old, new, *what))
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    t = town_names()
    with open(OUT / "towns.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["縣市", "鄉鎮市區", "從哪次選舉起", "當時的名稱"])
        w.writerows((k[0], h[-1][1].removeprefix(k[0]), *x) for k, h in sorted(t.items()) for x in h)
    r = rosters()
    v = villages(r)
    with open(OUT / "villages.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["前一次選舉", "後一次選舉", "最早在哪次選舉看到改變", "縣市", "鄉鎮市區", "之前", "之後", "判斷", "依據"])
        w.writerows((*x[:4], t[x[3], x[4]][-1][1].removeprefix(x[3]), *x[5:]) for x in v)
    print("鄉鎮", len(t), "名稱變過", sum(len(h) > 1 for h in t.values()), "合併", [k for k, h in t.items() if any("＋" in n for _, n in h)])
    for d in r:
        print(d, sum(len(x) for x in r[d].values()), "個里")
    for (a, b), g in itertools.groupby(v, key=lambda x: x[:2]):
        print(a, "→", b, dict(collections.Counter(x[7] for x in g)))


if __name__ == "__main__":
    main()
