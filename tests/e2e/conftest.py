"""瀏覽器測試：先用 make_public.py 產生線上版（資料切片、雜湊核對都跟正式站一樣），再用本機 HTTP 伺服器開。

CI 用 Playwright 自己的 Chromium；本機可以設 E2E_CHANNEL=chrome 用已經裝好的 Chrome，不用另外下載。沒裝 Playwright 就整組略過。
"""
import functools
import http.server
import os
import re
import threading

import pytest

import make_public
from paths import ROOT


class Handler(http.server.SimpleHTTPRequestHandler):
    csp = re.search(r"Content-Security-Policy: (.+)", (ROOT / "deploy" / "_headers").read_text(encoding="utf-8"))[1]

    def end_headers(self):
        self.send_header("Content-Security-Policy", self.csp)
        super().end_headers()

    def log_message(self, *a):
        pass


@pytest.fixture(scope="session")
def base(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("deploy")
    (tmp / "_headers").write_text("/*\n", encoding="utf-8")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(make_public, "DEPLOY", tmp)
        make_public.main()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(tmp / "public")))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright  # 沒裝時 test_pages.py 會整組略過，不會走到這裡
    with sync_playwright() as p:
        b = p.chromium.launch(channel=os.environ.get("E2E_CHANNEL") or None)
        yield b
        b.close()


@pytest.fixture
def tab(browser):
    """開分頁：tab(寬, 高)。測試結束時，任何程式錯誤或 console 錯誤都算沒過（page.allow 可以放行預期中的）。"""
    ctxs, bad = [], []

    def new(width=1280, height=900):
        ctx = browser.new_context(viewport={"width": width, "height": height}, has_touch=width < 700, reduced_motion="reduce")
        ctxs.append(ctx)
        p = ctx.new_page()
        p.allow = None
        p.on("pageerror", lambda e: bad.append(f"{p.url} 程式錯誤：{e}"))
        p.on("console", lambda m: m.type == "error" and not (p.allow and re.search(p.allow, m.text)) and bad.append(f"{p.url} console：{m.text}"))
        return p

    yield new
    for c in ctxs:
        c.close()
    assert not bad, "\n".join(bad[:10])
