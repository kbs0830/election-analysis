"""368 個鄉鎮 1996–2024 八屆總統選舉的走勢：是沒變、慢慢漂移、逐屆晃動，還是在某一屆明顯轉向 → site/history-data.js（三十年走勢頁）

數列：民進黨得票率的對數勝算，減掉全國那一屆的對數勝算（正＝比全國高）。用民進黨是因為八屆都有提名，不必替其他候選人分陣營；
用對數勝算是因為 1996 年全國只有 21%，各地差距被壓縮，用百分點會把 1996→2000 誤認成大家一起轉向。

每個鄉鎮只有 8 個點，所以不用一般的偵測法，直接把所有可能的說法列出來比：
  same   一直差不多                      drift  每年往同一個方向移動一點
  walk   每屆隨機晃一點、沒有特定轉折點     jump   在某一屆換到另一個水準（1 或 2 次，每段至少 2 屆）
每種說法都是多變量常態，機率可以直接算（不用抽樣）。幅度與各屆雜訊由 368 個鄉鎮一起估（經驗貝氏）。
第一屆、最後一屆的變化沒有第二屆可以佐證，不算轉折。

名單對算法很敏感，所以另外只用 2000 年以後的七屆重算一次，兩次都過門檻、同一屆而且同方向的才標「比較穩固」。
grouping() 檢查走勢能不能分成幾種典型：跟「平均與共變異相同、但沒有分群」的常態假資料比，沒有比較分明就不分。

HISTORY = {dates, nat:[全國得票率], vb, shape, towns:[[鍵, 全名]], share:[[得票率×100]], p:[[四種說法的機率×1000]], turn:[[第幾屆, 機率×1000, 只看 2000 年起的機率×1000, 穩固, 方向] 或 0], names:[[[投票日, 名稱]]], check, group}
用法：python src/trajectory.py（要先跑 cartogram.py、admin_history.py；約 1 分鐘）
"""
import json

import numpy as np
import pandas as pd

from admin_history import town_names
from datasets import DIST
from paths import PROCESSED, ROOT

OUT = ROOT / "site" / "history-data.js"
DPP = "民主進步黨"
KINDS = ("same", "drift", "walk", "jump")
MIN = 2  # 每段至少幾屆
SURE = 0.9  # 機率到多少才說「有轉折」


def series(first: str = "1996") -> tuple[list[tuple[str, str]], list[str], np.ndarray, np.ndarray]:
    """回傳（鄉鎮、投票日、對數勝算離差、得票率）。"""
    v = pd.read_csv(PROCESSED / "town_votes.csv")
    v = v[(v.dataset == "P") & (v.date >= first)]
    g = v.assign(dpp=v.votes.where(v.party == DPP, 0)).groupby(["county", "tkey", "date"])[["dpp", "votes"]].sum()
    a, n = g.dpp.unstack("date"), g.votes.unstack("date")
    if a.isna().any().any():
        raise SystemExit("有鄉鎮缺某一屆")
    logit = lambda x, y: np.log((x + .5) / (y - x + .5))  # noqa: E731  +0.5：票很少的地方不會變成無限大
    return list(a.index), list(a.columns), (logit(a, n) - logit(a.sum(), n.sum())).to_numpy(), (a / n * 100).to_numpy()


def cuts(n: int) -> list[tuple[int, ...]]:
    """所有切法：在第幾屆開始換水準（從 0 數），1 或 2 刀，每段至少 MIN 屆。"""
    one = [(i,) for i in range(MIN, n - MIN + 1)]
    return one + [(i, j) for i in range(MIN, n) for j in range(i + MIN, n - MIN + 1)]


