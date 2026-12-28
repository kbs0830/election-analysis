"""倉庫門面：README 與 CONTRIBUTING 的檔案連結指得到、截圖不太大、CITATION.cff 該有的欄位都有。"""
import re

import pytest

from paths import ROOT


@pytest.mark.parametrize("name", ["README.md", "CONTRIBUTING.md"])
def test_local_links(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", text) + re.findall(r'(?:src|srcset)="([^"]+)"', text)
    assert links and not [x for x in links if "://" not in x and not (ROOT / x).exists()]


def test_screenshots():
    shots = sorted((ROOT / "docs" / "assets").glob("*.jpg"))
    assert len(shots) == 6 and all(f.stat().st_size < 200_000 for f in shots)
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert all(f"docs/assets/{f.name}" in text for f in shots)


def test_citation():
    text = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    top = dict(re.findall(r"^([a-z-]+): *(.*)$", text, re.M))
    assert top["cff-version"] == "1.2.0" and top["type"] in ("dataset", "software") and {"message", "title", "authors", "url", "license"} <= set(top)
    assert '  - name: "PINGWEI LI"' in text and "@" not in text and "\t" not in text
