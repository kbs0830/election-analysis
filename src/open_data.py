"""給程式與 AI 讀的說明檔，由 make_public.py 從資料目錄（site/catalog-data.js）和頁面自己的標題產生，不手寫第二份。

  croissant.json     MLCommons Croissant 1.0：每個 CSV 的網址、SHA-256、授權、欄位型別
  datapackage.json   Frictionless Data Package 2.0：同樣的內容，pandas、R 的工具可以直接讀
  llms.txt           網站有哪些頁、哪些資料、用的時候要注意什麼（en/llms.txt 是英文）
"""
import csv
import html
import re
from collections.abc import Callable
from pathlib import Path

LICENSE = "https://data.gov.tw/license"
KINDS = {"integer": "sc:Integer", "number": "sc:Float", "date": "sc:Date", "string": "sc:Text"}
CONTEXT = {
    "@language": "zh-Hant", "@vocab": "https://schema.org/", "citeAs": "cr:citeAs", "column": "cr:column", "conformsTo": "dct:conformsTo", "cr": "http://mlcommons.org/croissant/",
    "rai": "http://mlcommons.org/croissant/RAI/", "data": {"@id": "cr:data", "@type": "@json"}, "dataType": {"@id": "cr:dataType", "@type": "@vocab"}, "dct": "http://purl.org/dc/terms/",
    "examples": {"@id": "cr:examples", "@type": "@json"}, "extract": "cr:extract", "field": "cr:field", "fileProperty": "cr:fileProperty", "fileObject": "cr:fileObject", "fileSet": "cr:fileSet",
    "format": "cr:format", "includes": "cr:includes", "isLiveDataset": "cr:isLiveDataset", "jsonPath": "cr:jsonPath", "key": "cr:key", "md5": "cr:md5", "parentField": "cr:parentField", "path": "cr:path",
    "recordSet": "cr:recordSet", "references": "cr:references", "regex": "cr:regex", "repeated": "cr:repeated", "replace": "cr:replace", "sc": "https://schema.org/", "separator": "cr:separator",
    "source": "cr:source", "subField": "cr:subField", "transform": "cr:transform",
}
NAME, NAME_EN = "台灣選舉數據分析", "Taiwan election data"
ABOUT = "1994–2026 年台灣各項選舉與公投的鄉鎮市區資料，另有 2024 總統選舉的村里資料，整理自中央選舉委員會、內政部與財政部的公開資料。"
ABOUT_EN = "Results of Taiwan’s elections and referendums from 1994 to 2026 by township, plus the 2024 presidential election by village, compiled from open data of the Central Election Commission, the Ministry of the Interior and the Ministry of Finance."


def kind(values: list[str]) -> str:
    """一欄的型別：全部是整數、小數或日期才算，否則是文字。空白不看。"""
    v = [x for x in values if x]
    for name, pat in (("integer", r"-?\d+"), ("number", r"-?\d+(\.\d+)?"), ("date", r"\d{4}-\d\d-\d\d")):
        if v and all(re.fullmatch(pat, x) for x in v):
            return name
    return "string"


def kinds(f: Path) -> dict[str, str]:
    with f.open(encoding="utf-8-sig", newline="") as g:
        head, *rows = csv.reader(g)
    return {n: kind([r[i] for r in rows]) for i, n in enumerate(head)}


def stem(f: dict) -> str:
    return f["file"].split("/")[-1].removesuffix(".csv")


def both(text: str, en: Callable[[str], str]) -> str:
    return f"{text} / {en(text)}"


def croissant(c: dict, site: Path, en: Callable[[str], str]) -> dict:
    files, sets = [], []
    for f in c["files"]:
        types, name = kinds(site / f["file"]), stem(f)
        files.append({"@type": "cr:FileObject", "@id": f"{name}.csv", "name": f"{name}.csv", "description": both(f"{f['title']}，{f['years']}", lambda _, f=f: f"{en(f['title'])}, {f['years']}"),
                      "contentUrl": c["url"] + f["file"], "contentSize": f"{f['bytes']} B", "encodingFormat": "text/csv", "sha256": f["sha256"]})
        sets.append({"@type": "cr:RecordSet", "@id": name, "name": name, "description": both(f["title"], en),
                     "field": [{"@type": "cr:Field", "@id": f"{name}/{x['name']}", "name": x["name"], "description": f"{x['name']}：{x['description']} / {en(x['name'])}: {en(x['description'])}", "dataType": KINDS[types[x["name"]]],
                                "source": {"fileObject": {"@id": f"{name}.csv"}, "extract": {"column": x["name"]}}} for x in f["fields"]]})
    years = [int(y) for f in c["files"] for y in re.findall(r"\d{4}", f["years"])]
    return {"@context": CONTEXT, "@type": "sc:Dataset", "conformsTo": "http://mlcommons.org/croissant/1.0", "name": NAME, "alternateName": NAME_EN, "description": f"{ABOUT} / {ABOUT_EN}", "url": c["url"] + "catalog",
            "license": LICENSE, "creator": {"@type": "Person", "name": c["creator"], "url": "https://kbs0830.com"}, "inLanguage": ["zh-Hant", "en"], "temporalCoverage": f"{min(years)}/{max(years)}",
            "citeAs": f"{c['creator']}. {NAME}. {c['url']}", "distribution": files, "recordSet": sets}