class Model:
    def __init__(self, years: np.ndarray):
        self.t = (years - years.mean()) / 10
        self.n = len(years)
        self.cuts = cuts(self.n)
        self.kind = np.array([0, 1, 2] + [3] * len(self.cuts))
        gap = np.diff(years, prepend=years[0]) / 4
        c = np.cumsum(gap)
        self.walk = np.minimum.outer(c, c)

    def covs(self, h: np.ndarray) -> np.ndarray:
        """h＝log(水準, 漂移, 晃動, 轉折幅度, 各屆雜訊…) 的標準差。"""
        level, drift, walk, jump, *noise = np.exp(2 * h)
        base = np.full((self.n, self.n), level) + np.diag(noise)
        out = [base, base + drift * np.outer(self.t, self.t), base + walk * self.walk]
        for c in self.cuts:
            out.append(base + jump * sum(np.outer(s, s) for s in ((np.arange(self.n) >= i).astype(float) for i in c)))
        return np.array(out)

    def loglik(self, y: np.ndarray, h: np.ndarray) -> np.ndarray:
        L = np.linalg.cholesky(self.covs(h))
        z = np.linalg.solve(L, np.broadcast_to(y.T, (len(L), *y.T.shape)))
        return -.5 * (z ** 2).sum(1).T - np.log(np.diagonal(L, axis1=1, axis2=2)).sum(1) - self.n / 2 * np.log(2 * np.pi)

    def prior(self, w: np.ndarray) -> np.ndarray:
        """w＝四種說法的比例；轉折裡 1 刀、2 刀各半，再平均分給每一種切法。"""
        k = np.array([len(c) for c in self.cuts])
        half = .5 if (k == 2).any() else 1  # 屆數太少時沒有切 2 刀的切法，全部給 1 刀
        return np.concatenate([w[:3], w[3] * half / np.where(k == 1, (k == 1).sum(), (k == 2).sum())])

    def post(self, y: np.ndarray, h: np.ndarray, w: np.ndarray) -> tuple[np.ndarray, float]:
        a = self.loglik(y, h) + np.log(self.prior(w))
        m = a.max(1, keepdims=True)
        s = np.exp(a - m)
        return s / s.sum(1, keepdims=True), float((m[:, 0] + np.log(s.sum(1))).sum())

    def fit(self, y: np.ndarray, rounds: int = 60) -> tuple[np.ndarray, np.ndarray, float]:
        """幅度與雜訊用座標搜尋、比例用 EM，讓 368 個鄉鎮合起來的機率最大。"""
        h = np.log(np.r_[y.mean(1).std(), .15, .1, .3, np.full(self.n, .1)])
        w, step, best = np.full(4, .25), np.full(len(h), .3), -np.inf
        for _ in range(rounds):
            p, now = self.post(y, h, w)
            for _ in range(5):
                w = np.maximum(np.array([p[:, self.kind == k].sum() for k in range(4)]) / len(y), 1e-3)
                w /= w.sum()
                p, now = self.post(y, h, w)
            for i in range(len(h)):
                for d in (step[i], -step[i]):
                    x = h.copy()
                    x[i] += d
                    if (v := self.post(y, x, w)[1]) > now:
                        h, now = x, v
                        break
                else:
                    step[i] /= 2
            if now - best < 1e-3 and step.max() < .01:
                break
            best = now
        return h, w, now

    def simulate(self, h: np.ndarray, w: np.ndarray, n: int, rng: np.random.Generator, heavy: bool = False) -> tuple[np.ndarray, np.ndarray]:
        which = rng.choice(len(self.kind), n, p=self.prior(w))
        covs = self.covs(h)
        noise = np.exp(h[4:])
        y = np.array([rng.multivariate_normal(np.zeros(self.n), covs[m] - np.diag(noise ** 2)) for m in which])
        e = rng.standard_t(3, y.shape) / 3 ** .5 if heavy else rng.standard_normal(y.shape)
        return y + e * noise, which

    def where(self, p: np.ndarray) -> np.ndarray:
        """每個鄉鎮在每一屆有轉折的機率。"""
        out = np.zeros((len(p), self.n))
        for m, c in enumerate(self.cuts):
            for i in c:
                out[:, i] += p[:, 3 + m]
        return out

    def step(self, y: np.ndarray, h: np.ndarray, p: np.ndarray) -> np.ndarray:
        """每個鄉鎮如果在那一屆轉折，水準差多少（後驗平均；正＝變高）。只比緊鄰的前後兩段：前面還有另一刀時，不能拿更早的那段一起平均。"""
        covs, out = self.covs(h), np.zeros((len(p), self.n))
        for m, c in enumerate(self.cuts):
            z = np.linalg.solve(covs[3 + m], y.T).T
            for i in c:
                out[:, i] += p[:, 3 + m] * np.exp(2 * h[3]) * z[:, i:].sum(1)
        return out / np.maximum(self.where(p), 1e-300)


def check(m: Model, h: np.ndarray, w: np.ndarray, n: int = 368, times: int = 20) -> dict:
    """假資料（答案已知）：說有轉折的，有多少真的有、年份對不對；真的有轉折的抓到幾成；完全沒有轉折時誤報幾成。"""
    out = {}
    for name, heavy, ww in (("fitted", False, w), ("heavy", True, w), ("nojump", False, np.r_[w[:3] / w[:3].sum() * (1 - 1e-9), 1e-9]), ("nojump_heavy", True, np.r_[w[:3] / w[:3].sum() * (1 - 1e-9), 1e-9])):
        said = right = hit = real = total = 0
        for s in range(times):
            y, which = m.simulate(h, ww, n, np.random.default_rng([7, s]), heavy)
            hh, wh, _ = m.fit(y, 25)  # 連參數也重估，跟真的一樣
            p = m.post(y, hh, wh)[0]
            call = p[:, 3:].sum(1) >= SURE
            truth = which >= 3
            place = m.where(p).argmax(1)
            said += call.sum()
            right += (call & truth).sum()
            real += truth.sum()
            total += n
            hit += sum(place[i] in m.cuts[which[i] - 3] for i in np.flatnonzero(call & truth))
        out[name] = {"said": round(said / total * 100, 1), "true": round(right / said * 100, 1) if said else None, "place": round(hit / right * 100, 1) if right else None, "found": round(right / real * 100, 1) if real else None}
        print(" ", name, out[name], flush=True)
    return out


