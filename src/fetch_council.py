"""抓縣市議員、直轄市議員選舉：鄉鎮層級（D）各政黨候選人得票，以及選區層級（A）當選席次。

  python src/fetch_council.py                     全部屆次（已存在的檔跳過，可以中斷再跑）
  python src/fetch_council.py --date 2002-01-26   只抓一個投票日

資料：選舉資料庫靜態 JSON
  tickets/ELC/<T1 直轄市議員 | T2 縣市議員>/<legis>/<theme>/<D|A>/<prv>_<city>_00_000_0000.json
  legis：T1＝區域、T2＝平地原住民、T3＝山地原住民。
  鄉鎮得票只用區域議員（T1）：原住民議員是另一張選票、由原住民選民跨鄉鎮選出，不能併進鄉鎮的政黨得票；但席次（A 層級）三種都抓。
縣市代碼每屆不同，同一屆的區域、平地、山地原住民也各編各的（2002-01-26 的 01_002：區域是宜蘭縣、平地是桃園縣），
所以每一場都用自己的全國縣市層級概況檔（profiles C）取得代碼、名稱與官方當選人數，存成 data/raw/council/official_<T1|T2>_<日期>_<legis>.json。
prepare_council.py 用它對縣市，並核對席次。
"""
import argparse

from cec_rows import by_votes, rows_of
from fetch_official import ALL_TW, Polite
from paths import RAW

OUT = RAW / "council"


def theme_counties(web: Polite, subj: str, legis: str, theme: str, date: str) -> list[str]:
    """這一場選舉有哪些縣市代碼。"""
    f = OUT / f"official_{subj}_{date}_{legis}.json"
    web.save(f"data/profiles/ELC/{subj}/{legis}/{theme}/C/{ALL_TW}.json", f)
    if not f.exists():
        raise SystemExit(f"{subj} {date} {legis} 沒有全國縣市層級檔，無法得知縣市代碼")
    return [f"{r['prv_code']}_{r['city_code']}" for r in rows_of(f)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="只抓這個投票日（YYYY-MM-DD）")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    web = Polite(OUT / "fetch.jsonl", max_files=2000, max_bytes=200 * 1024 * 1024)  # 全部屆次從頭抓約千檔
    for subj in ("T1", "T2"):
        _, groups = web.json(f"list/ELC_{subj}.json")
        items = [t for g in groups for t in g["theme_items"] if t["has_data"] and a.date in (None, t["vote_date"])]
        for t in items:
            legis, theme, date = t["legislator_type_id"], t["theme_id"], t["vote_date"]
            codes = theme_counties(web, subj, legis, theme, date)
            cands = OUT / f"cands_{subj}_{date}_{legis}.json"  # 全國一檔：每位候選人的縣市、得票、當選註記（席次用這個）
            web.save(f"data/tickets/ELC/{subj}/{legis}/{theme}/C/{ALL_TW}.json", cands)
            if not cands.exists():
                raise SystemExit(f"{subj} {date} {legis}：清單說有資料，卻沒有全國候選人檔")
            for code in codes:
                redo = by_votes(date, legis, code)
                if redo or "1998" <= date < "2009":  # 當選註記不能用的、沒標婦女保障名額的：多抓選區層級的概況（各選區男女當選人數）
                    web.save(f"data/profiles/ELC/{subj}/{legis}/{theme}/A/{code}_00_000_0000.json", OUT / f"official_{subj}_{date}_{legis}_A_{code}.json")
                for lvl in ("A", "D") if legis == "T1" else ("A",) if redo else ():  # 原住民選區只算席次，平常不需要選區檔
                    dest = OUT / f"{subj}_{date}_{legis}" / f"{lvl}_{code}.json"
                    web.save(f"data/tickets/ELC/{subj}/{legis}/{theme}/{lvl}/{code}_00_000_0000.json", dest)
    print(f"完成：這次抓 {web.n} 個檔、{web.bytes:,} bytes")


if __name__ == "__main__":
    main()