def datapackage(c: dict, site: Path, en: Callable[[str], str]) -> dict:
    def resource(f: dict) -> dict:
        types = kinds(site / f["file"])
        return {"name": stem(f), "type": "table", "path": f["file"], "title": both(f["title"], en), "description": f"{f['years']}，{f['source']} / {f['years']}, {en(f['source'])}", "scheme": "file", "format": "csv", "mediatype": "text/csv", "encoding": "utf-8-sig",
                "bytes": f["bytes"], "hash": f"sha256:{f['sha256']}", "schema": {"fields": [{"name": x["name"], "type": types[x["name"]], "title": en(x["name"]), "description": both(x["description"], en)} for x in f["fields"]], "missingValues": [""]}}

    return {"$schema": "https://datapackage.org/profiles/2.0/datapackage.json", "name": "taiwan-election-data", "title": f"{NAME} / {NAME_EN}", "description": f"{ABOUT} / {ABOUT_EN}", "homepage": c["url"],
            "licenses": [{"name": "OGDL-Taiwan-1.0", "path": LICENSE, "title": "政府資料開放授權條款第 1 版 / Open Government Data License, version 1.0"}],
            "contributors": [{"title": c["creator"], "path": "https://kbs0830.com", "roles": ["creator"]}], "resources": [resource(f) for f in c["files"]]}


def llms(c: dict, pages: dict[str, str], where: dict[str, str], lang: str, en: Callable[[str], str]) -> str:
    """pages：檔名 → 這個語言的 HTML；where：檔名 → 網址路徑。標題與說明就用頁面分享時的那一份。"""
    zh, up = lang == "zh", c["url"] + ("" if lang == "zh" else "en/")
    meta = lambda h, k: html.unescape(re.search(rf'property="og:{k}" content="([^"]*)"', h)[1])  # noqa: E731
    notes = (["這是回顧過去選舉結果的分析，不是民調，也不是選舉預測。情境沙盤是假設性的試算，開票之夜是用 2024 年真實結果做的重播。",
              "標「推定」和「本站計算」的欄位是這個網站算的，不是官方資料；其他數字以中央選舉委員會公告為準。",
              "鄉鎮市區已換成現在的名稱，升格、合併前的對到現在的鄉鎮。",
              "鄉鎮、村里層級的關係不能直接推論到個人怎麼投票。",
              f"資料依政府資料開放授權條款第 1 版提供（{LICENSE}），使用時要註明原始機關。程式碼是 MIT 授權。"] if zh else
             ["This site analyses past results. It is not a poll or a forecast. The scenario page is a what-if calculation, and the election-night page replays the real 2024 results.",
              "Columns marked as inferred or computed by this site are not official data. For everything else, the Central Election Commission’s announcements are authoritative.",
              "Townships use their current names; results from before mergers and upgrades are matched to today’s townships.",
              "Patterns across townships or villages do not show how individuals voted.",
              f"The data is available under Taiwan’s Open Government Data License, version 1.0 ({LICENSE}); credit the original agencies. The code is under the MIT license."])
    colon, bar = ("：", "，") if zh else (": ", ", ")
    files = [f"- [{f['title'] if zh else en(f['title'])}]({c['url']}{f['file']}){colon}{f['years']}{bar}{f['rows']:,} {'列' if zh else 'rows'}" for f in c["files"]]
    out = [f"# {NAME if zh else NAME_EN}", "", f"> {ABOUT if zh else ABOUT_EN}", "", *(f"- {n}" for n in notes), "", f"## {'頁面' if zh else 'Pages'}", "",
           *(f"- [{meta(pages[n], 'title')}]({up}{path}){colon}{meta(pages[n], 'description')}" for n, path in where.items()), "", f"## {'資料（CSV，UTF-8 含 BOM，欄名是中文）' if zh else 'Data (CSV, UTF-8 with BOM, column names in Chinese)'}", "",
           f"- [croissant.json]({c['url']}croissant.json){colon}{'欄位型別、說明與 SHA-256（MLCommons Croissant）' if zh else 'column types, descriptions in both languages and SHA-256 (MLCommons Croissant)'}",
           f"- [datapackage.json]({c['url']}datapackage.json){colon}{'同樣的內容（Frictionless Data Package）' if zh else 'the same information (Frictionless Data Package)'}", *files, ""]
    return "\n".join(out)