def kmeans(x: np.ndarray, k: int, rng: np.random.Generator) -> np.ndarray:
    best, label = np.inf, None
    for _ in range(20):
        c = x[rng.choice(len(x), k, replace=False)]
        for _ in range(100):
            who = ((x[:, None] - c) ** 2).sum(2).argmin(1)
            new = np.array([x[who == j].mean(0) if (who == j).any() else x[rng.integers(len(x))] for j in range(k)])
            if np.allclose(new, c):
                break
            c = new
        if (s := ((x - c[who]) ** 2).sum()) < best:
            best, label = s, who
    return label


def silhouette(x: np.ndarray, who: np.ndarray) -> float:
    """每一點離自己那群多近、離別群多遠；1＝分得很開，0＝沒有分開。"""
    d = np.sqrt(((x[:, None] - x) ** 2).sum(2))
    n = np.bincount(who)
    near = np.stack([d[:, who == j].sum(1) for j in range(len(n))], 1)
    own = near[np.arange(len(x)), who] / np.maximum(n[who] - 1, 1)
    near = near / n
    near[np.arange(len(x)), who] = np.inf
    other = near.min(1)
    return float(np.where(n[who] > 1, (other - own) / np.maximum(other, own), 0).mean())


def grouping(y: np.ndarray) -> dict:
    """走勢（2000 年起，各自減掉自己的平均）分得出幾種嗎？先挑出走勢特別的一小群，其餘再分 2–6 群，跟沒有分群的假資料比。"""
    rng = np.random.default_rng(3)
    z = y[:, 1:] - y[:, 1:].mean(1, keepdims=True)
    who = kmeans(z, 2, rng)
    odd = who == np.bincount(who).argmin()
    rest = z[~odd]
    rows = []
    for k in range(2, 7):
        fake = [silhouette(f, kmeans(f, k, rng)) for f in (rng.multivariate_normal(rest.mean(0), np.cov(rest.T), len(rest)) for _ in range(5))]
        rows.append([k, round(silhouette(rest, kmeans(rest, k, rng)), 3), round(min(fake), 3), round(max(fake), 3)])
    return {"odd": np.flatnonzero(odd).tolist(), "rows": rows}


def years(dates: list[str]) -> np.ndarray:
    return np.array([int(d[:4]) + (int(d[5:7]) - 1) / 12 for d in dates])


def main() -> None:
    keys, dates, y, share = series()
    m = Model(years(dates))
    h, w, _ = m.fit(y)
    p = m.post(y, h, w)[0]
    kinds = np.stack([p[:, m.kind == k].sum(1) for k in range(4)], 1)
    place, step = m.where(p).argmax(1), m.step(y, h, p)
    keys2, dates2, y2, _ = series("2000")
    m2 = Model(years(dates2))
    h2, w2, _ = m2.fit(y2)
    p2 = m2.post(y2, h2, w2)[0]
    late, place2, step2 = p2[:, 3:].sum(1), m2.where(p2).argmax(1) + 1, m2.step(y2, h2, p2)
    assert keys == keys2 and dates[1:] == dates2
    turn = []
    for i in range(len(keys)):
        if kinds[i, 3] < SURE:
            turn.append(0)
            continue
        c = place[i]
        up = step[i, c] > 0
        solid = late[i] >= SURE and place2[i] == c and (step2[i, c - 1] > 0) == up
        turn.append([int(c), round(kinds[i, 3] * 1000), round(late[i] * 1000), int(solid), 1 if up else -1])
    called = [x for x in turn if x]
    print("比例", dict(zip(KINDS, w.round(3).tolist())), "有轉折", len(called), "穩固", sum(x[3] for x in called))
    v = pd.read_csv(PROCESSED / "town_votes.csv")
    v = v[v.dataset == "P"]
    nat = (v[v.party == DPP].groupby("date").votes.sum() / v.groupby("date").votes.sum() * 100).round(2).tolist()
    g, names = json.loads((DIST / "geo-cartogram.json").read_text(encoding="utf-8")), town_names()
    ids = ["/".join(k) for k in keys]
    if set(ids) != set(g["nation"]) or set(keys) != set(names):
        raise SystemExit("鄉鎮跟地圖或沿革表對不起來")
    group = grouping(y)
    print("走勢特別的", [ids[i] for i in group["odd"]], "\n其餘分群 [群數, 真的, 假資料最低, 最高]", group["rows"])
    x = {"dates": dates, "nat": nat, "vb": g["vb"], "shape": [g["nation"][k]["d"] for k in ids], "towns": [[k, g["nation"][k]["n"]] for k in ids], "share": (share * 100).round().astype(int).tolist(),
         "p": (kinds * 1000).round().astype(int).tolist(), "turn": turn, "names": [names[k] for k in keys], "check": check(m, h, w), "group": group, "sure": SURE}
    OUT.write_text("window.HISTORY=" + json.dumps(x, ensure_ascii=False, separators=(",", ":"), default=float) + ";", encoding="utf-8", newline="\n")
    print(f"{OUT.name}：{OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
