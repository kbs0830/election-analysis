"""獨立版網頁 → deploy/public/（election.kbs0830.com 的部署內容）。只產生檔案，不部署。

跟 site/ 的差別：不放 template.html、多 _headers（安全標頭）、head 加 canonical 與 og、頁尾加製作者連結。
用法：python src/make_public.py，再到 deploy/ 跑 `npx wrangler@4 deploy`（會直接更新線上網站，不會自動執行）
"""
import shutil

from paths import ROOT

SITE, DEPLOY = ROOT / "site", ROOT / "deploy"
URL = "https://election.kbs0830.com/"
HEAD = f"""<link rel="canonical" href="{URL}">
<link rel="icon" href="data:,">
<meta property="og:title" content="台灣選舉地圖">
<meta property="og:type" content="website">
<meta property="og:url" content="{URL}">
"""
CREDIT = '<br>製作：<a href="https://kbs0830.com">PINGWEI LI</a> · <a href="https://kbs0830.com/tools/election-map">網站裡的簡單版</a>'


def page(html: str) -> str:
    for mark, new in (("<style>", HEAD + "<style>"), ("</footer>", CREDIT + "</footer>")):
        if html.count(mark) != 1:
            raise SystemExit(f"index.html 裡的 {mark} 應該剛好 1 個")
        html = html.replace(mark, new)
    return html


def main() -> None:
    out = DEPLOY / "public"
    shutil.rmtree(out, ignore_errors=True)  # 這支程式自己產生的資料夾
    (out / "data").mkdir(parents=True)
    (out / "index.html").write_bytes(page((SITE / "index.html").read_text(encoding="utf-8")).encode())
    (out / "_headers").write_bytes((DEPLOY / "_headers").read_text(encoding="utf-8").encode())
    files = sorted((SITE / "data").glob("*.js"))
    for f in files:
        (out / "data" / f.name).write_bytes(f.read_text(encoding="utf-8").encode())
    print(f"deploy/public：index.html、_headers、{len(files)} 個資料檔")


if __name__ == "__main__":
    main()
