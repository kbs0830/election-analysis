"""把 2022 縣市長／直轄市長三份 JSON 合併成一張乾淨的 CSV（一列一位候選人）。"""
import json

import pandas as pd

from paths import PROCESSED, RAW

FILES = ["mayor_county_2022", "mayor_chiayi_redo_2022", "mayor_municipal_2022"]


def normalize_area(name: str) -> str:
    """中選會用「臺」，地圖資料用「台」；統一成「台」。"""
    return name.replace("臺", "台")


def load() -> pd.DataFrame:
    rows = []
    for stem in FILES:
        data = json.loads((RAW / f"{stem}.json").read_text(encoding="utf-8"))
        rows += next(iter(data.values()))  # 只有一個 key：全國
    df = pd.DataFrame(rows)
    df["area"] = df["area_name"].map(normalize_area)
    df["is_winner"] = df["is_victor"].str.strip() == "*"
    out = df[["area", "cand_no", "cand_name", "party_name", "ticket_num", "ticket_percent", "is_winner"]]
    return out.rename(columns={"ticket_num": "votes", "ticket_percent": "pct"}).sort_values(["area", "cand_no"])


def main() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    df = load()
    df.to_csv(PROCESSED / "mayor_2022.csv", index=False, encoding="utf-8-sig")
    w = df[df.is_winner]
    print(f"{df.area.nunique()} 縣市、{len(df)} 位候選人")
    print(w.party_name.value_counts().to_string())
    assert df.area.nunique() == 22 and len(w) == 22, "應為 22 縣市各 1 位當選人"


if __name__ == "__main__":
    main()
