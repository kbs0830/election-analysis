"""屆次登記表：所有「跟哪一屆有關」的設定集中在這裡。新增一屆時只改這個檔（或 config/notes.json），其他程式不寫死年份。

分三類：
  1. 縣市長／議員／村里長（同一天選，四年一輪）：MAYOR_CYCLES，新增一輪（例：2030）加一列。
  2. 總統、立委、公投：不用登記。fetch_more／fetch_town／fetch_legislator／fetch_ref 都是從中選會的 list/*.json 自動找出所有
     「has_data」的屆次，build_site 用日期的年份當輪次鍵，所以中選會一公布資料，重新跑 `python src/update.py` 就會進來。
  3. 說明文字（例：2026 縣市長有三個縣市只是「登記的政黨欄改變」）：放 config/notes.json 的 nominal，不寫在程式裡。
"""
import json

from paths import ROOT

# (輪次鍵, 投票日)。同一輪的縣市長、議員、村里長共用；1998 的直轄市長與 1997 的縣市長是同一輪（鍵 "1997/98"）。
MAYOR_CYCLES: list[tuple[str, str]] = [
    ("1997/98", "1997-11-29"),
    ("2001/02", "2001-12-01"),
    ("2005/06", "2005-12-03"),
    ("2009/10", "2009-12-05"),
    ("2014", "2014-11-29"),
    ("2018", "2018-11-24"),
    ("2022", "2022-11-26"),
    ("2026", "2026-11-28"),
]
M_KEYS = [k for k, _ in MAYOR_CYCLES]
M_DATES = dict(MAYOR_CYCLES)
M_BASE = [int(k[:4]) for k in M_KEYS]  # 用年份最接近的一輪歸類（差 1 年以內）

NOTES = ROOT / "config" / "notes.json"


def m_cycle(date: str) -> str | None:
    """把日期歸到同一輪（1998 的直轄市長與 1997 的縣市長是同一輪）。1994 沒有對應輪次，不放進地圖。"""
    y = int(date[:4])
    near = min(M_BASE, key=lambda b: abs(b - y))
    return M_KEYS[M_BASE.index(near)] if abs(near - y) <= 1 else None


def nominal_notes() -> dict[str, dict[str, str]]:
    """{輪次鍵: {縣市: 說明}}：只是登記的政黨欄改變、不代表陣營真的翻轉的縣市。網站會用虛線框出來。"""
    if not NOTES.exists():
        return {}
    return json.loads(NOTES.read_text(encoding="utf-8")).get("nominal", {})
