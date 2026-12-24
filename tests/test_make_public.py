import make_public
from paths import ROOT


def test_public_page(tmp_path, monkeypatch):
    (tmp_path / "_headers").write_text("/*\n", encoding="utf-8")
    monkeypatch.setattr(make_public, "DEPLOY", tmp_path)
    make_public.main()
    names = {p.relative_to(tmp_path / "public").as_posix() for p in (tmp_path / "public").rglob("*") if p.is_file()}
    assert names == {"index.html", "_headers"} | {f"data/{p.name}" for p in (ROOT / "site" / "data").glob("*.js")}
    html = (tmp_path / "public" / "index.html").read_text(encoding="utf-8")
    assert html.count('rel="canonical"') == 1 and 'href="https://kbs0830.com"' in html and "tools/election-map\"" not in html
