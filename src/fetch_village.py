"""抓村里長選舉：歷屆（2010–2022，選舉資料庫）＋ 2026（計票網站，一個村里一頁）。

歷屆：tickets/ELC/V0/00/<theme>/L/<prv>_<city>_00_000_0000.json（一個縣市一個檔，含全部村里的候選人與當選標記）
      profiles/ELC/V0/00/<theme>/D/<prv>_<city>_00_000_0000.json（各鄉鎮：村里數、候選人數、女性當選數、選舉人數、投票數）
2026：TV/<縣市代碼 5><00><鄉鎮 dept 3><村里 li 4>000.html，村里清單來自網站樹狀定義（data/raw/cec2026_tree.json）。
      解析成精簡 jsonl（每村里一列），不存 7,800 份 HTML。
"""
import io
import json
import re
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

from paths import RAW

DB = "https://db.cec.gov.tw/static/elections"
OUT = RAW / "village"


def codes() -> list[str]:
    s = {"01_000", "02_000"}
    for f in (RAW / "town").glob("*/tickets_*.json"):
        s.add("_".join(f.stem.split("_")[1:3]))
    return sorted(s)


def fetch_hist_one(job: tuple) -> str:
    kind, lvl, theme, date, code = job
    dest = OUT / f"hist_{date}" / f"{kind}_{code}.json"
    if dest.exists():
        return "skip"
    r = requests.get(f"{DB}/data/{kind}/ELC/V0/00/{theme}/{lvl}/{code}_00_000_0000.json", timeout=90)
    if r.status_code == 404:
        return "404"
    r.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(r.content)
    return "ok"


def hist() -> None:
    cs = codes()
    jobs = []
    for t in requests.get(f"{DB}/list/ELC_V0.json", timeout=30).json()[0]["theme_items"]:
        if t["has_data"]:
            for c in cs:
                jobs.append(("tickets", "L", t["theme_id"], t["vote_date"], c))
                jobs.append(("profiles", "D", t["theme_id"], t["vote_date"], c))
    with ThreadPoolExecutor(8) as ex:
        stats = list(ex.map(fetch_hist_one, jobs))
    print("歷屆：", len(jobs), {s: stats.count(s) for s in set(stats)})


def villages_2026() -> list[dict]:
    t = json.loads((RAW / "cec2026_tree.json").read_text(encoding="utf-8"))
    out = []
    for k in t["_AREAROOT"]["next"]:
        county = t[k]
        c = county["serial"]["c"]
        for tk in county["next"]:
            town = t[tk]
            for vk in town[4]:
                v = t[vk]
                out.append({"county": county["zh"], "c": c, "town": town[2], "dept": town[1], "village": v[2], "li": v[1] + "0"})
    return out


def parse_2026(job: dict) -> dict:
    url = f"https://vote.cec.gov.tw/2026-local/zh-TW/TV/{job['c']}00{job['dept']}{job['li']}000.html"
    for _ in range(3):
        try:
            r = requests.get(url, timeout=60)
            if r.status_code == 200:
                break
        except requests.RequestException:
            pass
    else:
        return {**job, "error": f"fetch {url}"}
    r.encoding = "utf-8"
    h = r.text.replace("&nbsp;", " ")
    title = re.findall(r"<b>([^<]*)</b>", h)[0]
    if job["village"] not in title or job["town"] not in title:
        return {**job, "error": f"title {title} {url}"}
    done, total = re.search(r"已送投票所數/總投票所數:\s*(\d+)/(\d+)", h).groups()
    tb = pd.read_html(io.StringIO(h))[0].rename(columns={"註記": "mark", "姓名": "name", "性別": "sex", "得票數": "votes", "得票率%": "pct", "推薦之政黨": "party"})
    w = tb[tb.mark == "◎"]
    return {**job, "n_cand": len(tb), "total_votes": int(tb.votes.sum()), "done": int(done), "stations": int(total),
            "winners": [{"name": r.name, "sex": r.sex, "party": r.party, "votes": int(r.votes), "pct": float(r.pct)} for r in w.itertuples()]}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    hist()
    vs = villages_2026()
    print("2026 村里：", len(vs))
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(parse_2026, vs))
    err = [r for r in res if "error" in r]
    print("錯誤：", len(err))
    for e in err[:10]:
        print(" ", e["error"])
    (OUT / "2026.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
