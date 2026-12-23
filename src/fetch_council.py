"""抓縣市議員、直轄市議員選舉：鄉鎮層級（D）各政黨候選人得票，以及選區層級（A）當選席次。

  python src/fetch_council.py                     全部屆次（已存在的檔跳過，可以中斷再跑）
  python src/fetch_council.py --date 2002-01-26   只抓一個投票日

資料：選舉資料庫靜態 JSON
  tickets/ELC/<T1 直轄市議員 | T2 縣市議員>/<legis>/<theme>/<D|A>/<prv>_<city>_00_000_0000.json
  legis：T1＝區域、T2＝平地原住民、T3＝山地原住民。
  鄉鎮得票只用區域議員（T1）：原住民議員是另一張選票、由原住民選民跨鄉鎮選出，不能併進鄉鎮的政黨得票；但席次（A 層級）三種都抓。
縣市代碼每屆不同（2002 年縣市議員是 01_001～01_023，2005 年是 10_xxx），所以用該屆自己的全國縣市層級檔（C）取得代碼與名稱，
存成 data/raw/council/names_<T1|T2>_<日期>.json（prepare_council.py 也用它）。拿別屆的代碼去試會全部 404、整屆靜靜消失。
"""
import argparse
import json

from fetch_official import ALL_TW, Polite
from paths import RAW

OUT = RAW / "council"


def theme_counties(web: Polite, subj: str, theme: str, date: str) -> dict[str, str]:
    """這一屆的縣市代碼 → 縣市名。"""
    f = OUT / f"names_{subj}_{date}.json"
    if not f.exists():
        got = web.json(f"data/tickets/ELC/{subj}/T1/{theme}/C/{ALL_TW}.json")
        if got is None:
            raise SystemExit(f"{subj} {date} 沒有全國縣市層級檔，無法得知縣市代碼")
        names = {f"{r['prv_code']}_{r['city_code']}": r["area_name"] for rows in got[1].values() for r in rows}
        f.write_text(json.dumps(names, ensure_ascii=False, indent=1), encoding="utf-8")
    return json.loads(f.read_text(encoding="utf-8"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="只抓這個投票日（YYYY-MM-DD）")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    web = Polite(OUT / "fetch.jsonl", max_files=2000, max_bytes=200 * 1024 * 1024)  # 全部屆次從頭抓約千檔
    for subj in ("T1", "T2"):
        _, groups = web.json(f"list/ELC_{subj}.json")
        items = [t for g in groups for t in g["theme_items"] if t["has_data"] and a.date in (None, t["vote_date"])]
        area = {t["vote_date"]: t["theme_id"] for t in items if t["legislator_type_id"] == "T1"}
        for t in items:
            legis, theme, date = t["legislator_type_id"], t["theme_id"], t["vote_date"]
            got = 0
            for code in theme_counties(web, subj, area[date], date):
                for lvl in ("A", "D") if legis == "T1" else ("A",):  # 沒有原住民選區的縣市會回 404，略過
                    dest = OUT / f"{subj}_{date}_{legis}" / f"{lvl}_{code}.json"
                    web.save(f"data/tickets/ELC/{subj}/{legis}/{theme}/{lvl}/{code}_00_000_0000.json", dest)
                    got += dest.exists()
            if not got:
                raise SystemExit(f"{subj} {date} {legis}：清單說有資料，卻一個檔都沒抓到")
    print(f"完成：這次抓 {web.n} 個檔、{web.bytes:,} bytes")


if __name__ == "__main__":
    main()
