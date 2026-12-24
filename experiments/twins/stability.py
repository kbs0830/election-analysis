"""雙胞胎穩不穩：每類選票隨機分兩半，用一半找外縣市最像的鄉鎮，看它在另一半排第幾。用法：python experiments/twins/stability.py"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import build_twins as bt  # noqa: E402
import pandas as pd  # noqa: E402
from paths import PROCESSED  # noqa: E402

races = bt.tables()
towns = sorted(races[0][3].index)
S = [(k, bt.shares(t, towns).values) for k, _, _, t in races]
one = [np.abs(s[:, None] - s[None]).sum(2) * 50 for _, s in S]
kind, day = np.array([k for k, _ in S]), np.array([d for _, d, _, _ in races])
county = np.array([t.split("/")[0] for t in towns])
same = county[:, None] == county[None]


def mean(pick: np.ndarray) -> np.ndarray:
    d = np.mean([np.mean([one[i] for i in np.where(pick & (kind == k))[0]], axis=0) for k in "PLR"], axis=0)
    return np.where(same, np.inf, d)


def check(units: np.ndarray, rng) -> list:
    out = []
    for _ in range(50):
        a = np.zeros(len(S), bool)
        for k in "PLR":
            u = np.unique(units[kind == k])
            a |= (kind == k) & np.isin(units, rng.permutation(u)[: len(u) // 2])
        x, y = mean(a), mean(~a)
        r = (y < y[np.arange(len(towns)), x.argmin(1)][:, None]).sum(1) + 1
        out.append(((r <= 10).mean(), np.median(r)))
    return np.mean(out, axis=0).round(3).tolist()


rng = np.random.default_rng(0)
print("每張選票隨機分（前 10 名比例、名次中位）", check(np.arange(len(S)).astype(str), rng))
print("同一天的選票分在同一半", check(day, rng))
print("隨機挑一個外縣市鄉鎮的前 10 名比例", round(float((10 / (~same).sum(1)).mean()), 3))
full = mean(np.ones(len(S), bool))
v = pd.read_csv(PROCESSED / "village_detail.csv")
w = v[(v.status == "win") & (v.cands > 1)]
print("外縣市最像的差距中位", round(float(np.median(full.min(1))), 2))
print("2026 差 10 票以內的村里", int(((w.cyc == "2026") & (w.margin <= 10)).sum()), "／ 有競爭的", int((w.cyc == "2026").sum()))
