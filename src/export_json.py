"""把 site/data/*.js（window.X=…;）轉成純 JSON，給 kbs0830 的 React 版地圖用（public/election/*.json）。

輸出到 dist/election/：
  geo-county.json   {vb, county}                 全台縣市界（首屏需要）
  geo-town.json     {town}                       各縣市的鄉鎮界（按「看鄉鎮」才載入）
  m.json p.json     縣市長、總統：{parties, cycles, dates, nat, town, tname}
  l.json c.json v.json  立委、議員、村里長：同上
  ref.json          公投：{cases, nat, town, tname}
  meta.json         {generated, files}（資料版本與大小，頁尾顯示用）

用法：python src/export_json.py   （先跑 build_site.py）
"""
import json
from datetime import date

from paths import ROOT

SRC = ROOT / "site" / "data"
OUT = ROOT / "dist" / "election"


def read_js(name: str, var: str) -> dict:
    s = (SRC / name).read_text(encoding="utf-8")
    assert s.startswith(f"window.{var}=") and s.endswith(";"), name
    return json.loads(s[len(f"window.{var}="):-1])


def write(name: str, obj: dict) -> None:
    (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    geo = read_js("geo.js", "GEO")
    write("geo-county.json", {"vb": geo["vb"], "county": geo["county"]})
    write("geo-town.json", {"town": geo["town"]})
    d = read_js("data.js", "DATA")
    for key, name in (("M", "m.json"), ("P", "p.json")):
        write(name, {"parties": d["P_"], **d[key]})
    notes = json.loads((ROOT / "config" / "notes.json").read_text(encoding="utf-8"))
    write("nominal.json", d["nominal"])
    for js, var, name in (("legislator.js", "LEGIS", "l.json"), ("council.js", "COUNCIL", "c.json"), ("village.js", "VILLAGE", "v.json")):
        x = read_js(js, var)
        x["parties"] = x.pop("P")
        write(name, x)
    write("ref.json", read_js("ref.js", "REF"))
    files = {f.name: f.stat().st_size for f in sorted(OUT.glob("*.json")) if f.name != "meta.json"}
    # 每個資料集的第一年、最後一年與屆數：網站頁面的說明文字（「1996–2028」）從這裡讀，不手寫
    info = {}
    for key, name in (("M", "m"), ("P", "p"), ("L", "l"), ("C", "c"), ("V", "v")):
        x = json.loads((OUT / f"{name}.json").read_text(encoding="utf-8"))
        ds = sorted(x["dates"].values())
        info[key] = {"n": len(ds), "first": int(ds[0][:4]), "last": int(ds[-1][:4])}
    refs = json.loads((OUT / "ref.json").read_text(encoding="utf-8"))["cases"]
    info["R"] = {"n": len(refs), "first": int(min(c["date"] for c in refs)[:4]), "last": int(max(c["date"] for c in refs)[:4])}
    write("meta.json", {"generated": date.today().isoformat(), "files": files, "datasets": info, "caveats": notes.get("caveats", [])})
    for n, size in files.items():
        print(f"{n:16s} {size / 1024:7.0f} KB")


if __name__ == "__main__":
    main()
