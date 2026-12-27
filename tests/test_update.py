"""一鍵更新的並行排程：先後順序對、同時跑的不超過上限、有一支失敗就停下來。"""
import threading
import time

import pytest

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


def test_steps_exist():
    from paths import ROOT
    assert all((ROOT / "src" / f"{n}.py").exists() for n in AFTER) and {d for x in AFTER.values() for d in x} <= set(AFTER)
