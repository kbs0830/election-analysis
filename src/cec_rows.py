"""中選會 A 層級（選區）檔的共用讀法，議員與立委都用。

有幾個檔（2005 議員、2004 立委的雲林縣與台東縣）混進一個鄉鎮，每位候選人出現兩次「選舉區」列：
得票較大的是整個選區的合計，較小的是那個鄉鎮自己的票；而 D 層級（鄉鎮）檔剛好漏掉同一個鄉鎮。
"""
import json


def rows_of(path) -> list[dict]:
    return [r for rs in json.loads(path.read_text(encoding="utf-8")).values() for r in rs]


def district_rows(ra: list[dict]) -> list[dict]:
    """每位候選人一列（選區合計）。直接加總全部「選舉區」列會把混進來的鄉鎮多算一次。"""
    best: dict = {}
    for r in [r for r in ra if "選舉區" in r["area_name"]] or ra:
        c = r["cand_id"]
        if c not in best or r["ticket_num"] > best[c]["ticket_num"]:
            best[c] = r
    return list(best.values())


def missing_town(ra: list[dict], rd: list[dict]) -> list[dict]:
    """還原 D 檔漏掉、但混在 A 檔裡的那個鄉鎮。每位候選人都要符合「選區合計－該鄉鎮＝D 檔其他鄉鎮合計」，有一位不符就不還原（回空清單）。"""
    names = {r["area_name"] for r in ra if "選舉區" not in r["area_name"]} - {r["area_name"] for r in rd}
    if len(names) != 1:
        return []
    town = names.pop()
    rest: dict = {}
    for r in rd:
        rest[r["cand_id"]] = rest.get(r["cand_id"], 0) + r["ticket_num"]
    out = []
    for c in sorted({r["cand_id"] for r in ra if r["area_name"] == town}):
        parts = sorted((r for r in ra if r["cand_id"] == c and "選舉區" in r["area_name"]), key=lambda r: r["ticket_num"])
        if len(parts) != 2 or parts[1]["ticket_num"] - parts[0]["ticket_num"] != rest.get(c, 0):
            return []
        out.append({**parts[0], "area_name": town})
    return out
