"""圖表共用：跨平台中文字型、出處與授權聲明、依底色決定文字顏色。"""
import matplotlib.pyplot as plt
from matplotlib.colors import to_rgb

DARK, LIGHT = "#000000", "#ffffff"  # 純黑與白擇一，任何底色的對比都 ≥ 4.58（AA 要 4.5）
FONTS = ["Microsoft JhengHei", "PingFang TC", "Noto Sans CJK TC", "Noto Sans TC", "Source Han Sans TC", "sans-serif"]  # Windows、macOS、Linux
SOURCE = ("資料：中央選舉委員會 2024 選舉資料庫（含選舉區資料），2026 年資料取自 2026-12-23，非官方公告，結果以中選會公告為準。\n"
          "依政府資料開放授權條款第 1 版（OGDL）使用：https://data.gov.tw/license")


def setup() -> None:
    plt.rcParams["font.sans-serif"] = FONTS
    plt.rcParams["axes.unicode_minus"] = False


def luminance(color) -> float:
    """WCAG 2 相對亮度（0 黑～1 白）。"""
    r, g, b = ((c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4) for c in to_rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def text_on(fill) -> str:
    """這個底色上，深字和白字哪個對比高就用哪個。"""
    return max((DARK, LIGHT), key=lambda c: contrast(c, fill))
