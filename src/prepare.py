"""把 2022、2026 縣市長／直轄市長資料合併成一張乾淨的 CSV（一列一位候選人，year 欄分年份）。"""
import json

import pandas as pd

from paths import PROCESSED, RAW

# 年份 → 中選會選舉資料庫的 C 層級檔（2026 由 fetch_official.py 抓，跟歷屆放在一起）
FILES = {
    2022: ["mayor_county_2022", "mayor_chiayi_redo_2022", "mayor_municipal_2022"],
    2026: ["history/C2_2026-11-28", "history/C1_2026-11-28"],
}
COLS = ["year", "area", "cand_no", "cand_name", "party_name", "votes", "pct", "is_winner"]


def normalize_area(name: str) -> str:
    """中選會用「臺」，地圖資料用「台」；統一成「台」。"""
    return name.replace("臺", "台")


def load(year: int) -> pd.DataFrame:
    rows = []
    for stem in FILES[year]:
        data = json.loads((RAW / f"{stem}.json").read_text(encoding="utf-8"))
        rows += next(iter(data.values()))  # 只有一個 key：全國
    df = pd.DataFrame(rows)
    df["year"] = year
    df["area"] = df["area_name"].map(normalize_area)
    df["is_winner"] = df["is_victor"].str.strip() == "*"
    df = df.rename(columns={"ticket_num": "votes", "ticket_percent": "pct"})
    return df[COLS]


def main() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    df = pd.concat([load(y) for y in FILES]).sort_values(["year", "area", "cand_no"]).reset_index(drop=True)
    for year, g in df.groupby("year"):
        w = g[g.is_winner]
        assert g.area.nunique() == 22 and len(w) == 22, f"{year} 應為 22 縣市各 1 位當選人"
        # 交叉檢查：標記的當選人必須是該縣市得票最多的人
        top = g.loc[g.groupby("area").votes.idxmax()]
        assert set(top.cand_name) == set(w.cand_name), f"{year} 當選標記與最高票不一致"
        print(f"== {year}：{len(g)} 位候選人 ==")
        print(w.party_name.value_counts().to_string())
    df.to_csv(PROCESSED / "mayor_all.csv", index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    main()
