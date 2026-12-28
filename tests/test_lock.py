"""CI 用到的東西都要鎖定：Actions 鎖到提交，Python 套件鎖到版本與雜湊；查漏洞的規則。"""
import re

import pytest

import lock
from paths import ROOT


def test_actions_are_pinned():
    uses = [u for f in (ROOT / ".github" / "workflows").glob("*.yml") for u in re.findall(r"uses:\s*(.+)", f.read_text(encoding="utf-8"))]
    assert uses and all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}\s+# v\d+\.\d+\.\d+", u.strip()) for u in uses), uses


def test_ci_installs_only_from_the_lock_files():
    lines = [x for f in (ROOT / ".github" / "workflows").glob("*.yml") for x in re.findall(r"pip install.*", f.read_text(encoding="utf-8"))]
    assert lines and all(re.fullmatch(r"pip install --require-hashes -r requirements-\w+\.lock", x.strip()) for x in lines), lines


@pytest.mark.parametrize("name", lock.NAMES)
def test_lock_matches_the_requirements(name):
    def wanted(f):
        text = (ROOT / f).read_text(encoding="utf-8")
        return {(n.lower(), v) for n, v in lock.PIN.findall(text)}.union(*(wanted(x) for x in re.findall(r"^-r (\S+)", text, re.M)))

    text = (ROOT / f"{name}.lock").read_text(encoding="utf-8")
    assert wanted(f"{name}.txt") <= set(lock.PIN.findall(text)), "改了 requirements*.txt，要跑 src/lock.py"
    assert all("--hash=sha256:" in x for x in re.split(r"\n(?=\w)", text)[1:])


def test_audit(monkeypatch):
    def found(**q):
        monkeypatch.setattr(lock, "pypi", lambda n, v: {"vulnerabilities": [{"id": "X-1", "aliases": [], "fixed_in": [], **q}] if n == "numpy" else []})
        return lock.audit()

    monkeypatch.setattr(lock, "ALLOW", {"X-1": "用不到"})
    assert found(id="X-2") == 1 and found(id="X-2", withdrawn="2026-01-01") == 0
    assert found() == 0 and found(fixed_in=["9.9"]) == 1  # 放行的一有修正版就要更新
