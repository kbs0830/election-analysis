"""一鍵更新的並行排程：先後順序對、同時跑的不超過上限、有一支失敗就停下來。"""
import subprocess
import threading
import time

import pytest

import slices
from update import AFTER, run_all


def test_order_and_limit():
    done, lock, now, most = [], threading.Lock(), 0, 0

    def one(name):
        nonlocal now, most
        with lock:
            now += 1
            most = max(most, now)
            assert set(AFTER[name]) <= set(done), name
        time.sleep(.01)
        with lock:
            now -= 1
            done.append(name)

    run_all(list(AFTER), 3, one=one)
    assert sorted(done) == sorted(AFTER) and most == 3
    done.clear()
    run_all(["b", "c"], 1, {"b": ("a",), "c": ("b",)}, lambda n: done.append(n))
    assert done == ["b", "c"]


def test_stops_after_a_failure():
    ran = []

    def one(name):
        ran.append(name)
        if name == "a":
            raise RuntimeError("壞了")

    with pytest.raises(RuntimeError, match="壞了"):
        run_all(["a", "b", "c"], 1, {"a": (), "b": ("a",), "c": ()}, one)
    assert ran == ["a"]
    with pytest.raises(RuntimeError, match="互相等"):
        run_all(["a", "b"], 2, {"a": ("b",), "b": ("a",)}, one)


def test_export_runs_alone():
    """export_json 會用 git status 記下有沒有還沒提交的修改，這時候不能有別支正在改寫進 git 的檔案。"""
    busy, lock, seen = set(), threading.Lock(), []

    def one(name):
        with lock:
            busy.add(name)
        time.sleep(.01)
        with lock:
            if name == "export_json":
                seen.append(set(busy))
            busy.discard(name)

    names = [n for n in AFTER if n != "export_json"]
    run_all(["export_json", *names], len(AFTER), one=one)
    run_all(["export_json", *names[::2]], len(AFTER), one=one)  # 有幾支這次不跑
    assert seen == [{"export_json"}] * 2


def test_source_dirty_means_content_changed(tmp_path, monkeypatch):
    """重跑後內容一樣、只有換行不同，不算有修改；內容真的改了（不管有沒有 git add）才算。"""
    def git(*a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=tmp_path, check=True, capture_output=True)

    monkeypatch.setattr(slices, "ROOT", tmp_path)
    f = tmp_path / "a.js"
    git("init", "-q")
    git("config", "core.autocrlf", "true")
    f.write_bytes(b"1\r\n2\r\n")
    git("add", ".")
    git("commit", "-q", "-m", "a")
    f.write_bytes(b"1\n2\n")
    assert slices.source()["sourceDirty"] is False
    f.write_bytes(b"1\n3\n")
    assert slices.source()["sourceDirty"] is True
    git("add", ".")
    assert slices.source()["sourceDirty"] is True


def test_steps_exist():
    from paths import ROOT
    assert all((ROOT / "src" / f"{n}.py").exists() for n in AFTER) and {d for x in AFTER.values() for d in x} <= set(AFTER)
