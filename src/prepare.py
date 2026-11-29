"""把 2022、2026 縣市長／直轄市長資料合併成一張乾淨的 CSV（一列一位候選人，year 欄分年份）。"""
import io
import json
import re

import pandas as pd

from fetch_cec2026 import AREAS
from paths import PROCESSED, RAW

FILES_2022 = ["mayor_county_2022", "mayor_chiayi_redo_2022", "mayor_municipal_2022"]
COLS = ["year", "area", "cand_no", "cand_name", "party_name", "votes", "pct", "is_winner"]


def normalize_area(name: str) -> str:
    """中選會用「臺」，地圖資料用「台」；統一成「台」。"""
    return name.replace("臺", "台")


def load_2022() -> pd.DataFrame:
    rows = []
    for stem in FILES_2022:
        data = json.loads((RAW / f"{stem}.json").read_text(encoding="utf-8"))
        rows += next(iter(data.values()))  # 只有一個 key：全國
    df = pd.DataFrame(rows)
    df["year"] = 2022
    df["area"] = df["area_name"].map(normalize_area)
    df["is_winner"] = df["is_victor"].str.strip() == "*"
    df = df.rename(columns={"ticket_num": "votes", "ticket_percent": "pct"})
    return df[COLS]


def load_2026() -> pd.DataFrame:
    frames = []
    for code, name in AREAS.items():
        html = (RAW / "cec2026" / f"TC_{code}.html").read_text(encoding="utf-8")
        done, total = re.search(r"已送投票所數/總投票所數: (\d+)/(\d+)", html).groups()
        assert done == total, f"{name} 還沒開完票 {done}/{total}"
        t = pd.read_html(io.StringIO(html))[0]
        t = t.rename(columns={"號次": "cand_no", "姓名": "cand_name", "得票數": "votes", "得票率%": "pct", "推薦之政黨": "party_name"})
        t["is_winner"] = t["註記"].eq("◎")
        t["year"] = 2026
        t["area"] = normalize_area(name)
        frames.append(t[COLS])
    return pd.concat(frames)


def main() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    df = pd.concat([load_2022(), load_2026()]).sort_values(["year", "area", "cand_no"]).reset_index(drop=True)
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
