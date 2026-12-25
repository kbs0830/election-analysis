"""每個村里的里長選舉結果 → data/processed/village_detail.csv，以及按縣市切好的 dist/village/<縣市代碼>.json（村里地圖用）。

village_detail.csv：date, cyc, county, town, tkey, village, party, pct, votes, margin, cands, female, status
  status  win＝有當選人、tie＝同票（官方檔標「?」，沒有註記抽籤結果，不寫政黨）
  margin  第一名減第二名的票數；只有 1 人參選時是空的
切片：{cycles, parties, towns: {鄉鎮: {v: [村里名], r: {輪次: [[政黨序號, 得票率, 候選人數, 女性當選 0/1, 領先票數] 或 0（那一屆沒有這個村里的資料：還沒設立、已合併，或 2010 年只有五都）或 1（同票）]}}}}

自造字：中選會有些村里名用了私有區的字，而且同一個字在不同年份的編碼不一樣（2014 的 U+E01D 與 2022 的 U+E02D 都是「廍」）。
restore() 用同一個代碼在別屆的正常寫法還原，不手寫對照表；有字還原不了就停下來。用法：python src/prepare_village_detail.py
"""
import json
from collections import Counter, defaultdict

import pandas as pd

import slices
from paths import PROCESSED, ROOT
from prepare_council import current
from prepare_town import norm, town_key
from prepare_village import V, code_to_county, first
from registry import m_cycle

OUT = ROOT / "dist" / "village"
STATUS = {"*": "win", "!": "win", "?": "tie"}


def private(s: str) -> bool:
    return any("\ue000" <= c <= "\uf8ff" for c in s)


def restore(names: dict[str, dict[tuple, str]]) -> dict[str, dict[tuple, str]]:
    """{投票日: {代碼: 村里名}} → 自造字換回正常的字。每個（投票日, 自造字）取別屆同代碼、其他字都相同的名稱裡最多的寫法。"""
    votes: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for day, own in names.items():
        for key, name in own.items():
            for other in names.values() if private(name) else ():
                good = other.get(key, "")
                if len(good) == len(name) and not private(good) and all(a == b or private(a) for a, b in zip(name, good)):
                    for a, b in zip(name, good):
                        if private(a):
                            votes[day, a][b] += 1
    out = {}
    for day, own in names.items():
        out[day] = {k: "".join(votes[day, c].most_common(1)[0][0] if private(c) and votes[day, c] else c for c in n) for k, n in own.items()}
        if left := sorted({n for n in out[day].values() if private(n)}):
            raise SystemExit(f"{day}：這些村里名的自造字還原不了：{[n.encode('unicode_escape').decode() for n in left]}")
    return out


def load() -> pd.DataFrame:
    rows, names = [], defaultdict(dict)
    for d in sorted(V.glob("hist_*")):
        date, c2n = d.name[5:], code_to_county(d.name[5:])
        for f in sorted(d.glob("tickets_*.json")):
            code = f.stem[len("tickets_"):]
            if code not in c2n or not (county := current(c2n[code], date)):
                continue
            town = {r["dept_code"]: norm(r["area_name"]) for r in first(d / f"profiles_{code}.json")}
            for r in (r for rs in json.loads(f.read_text(encoding="utf-8")).values() for r in rs):
                key = (code, r["dept_code"], r["li_code"])
                names[date][key] = r["area_name"]
                rows.append((date, m_cycle(date), county, town[r["dept_code"]], key, r["party_name"], r["ticket_num"], (r["is_victor"] or "").strip(), r["cand_sex"] == "2"))
    fixed = restore(names)
    df = pd.DataFrame(rows, columns=["date", "cyc", "county", "town", "key", "party", "votes", "mark", "female"])
    out = []
    for (date, cyc, county, town, key), g in df.groupby(["date", "cyc", "county", "town", "key"], sort=False):
        g = g.sort_values("votes", ascending=False)
        top, total, tie = g[g.mark.isin(["*", "!"])], g.votes.sum(), (g.mark == "?").any()
        if len(top) != (0 if tie else 1):
            raise SystemExit(f"{date} {county}{town}{fixed[date][key]}：當選人 {len(top)} 個")
        w = g.iloc[0] if tie else top.iloc[0]
        out.append({"date": date, "cyc": cyc, "county": county, "town": town, "tkey": town_key(county, town), "village": norm(fixed[date][key]).replace("売", "壳"), "party": None if tie else w.party,
                    "pct": round(w.votes / total * 100, 1) if total else None, "votes": int(total), "margin": int(g.votes.iloc[0] - g.votes.iloc[1]) if len(g) > 1 else None,
                    "cands": len(g), "female": int(w.female and not tie), "status": "tie" if tie else "win"})
    return pd.DataFrame(out)


def pack(df: pd.DataFrame) -> dict[str, dict]:
    cycles = sorted(df.cyc.unique())
    parties = df.party.value_counts().index.tolist()
    pidx = {p: i for i, p in enumerate(parties)}
    out = {}
    for county, c in df.groupby("county"):
        towns = {}
        for tk, t in c.groupby("tkey"):
            v = sorted(t.village.unique())
            at = {n: i for i, n in enumerate(v)}
            r = {}
            for cy, g in t.groupby("cyc"):
                line: list = [0] * len(v)
                for x in g.itertuples():
                    line[at[x.village]] = 1 if x.status == "tie" else [pidx[x.party], x.pct, x.cands, x.female, None if pd.isna(x.margin) else int(x.margin)]
                r[cy] = line
            towns[tk] = {"v": v, "r": r}
        out[county] = {"cycles": cycles, "parties": parties, "towns": towns}
    return out


def main() -> None:
    df = load()
    twice = df[df.duplicated(["cyc", "county", "tkey", "village"], keep=False)]
    if len(twice):
        raise SystemExit("同一個鄉鎮有同名村里：\n" + twice[["cyc", "county", "town", "village"]].to_string())
    df.to_csv(PROCESSED / "village_detail.csv", index=False, encoding="utf-8-sig")
    for county, x in pack(df).items():
        slices.dump(OUT / f"{slices.COUNTY_CODE[county]}.json", x)
    print(df.groupby("cyc").agg(villages=("village", "size"), counties=("county", "nunique"), tie=("status", lambda s: int((s == "tie").sum())), female=("female", "sum")).to_string())


if __name__ == "__main__":
    main()
