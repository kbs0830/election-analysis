"""README 用的截圖 → docs/assets/<頁>-<light|dark>.jpg。從 site/ 直接開，不需要網路。
用法：python src/shots.py（要先裝 requirements-e2e；E2E_CHANNEL=chrome 用本機的 Chrome）"""
import os

from playwright.sync_api import sync_playwright

from paths import ROOT

OUT = ROOT / "docs" / "assets"
SHOTS = {"map": ("index.html#ds=P&y=2024&c=*", "document.querySelectorAll('#svg path').length===368"),
         "cliffs": ("cliffs.html", "document.querySelectorAll('#map .cut').length===200"),
         "needle": ("needle.html#k=5", "!!RUN&&RUN.done")}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as w:
        b = w.chromium.launch(channel=os.environ.get("E2E_CHANNEL") or None)
        for theme in ("light", "dark"):
            for name, (url, ready) in SHOTS.items():
                p = b.new_page(viewport={"width": 1280, "height": 860}, color_scheme=theme, reduced_motion="reduce")
                p.goto((ROOT / "site").as_uri() + "/" + url)
                p.wait_for_function(ready)
                p.wait_for_timeout(500)
                f = OUT / f"{name}-{theme}.jpg"
                p.screenshot(path=f, type="jpeg", quality=80)
                print(f.name, f.stat().st_size // 1024, "KB")
                p.close()
        b.close()


if __name__ == "__main__":
    main()
