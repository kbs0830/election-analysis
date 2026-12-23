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


# 議員：當選註記不能用、改由「選區當選人數＋得票高低」還原的場次。(投票日, 選舉別) → 縣市代碼（None＝全部縣市）
#   2005-12-03 平地／山地原住民：註記大量標錯人（桃園縣平地 2 人參選、官方 2 人當選，註記 0 人）
#   2005-12-03 區域 嘉義縣：註記 34、官方 36；2002-01-26 區域 金門縣：註記 17、官方 18
BY_VOTES = {("2005-12-03", "T2"): None, ("2005-12-03", "T3"): None, ("2005-12-03", "T1"): {"10_010"}, ("2002-01-26", "T1"): {"01_022"}}


def by_votes(date: str, legis: str, code: str) -> bool:
    codes = BY_VOTES.get((date, legis), set())
    return codes is None or code in codes


def top_by_district(cands: list[dict], districts: list[dict]) -> list[dict]:
    """每個選區取得票最高的 N 位（N＝官方概況檔的當選人數）。男女當選人數要跟官方一致，不一致代表有婦女保障名額，不能只看得票。

    有些檔案同一位候選人、同一個選區會重複出現（多一列鄉鎮小計），各取最大的那一列。
    """
    best: dict = {}
    for r in cands:
        if r["cand_id"] not in best or r["ticket_num"] > best[r["cand_id"]]["ticket_num"]:
            best[r["cand_id"]] = r
    want: dict = {}
    for d in districts:
        if d["area_code"] not in want or d["elected_num"] > want[d["area_code"]]["elected_num"]:
            want[d["area_code"]] = d
    out = []
    for area, d in sorted(want.items()):
        c = sorted((r for r in best.values() if r["area_code"] == area), key=lambda r: -r["ticket_num"])
        if not c:  # 得票檔沒有這個選區的候選人：不知道政黨，不列入（席次總數由呼叫端核對）
            continue
        top, rest = c[: d["elected_num"]], c[d["elected_num"] :]
        for _ in range(d["elected_female_num"] - sum(r["cand_sex"] == "2" for r in top)):  # 婦女保障名額：換掉得票最低的男性
            woman = next((r for r in rest if r["cand_sex"] == "2"), None)
            man = next((r for r in reversed(top) if r["cand_sex"] != "2"), None)
            if woman and man:
                rest.remove(woman)
                top[top.index(man)] = woman
        if len(top) != d["elected_num"] or sum(r["cand_sex"] == "2" for r in top) != d["elected_female_num"]:
            raise SystemExit(f"選區 {area} {d['area_name']}：由得票還原的當選人跟官方男女當選人數不一致")
        out += top
    return out
