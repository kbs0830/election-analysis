"""國會席次模擬（site/seats.html）的資料 → site/seats-data.js。

2008 起（單一選區兩票制，113 席）：政黨票、中選會公布的各黨不分區席次、原住民立委當選人的政黨、73 個選區每位候選人的得票。
1995–2004（複數選區）：區域立委各黨得票與席次。當時不分區與僑選沒有另外投票，中選會資料庫也沒有名單，所以只算區域。
格式：SEATS={party:[[名稱, 簡稱, 顏色]], years:{年:{pv:[[黨, 票]], list:[[黨, 不分區席次]], ab:[[黨, 原住民席次]], d:[[選區, [[黨, 票]…]]…]}}, old:{年:{v:[[黨, 票]], s:[[黨, 席]]}}}
黨＝party 的序號。制度怎麼換算寫在網頁裡，tests/test_seats.py 會拿現行制度的結果跟中選會公布的席次逐黨核對。
用法：python src/build_seats.py（要先有 fetch_legislator.py 的檔案）
"""
import json
from collections import Counter

from cec_rows import district_rows, rows_of
from datasets import FALLBACK_COLOR, PARTY_COLOR, PARTY_SHORT
from paths import RAW, ROOT
from prepare_ref import to_current

L, OUT = RAW / "legislator", ROOT / "site" / "seats-data.js"
SIZE = {"1995": 122, "1998": 168, "2001": 168, "2004": 168}  # 區域立委名額


def won(r: dict) -> bool:
    return (r["is_victor"] or "").strip() in ("*", "!")


def national(legis: str, date: str) -> list[dict]:
    return rows_of(L / f"{legis}_{date}" / "tickets_N_00_000.json")


def districts(date: str) -> dict[str, list[dict]]:
    names = json.loads((L / "county_names.json").read_text(encoding="utf-8"))[f"L1_{date}"]
    out: dict = {}
    for f in sorted((L / f"L1_{date}").glob("tickets_A_*.json")):
        county = to_current(names[f.stem[len("tickets_A_"):]])
        for r in district_rows(rows_of(f)):
            out.setdefault((f.stem, r["area_code"], county), []).append(r)
    many = Counter(f for f, _, _ in out)
    named = {c + (f"第 {int(a)} 選區" if many[f] > 1 else ""): v for (f, a, c), v in out.items()}
    if len(named) != len(out):  # 1998–2004 縣市合併前的舊縣與舊市改用現名會撞名，這幾屆只用全國合計
        return {f"{c}{f}{a}": v for (f, a, c), v in out.items()}
    return named


def build() -> dict:
    parties: dict[str, int] = {}

    def at(name: str) -> int:
        return parties.setdefault(name, len(parties))

    def pairs(c) -> list[list[int]]:
        return [[at(p), n] for p, n in Counter(c).most_common() if n]

    years, old = {}, {}
    for folder in sorted(L.glob("L1_*")):
        date = folder.name[3:]
        y, ds = date[:4], districts(date)
        if y in SIZE:
            v, s = Counter(), Counter()
            for r in (r for rs in ds.values() for r in rs):
                v[r["party_name"]] += r["ticket_num"]
                s[r["party_name"]] += won(r)
            if s.total() != SIZE[y]:
                raise SystemExit(f"{y} 區域席次 {s.total()}，應該是 {SIZE[y]}")
            old[y] = {"v": pairs(v), "s": pairs(s)}
            continue
        pv = national("L4", date)
        ab = Counter(r["party_name"] for k in ("L2", "L3") for r in national(k, date) if won(r))
        x = {"pv": pairs({r["party_name"]: r["ticket_num"] for r in pv}), "list": pairs({r["party_name"]: r["elected_num"] for r in pv}), "ab": pairs(ab), "d": []}
        for name, rs in ds.items():
            rs.sort(key=lambda r: -r["ticket_num"])
            if [won(r) for r in rs] != [True] + [False] * (len(rs) - 1):
                raise SystemExit(f"{y} {name}：當選註記不是只有得票最高的那一位")
            x["d"].append([name, [[at(r["party_name"]), r["ticket_num"]] for r in rs]])
        if (len(x["d"]), ab.total(), sum(n for _, n in x["list"])) != (73, 6, 34):
            raise SystemExit(f"{y} 席次不是 73＋6＋34")
        years[y] = x
    return {"party": [[p, PARTY_SHORT.get(p, p), PARTY_COLOR.get(p, FALLBACK_COLOR)] for p in parties], "years": years, "old": old}


def main() -> None:
    x = build()
    OUT.write_text("window.SEATS=" + json.dumps(x, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8", newline="\n")
    print(f"{OUT.name}：{'、'.join(x['years'])}，另有 {'、'.join(x['old'])} 的區域席次，{OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
