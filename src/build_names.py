"""英文版的名稱對照 → i18n/names.json。縣市、鄉鎮、村里用內政部界圖裡的官方英文，其餘（政黨、總統候選人、公投題目、欄位）寫在 i18n/terms.json。

用法：python src/build_names.py（要有 data/raw 的兩份界圖；names.json 有進 git，平常不用重跑）
"""
import json
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import shp
from paths import RAW, ROOT

OUT, TERMS = ROOT / "i18n" / "names.json", ROOT / "i18n" / "terms.json"


def records(path: Path, layer: str) -> list[dict[str, str]]:
    with zipfile.ZipFile(path) as z:
        return shp._records(z.read(next(n for n in z.namelist() if n.startswith(layer) and n.endswith(".dbf"))))


def tai(s: str) -> str:
    """內政部把罕用字寫成 [磘]，瑞芳的「濓」寫成「濂」；選舉資料不是。"""
    return re.sub(r"[\[\]]", "", s).replace("臺", "台").replace("濂新", "濓新").replace("濂洞", "濓洞")


def main() -> None:
    terms = json.loads(TERMS.read_text(encoding="utf-8"))
    towns = {tai(r["TOWNNAME"]): r["TOWNENG"] for r in records(RAW / "moi_town_1140318.zip", "TOWN_MOI")}
    count: dict[str, Counter] = defaultdict(Counter)
    for r in records(next((RAW / "village_geo").glob("village_*.zip")), "VILLAGE_NLSC"):
        if r["VILLENG"]:
            count[tai(r["VILLNAME"])][re.sub(r"\s*Vil\.$", "", r["VILLENG"])] += 1
    # 同名的里拼法偶爾不同（全台 9 個名字），用最多里採用的那一種
    villages = {k: c.most_common(1)[0][0] for k, c in sorted(count.items())} | terms["villages"]
    used = set(re.findall(r"[\u3400-\u9fff\ue000-\uf8ff]{1,7}[村里]", (ROOT / "site" / "village" / "names.js").read_text(encoding="utf-8")))
    lost = sorted(n for n in used - set(villages) if n not in {t[:-1] for t in towns} and n[:-1] + "里" not in villages)
    words = {k: v for part in ("people", "parties", "words", "topics", "catalog") for k, v in terms[part].items()}
    OUT.write_text(json.dumps({"county": terms["places"], "town": dict(sorted(towns.items())), "village": villages, "word": words}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(OUT.name, len(towns), "個鄉鎮名，", len(villages), "個里名，", len(words), "個詞；查不到英文的里名：", lost)


if __name__ == "__main__":
    main()
