"""（已停用，2026-12-23 起改用 fetch_official.py；只留著對照開票夜快照）
（開票夜用，已不在 update.py 的流程裡：正式資料由 fetch_official.py 抓。2030 若又先出現在計票網站，照這支改。）
從中選會「115年選舉計票資訊查詢網站」抓 2026 縣市長／直轄市長得票明細（每縣市一個 HTML 表格）。"""
import requests

from paths import RAW

BASE = "https://vote.cec.gov.tw/2026-local/zh-TW/TC"  # TC = 縣市長／直轄市長 候選人得票數
# 中選會地區代碼（檔名 = 代碼 + 12 個 0）
AREAS = {
    "63000": "臺北市", "65000": "新北市", "68000": "桃園市", "66000": "臺中市", "67000": "臺南市", "64000": "高雄市",
    "10004": "新竹縣", "10005": "苗栗縣", "10007": "彰化縣", "10008": "南投縣", "10009": "雲林縣", "10010": "嘉義縣",
    "10013": "屏東縣", "10002": "宜蘭縣", "10015": "花蓮縣", "10014": "臺東縣", "10016": "澎湖縣", "09020": "金門縣",
    "09007": "連江縣", "10017": "基隆市", "10018": "新竹市", "10020": "嘉義市",
}
OUT = RAW / "cec2026"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for code, name in AREAS.items():
        r = requests.get(f"{BASE}/{code}000000000000.html", timeout=30)
        r.raise_for_status()
        r.encoding = "utf-8"
        assert name in r.text, f"{code} 不是 {name}"
        (OUT / f"TC_{code}.html").write_text(r.text, encoding="utf-8")
        print("OK", name)


if __name__ == "__main__":
    main()
