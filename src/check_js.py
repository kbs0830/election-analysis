"""網頁裡的 JavaScript 用 TypeScript 檢查型別（只檢查、不轉檔）。有錯就 exit 1。

每一頁把 <script> 裡的程式抽出來，其他行留空白，所以報錯的行號就是 .html 的行號；theme.js、export.js 跟首頁一起檢查。
需要 Node；TypeScript 由 npx 依下面的版本下載。用法：python src/check_js.py
"""
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from paths import ROOT

SITE = ROOT / "site"
TSC = "typescript@5.9.3"
PAGES = ["template", "twins", "seats", "village", "bellwether", "flow", "history", "model", "redraw", "referendum", "profile", "catalog", "local-power", "stations", "scenario", "needle", "cliffs", "causal", "personal-vote", "turf", "drift", "runoff", "turnout", "gender", "careers", "third-party", "sntv-game"]  # index.html 跟 template.html 相同
OPTIONS = ["--noEmit", "--allowJs", "--checkJs", "--skipLibCheck", "--strict", "false", "--noFallthroughCasesInSwitch", "--target", "es2023", "--lib", "es2023,dom,dom.iterable"]


def script_only(html: str) -> str:
    """只留沒有 src 的 <script> 內容，行號不變。"""
    out, at = [], 0
    for m in re.finditer(r"<script>(.*?)</script>", html, re.S):
        out += ["\n" * html.count("\n", at, m.start(1)), m[1], ";"]
        at = m.end(1)
    return "".join(out)


def check(page: str, folder: Path) -> list[str]:
    js = folder / f"{page}.js"
    js.write_text(script_only((SITE / f"{page}.html").read_text(encoding="utf-8")), encoding="utf-8")
    files = [ROOT / "types" / "site.d.ts", SITE / "theme.js", js, *([SITE / "export.js", SITE / "search.js"] if page == "template" else [])]
    r = subprocess.run([shutil.which("npx") or "npx", "--yes", "-p", TSC, "tsc", *OPTIONS, *map(str, files)], capture_output=True, text=True, encoding="utf-8", cwd=folder)
    lines = [x for x in r.stdout.splitlines() if "error TS" in x]
    if r.returncode and not lines:
        raise SystemExit(f"{page}：TypeScript 沒有跑起來\n{r.stdout[-500:]}{r.stderr[-500:]}")
    return [re.sub(r"^.*?([\w-]+)\.js\(", lambda m: f"site/{m[1]}{'.js' if m[1] in ('theme', 'export') else '.html'}(", x) for x in lines]


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        first = check(PAGES[0], Path(tmp))  # 先跑一頁，npx 只下載一次
        with ThreadPoolExecutor(3) as pool:
            rest = pool.map(lambda p: check(p, Path(tmp)), PAGES[1:])
        bad = list(dict.fromkeys([*first, *(e for r in rest for e in r)]))
    print("\n".join(bad) or f"{len(PAGES)} 頁的程式沒有型別錯誤")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
