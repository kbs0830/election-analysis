"""社會經濟資料（村里）→ 每個鄉鎮市區一列 → data/processed/demographics.csv（縣市加總在 demographics_county.csv）

  pop            戶籍人口（112 年 12 月）
  age_median     年齡中位數；age65 65 歲以上占比（%）
  college        大專以上占 15 歲以上人口（%）：博士、碩士、大學、二專、五專後二年，含肄業（就學中也算肄業）
  income_median  綜合所得中位數（千元／納稅單位，112 年度）；用財政部檔案裡的鄉鎮「合計」列，不是村里中位數的平均
  indigenous     原住民身分占戶籍人口（%，112 年 12 月，平地＋山地）；young 20–39 歲占比（%）
  move           112 年全年淨遷入率（‰）：（遷入 − 遷出）／年底人口；同鄉鎮內搬家不算
"""
import csv
import re

import pandas as pd

from paths import PROCESSED, RAW
from prepare_town import town_key

D = RAW / "demographics"
COLLEGE = re.compile(r"^edu_(doctor|master|university|juniorcollege_2ys|juniorcollege_5ys_final2y)_(un)?graduated_[mf]$")


def split_area(area: str) -> tuple[str, str]:
    """「新北市板橋區」→（新北市, 板橋）。"""
    area = area.replace("臺", "台").replace("　", "").strip()
    return area[:3], town_key(area[:3], area[3:])


def weighted_median(ages: pd.Series) -> float:
    """單一年齡人口 → 年齡中位數（在該歲內線性內插）。"""
    half, before = ages.sum() / 2, 0
    for age, n in ages.items():
        if before + n >= half:
            return age + (half - before) / n
        before += n
    raise ValueError("沒有人口")


def read(name: str) -> list[dict]:
    with open(D / name, encoding="utf-8-sig", newline="") as f:
        return [{k.lstrip("\ufeff"): v for k, v in r.items()} for r in csv.DictReader(f)]


def main() -> None:
    age = read("age_11212.csv")
    a = pd.DataFrame([{**dict(zip(("county", "tkey"), split_area(r["區域別"]))), **{i: int(r[f"{i}歲{'以上' if i == 100 else ''}-男"]) + int(r[f"{i}歲{'以上' if i == 100 else ''}-女"]) for i in range(101)}} for r in age]).groupby(["county", "tkey"]).sum()
    edu = [r for r in read("education_112.csv") if r["edu_age_15up_total"].isdigit()]
    cols = [c for c in edu[0] if COLLEGE.match(c)]
    assert len(cols) == 20, cols
    e = pd.DataFrame([{**dict(zip(("county", "tkey"), split_area(r["site_id"]))), "n": int(r["edu_age_15up_total"]), "c": sum(int(r[c]) for c in cols)} for r in edu]).groupby(["county", "tkey"]).sum()
    inc = {split_area(r["縣市別"]): int(r["中位數"]) for r in read("income_112.csv") if r["村里"] == "合計"}
    out = pd.DataFrame({"pop": a.sum(axis=1), "age_median": a.apply(weighted_median, axis=1).round(2), "age65": (a[list(range(65, 101))].sum(axis=1) / a.sum(axis=1) * 100).round(2)})
    out["college"] = (e.c / e.n * 100).round(2)
    out["income_median"] = pd.Series(inc)
    out["young"] = (a[list(range(20, 40))].sum(axis=1) / a.sum(axis=1) * 100).round(2)
    if missing := [n for n in ("indigenous_11212.csv", *(f"move_112{m:02}.csv" for m in range(1, 13))) if not (D / n).exists()]:
        print(f"沒有 {missing[0]} 等 {len(missing)} 個檔，不算原住民占比與淨遷入率（先跑 fetch_demographics.py）")
    else:
        ind = [r for r in read("indigenous_11212.csv") if r["總計"].strip().isdigit()]
        native = [c for c in ind[0] if c.startswith("原住民人口數_")]
        assert len(native) == 4, native
        i = pd.DataFrame([{**dict(zip(("county", "tkey"), split_area(r["區域別"]))), "n": int(r["總計"]), "i": sum(int(r[c]) for c in native)} for r in ind]).groupby(["county", "tkey"]).sum()
        if not (i.n == a.sum(axis=1)).all():
            raise SystemExit("原住民檔的總人口跟單一年齡人口對不上")
        out["indigenous"] = (i.i / i.n * 100).round(2)
        mv = [r for m in range(1, 13) for r in read(f"move_112{m:02}.csv") if r["遷入人數_合計_男"].strip().isdigit()]
        net = pd.DataFrame([{**dict(zip(("county", "tkey"), split_area(r["區域別"]))), "d": sum(int(r[f"遷入人數_合計_{s}"]) - int(r[f"遷出人數_合計_{s}"]) for s in "男女")} for r in mv]).groupby(["county", "tkey"]).d.sum()
        out["move"] = (net / a.sum(axis=1) * 1000).round(2)
    votes = pd.read_csv(PROCESSED / "town_turnout.csv")
    want = {(r.county, r.tkey) for r in votes[(votes.dataset == "P") & (votes.date == "2024-01-13")].itertuples()}
    if set(out.index) != want:
        raise SystemExit(f"鄉鎮對不上：多 {set(out.index) - want}、少 {want - set(out.index)}")
    # 縣市：人口與學歷直接加總再算；所得沒有縣市的中位數（財政部的檔只到鄉鎮），不自己估
    ca, ce = a.groupby("county").sum(), e.groupby("county").sum()
    pd.DataFrame({"pop": ca.sum(axis=1), "age65": (ca[list(range(65, 101))].sum(axis=1) / ca.sum(axis=1) * 100).round(2), "college": (ce.c / ce.n * 100).round(2)}).reset_index().to_csv(PROCESSED / "demographics_county.csv", index=False, encoding="utf-8-sig")
    lost = out[out.isna().any(axis=1)]
    out.reset_index().to_csv(PROCESSED / "demographics.csv", index=False, encoding="utf-8-sig")
    print(f"{len(out)} 個鄉鎮市區，人口 {out['pop'].sum():,}；缺值：{lost.index.tolist()}")
    print(out.describe().round(1).loc[["min", "50%", "max"]].to_string())


if __name__ == "__main__":
    main()
