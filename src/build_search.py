"""全站搜尋的資料 → site/search-data.js：22 縣市、368 鄉鎮市區（中文與官方英文），每一頁的關鍵詞。

頁面的名稱直接讀導覽列，這裡只補「大家會怎麼找」的詞。新增頁面要在 WORDS 加一行（tests/test_search.py 會檢查）。
用法：python src/build_search.py（讀 i18n/names.json 與 site/profile-data.js）
"""
import json
import re

from paths import ROOT

OUT = ROOT / "site" / "search-data.js"
WORDS = {
    "index": "首頁 地圖 縣市長 總統 立委 議員 公投 政黨版圖 投票率 home map mayor president legislator council turnout",
    "village": "里長 村里長 里 鄰里 village chief borough",
    "stations": "投開票所 無效票 廢票 票匭 末位數 polling station invalid ballots",
    "cliffs": "斷崖 邊界 交界 相鄰 重新分區 border neighbours cliff",
    "causal": "鐵路 高鐵 輕軌 捷運 車站 通車 軌道 因果 rail metro mrt lrt hsr station",
    "profile": "鄉鎮檔案 列印 履歷 A4 pdf 收入 學歷 年齡 profile report print",
    "history": "走勢 歷年 趨勢 三十年 轉向 變化 history trend",
    "twins": "雙胞胎 相似 最像 similar twin",
    "local-power": "議員 里長 婦女保障 保障名額 配票 無黨籍 地方派系 council women quota ward chief",
    "turf": "地盤 票倉 樁腳 集中 friends neighbours concentration stronghold",
    "personal-vote": "個人票 分裂投票 分裂 選人不選黨 現任 split ticket incumbent personal vote",
    "bellwether": "章魚哥 風向 指標 準確 搖擺 bellwether swing",
    "flow": "票源 流向 流動 選民移轉 棄保 投票率 民眾黨 vote flow transfer tactical voting",
    "model": "社經 收入 教育 原住民 迴歸 統計 模型 人口條件 income education regression model",
    "seats": "席次 比例代表 並立 聯立 門檻 選制 不分區 seats proportional mmp threshold",
    "redraw": "重劃 選區劃分 傑利蠑螈 切選區 gerrymander gerrymandering redistricting districts",
    "scenario": "沙盤 模擬 過半 情境 預測 simulator scenario majority",
    "needle": "開票 重播 指針 即時 開票之夜 election night needle count",
    "drift": "席次重分配 應選名額 人口 票票不等值 73席 apportionment population seats",
    "careers": "職涯 升遷 換跑道 換黨 跳槽 退黨 連任 新人 議員選立委 立委選市長 career party switch incumbent turnover",
    "third-party": "小黨 第三勢力 門檻 5% 浪費票 死票 政黨票 補助款 母雞帶小雞 時代力量 民眾黨 親民黨 台聯 新黨 綠黨 基進 歐巴桑聯盟 threshold wasted vote small party",
    "sntv-game": "提名 配票 賽局 均衡 納許 議員 複數選區 杜瓦傑 過度提名 分票 nash equilibrium sntv nomination council game",
    "gender": "女性 女人 婦女 保障名額 性別 女議員 女立委 女里長 女市長 women gender quota female glass cliff",
    "turnout": "投票率 廢票 無效票 領票 同日 公投 返鄉 動員 turnout ballots invalid spoiled roll-off",
    "runoff": "兩輪 決選 過半 第二輪 棄保 三腳督 排序 複選制 runoff majority two-round ranked irv",
    "referendum": "公投 同婚 同性婚姻 核四 萊豬 三接 修憲 18歲 反核食 referendum same-sex marriage nuclear",
    "catalog": "資料 下載 CSV JSON 開放資料 引用 欄位 授權 data download open data dataset",
    "theme": "深色 淺色 黑色 夜間 亮度 dark light night mode",
    "cvd": "色盲 色弱 紅綠 網紋 colour color blind",
    "lang": "英文 中文 語言 English Chinese language",
}


def data() -> dict:
    n = json.loads((ROOT / "i18n" / "names.json").read_text(encoding="utf-8"))
    towns = json.loads(re.sub(r"^window\.PROFILE=|;\s*$", "", (ROOT / "site" / "profile-data.js").read_text(encoding="utf-8")))["towns"]
    out = {}
    for t in towns:
        county, key = t["k"].split("/")
        out.setdefault(county, []).append([key, t["n"], n["town"][t["n"]]])
    order = [c for c in n["county"] if c in out]
    if len(order) != 22 or len(out) != 22 or sum(map(len, out.values())) != 368:
        raise SystemExit("要有 22 縣市、368 個鄉鎮市區")
    return {"places": [[c, n["county"][c], sorted(out[c])] for c in order], "words": WORDS}


def main() -> None:
    OUT.write_text("window.FIND=" + json.dumps(data(), ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8", newline="\n")
    print(OUT.name, OUT.stat().st_size, "位元組")


if __name__ == "__main__":
    main()
