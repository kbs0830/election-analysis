"""高雄市 8 個立委選區換很多種畫法，看席次有多少來自票的分布、多少來自現在的界線 → site/redraw-data.js（席次頁用）

做法是 ReCom（重組式抽樣）：一次挑兩個相鄰選區合起來，隨機長一棵生成樹，再從人數平衡的地方剪成兩半，重複很多次。
單位是村里（不切開村里）；合法的畫法要同時符合：
  連通      每個選區自己連成一塊。沒有陸地鄰居的（旗津）接到最近的村里
  人數平衡  每區 2024 選舉人數跟平均差 ±15% 以內
  行政區    被切開的行政區最多 SPLITS 刀（現行 1 刀：苓雅區）；生成樹先連完同一個行政區再往外連，所以會優先沿著行政區界剪
得票用 2024 總統民進黨與國民黨的村里得票，不是立委選舉的得票：立委選舉的候選人每區不同，換了界線就不知道會是誰選。
現行選區：苓雅區的里怎麼分到第 5、第 6 選區沒有下載資料，只知道第 5 選區分到多少票，所以算出最極端的兩種分法當範圍。
抽樣偏好「形狀緊湊」的畫法（這是 ReCom 的性質），不是所有合法畫法機會均等。
用法：python src/build_redistrict.py [每條鏈的步數，預設 60000；主要那組走得比較慢，跑 3 倍；全部約 25 分鐘]
"""
import json
import sys
from collections import defaultdict

import numpy as np

from build_village_lisa import load
from build_village_site import president
from paths import RAW, ROOT
from prepare_town import norm, town_key
from spatial_econ import PARTIES

OUT = ROOT / "site" / "redraw-data.js"
CITY, SEATS, SLACK, SPLITS = "高雄市", 8, 0.15, 3
CHAINS, STEPS, BURN = 4, 60_000, 0.1
WIDE = 0.22  # 現行第 1 選區的選舉人數比平均少 21%，放寬到這裡現行畫法才算合格
# 2024 之後改制的里：(行政區, 現在的里) → (2024 年的舊里, 節點名)。依里名與位置推定；宏南里、縣口里（共約一千票）併到哪裡沒有資料，不算
AFTER = {("鼓山", "北美術館里"): (["龍水里"], "龍水里"), ("鼓山", "南美術館里"): (["龍水里"], "龍水里"), ("鹽埕", "北端里"): (["慈愛里", "博愛里"], "北端里"),
         ("左營", "崇聖里"): (["中南里", "祥和里", "聖西里", "聖南里"], "崇聖里"), ("左營", "廍後里"): (["廍北里", "廍南里"], "廍後里")}
SHIFT = range(-20, 11)  # 兩黨得票率一起移動幾個百分點


def edges_of(rings: list[list[np.ndarray]]) -> set[tuple[int, int]]:
    """共用一段界線（兩個連續頂點）才算相鄰，只碰到一個角不算。"""
    at = defaultdict(set)
    for i, rs in enumerate(rings):
        for r in rs:
            pts = [tuple(p) for p in r.tolist()]
            for a, b in zip(pts, pts[1:] + pts[:1]):
                at[min(a, b), max(a, b)].add(i)
    return {(i, j) for s in at.values() for i in s for j in s if i < j}


def parts(n: int, edges) -> list[set[int]]:
    near = defaultdict(set)
    for a, b in edges:
        near[a].add(b)
        near[b].add(a)
    left, out = set(range(n)), []
    while left:
        stack = [left.pop()]
        seen = set(stack)
        while stack:
            for j in near[stack.pop()] & left:
                left.discard(j)
                seen.add(j)
                stack.append(j)
        out.append(seen)
    return sorted(out, key=len, reverse=True)


def link(rings: list[list[np.ndarray]], edges: set[tuple[int, int]]) -> list[tuple[int, int]]:
    """把沒有連上的一塊一塊接到最近的村里，回傳加了哪些連線。"""
    pts = [np.concatenate(r) for r in rings]
    added = []
    while len(ps := parts(len(rings), edges)) > 1:
        small = sorted(ps[-1])
        own = {i for i in small}
        best = min((float(((pts[i][:, None] - pts[j][None]) ** 2).sum(2).min()), i, j) for i in small for j in range(len(rings)) if j not in own)
        e = (min(best[1:]), max(best[1:]))
        edges.add(e)
        added.append(e)
    return added


class Map:
    """村里圖：pop 選舉人數、town 行政區序號、edges 相鄰。"""

    def __init__(self, pop, town, edges, seats, slack=SLACK, splits=SPLITS):
        self.pop, self.town = np.asarray(pop, float), np.asarray(town)
        e = np.array(sorted(edges))
        self.a, self.b = e[:, 0], e[:, 1]
        self.cross = (self.town[self.a] != self.town[self.b]).astype(float)
        self.seats, self.slack, self.splits, self.mean = seats, slack, splits, self.pop.sum() / seats

    def cuts(self, plan) -> int:
        """行政區一共被切幾刀。"""
        return len(np.unique(self.town * 1000 + plan)) - len(np.unique(self.town))

    def fine(self, plan) -> bool:
        p = np.bincount(plan, self.pop, self.seats)
        return bool((np.abs(p / self.mean - 1) <= self.slack).all()) and self.cuts(plan) <= self.splits and all(len(parts_in(self, plan, d)) == 1 for d in range(self.seats))

    def tree_cut(self, nodes: np.ndarray, rng, k: int = 1, of: int = 2) -> np.ndarray | None:
        """nodes 這一塊剪出「k 席份」的一半（另一半是 of−k 席）；剪不出平衡的就回 None。回傳被剪下來的節點。"""
        inside = np.zeros(len(self.pop), bool)
        inside[nodes] = True
        e = np.flatnonzero(inside[self.a] & inside[self.b])
        e = e[np.argsort(rng.random(len(e)) + self.cross[e])]  # 同一個行政區的先連
        root = {int(i): int(i) for i in nodes}

        def find(i):
            while root[i] != i:
                root[i] = root[root[i]]
                i = root[i]
            return i

        near = defaultdict(list)
        need = len(nodes) - 1
        for a, b, x in zip(self.a[e].tolist(), self.b[e].tolist(), self.cross[e].tolist()):
            ra, rb = find(a), find(b)
            if ra != rb:
                root[ra] = rb
                near[a].append((b, x))
                near[b].append((a, x))
                need -= 1
                if not need:
                    break
        if need:
            return None
        start = int(nodes[rng.integers(len(nodes))])
        order, up = [start], {start: (None, 0.0)}
        for i in order:
            for j, x in near[i]:
                if j not in up:
                    up[j] = (i, x)
                    order.append(j)
        size = {i: self.pop[i] for i in order}
        for i in reversed(order[1:]):
            size[up[i][0]] += size[i]
        whole = size[start]
        ok = lambda x, n: n * self.mean * (1 - self.slack) <= x <= n * self.mean * (1 + self.slack)  # noqa: E731
        good = [(i, up[i][1]) for i in order[1:] if ok(size[i], k) and ok(whole - size[i], of - k)]
        good = [g for g in good if g[1]] or good  # 有沿著行政區界的剪法就用
        if not good:
            return None
        top = good[rng.integers(len(good))][0]
        out, i = [top], 0
        while i < len(out):
            out += [j for j, _ in near[out[i]] if j != up[out[i]][0]]
            i += 1
        return np.array(out)

    def first(self, rng) -> np.ndarray:
        """隨機的起點：一次剪下一席。"""
        while True:
            plan, left = np.full(len(self.pop), -1), np.arange(len(self.pop))
            for d in range(self.seats - 1):
                for _ in range(200):
                    got = self.tree_cut(left, rng, 1, self.seats - d)
                    if got is not None:
                        break
                else:
                    break
                plan[got] = d
                left = np.flatnonzero(plan < 0)
            else:
                plan[left] = self.seats - 1
                if self.cuts(plan) <= self.splits:
                    return plan

    def step(self, plan: np.ndarray, rng) -> np.ndarray:
        """一步 ReCom。剪不出合法的就留在原地（也算一步）。"""
        d = np.flatnonzero(plan[self.a] != plan[self.b])
        e = d[rng.integers(len(d))]
        x, y = plan[self.a[e]], plan[self.b[e]]
        got = self.tree_cut(np.flatnonzero((plan == x) | (plan == y)), rng)
        if got is None:
            return plan
        new = plan.copy()
        new[(plan == x) | (plan == y)] = x
        new[got] = y
        return new if self.cuts(new) <= self.splits else plan


def parts_in(m: Map, plan, d) -> list[set[int]]:
    nodes = np.flatnonzero(plan == d)
    at = {int(i): k for k, i in enumerate(nodes)}
    return parts(len(nodes), [(at[a], at[b]) for a, b in zip(m.a.tolist(), m.b.tolist()) if a in at and b in at])


def rhat(x: np.ndarray) -> float:
    """分段 R-hat：x＝[鏈, 步]，每條鏈切兩半再比；接近 1 代表各條鏈的結果一樣。"""
    h = x.shape[1] // 2
    y = np.concatenate([x[:, :h], x[:, h:2 * h]])
    w = y.var(1, ddof=1).mean()
    return float(np.sqrt((h - 1) / h + y.mean(1).var(ddof=1) / w)) if w > 0 else 1.0


def ess(x: np.ndarray) -> float:
    """有效樣本數：前後步很像，要折算成幾個獨立的樣本（Geyer 的截斷法）。"""
    c, n = x.shape
    y = x - x.mean(1, keepdims=True)
    f = np.fft.rfft(y, 2 * n)
    acf = np.fft.irfft(f * f.conj(), 2 * n)[:, :n].mean(0)
    if acf[0] <= 0:
        return float(c * n)
    rho, total = acf / acf[0], 0.0
    for t in range(0, n - 1, 2):
        pair = rho[t] + rho[t + 1]
        if pair < 0:
            break
        total += pair
    return float(c * n / max(2 * total - 1, 1e-9))


def shares(plan: np.ndarray, g: np.ndarray, k: np.ndarray, seats: int) -> np.ndarray:
    """每個選區民進黨占兩黨得票的比例，由低到高。"""
    a, b = np.bincount(plan, g, seats), np.bincount(plan, k, seats)
    return np.sort(a / (a + b))


def gap(plan: np.ndarray, g: np.ndarray, k: np.ndarray, seats: int) -> float:
    """效率落差：（國民黨浪費的票 − 民進黨浪費的票）÷ 兩黨總票數。正的＝對民進黨有利。"""
    a, b = np.bincount(plan, g, seats), np.bincount(plan, k, seats)
    half = (a + b) / 2
    return float((np.where(b > a, b - half, b) - np.where(a > b, a - half, a)).sum() / (a + b).sum())


def city() -> dict:
    """高雄的村里圖。合併計票的村里併成一個節點；2024 之後才改制、那年沒有票的里，照 AFTER 放回舊里的票，其他的併到隔壁人最多的里（大里分出來的，票還記在大里）。"""
    keys, rings, votes, parties = load(joined=True)
    old = president()[1]
    groups: dict = defaultdict(list)
    num: dict = {}
    for i, (c, t, n) in enumerate(keys):
        if c == CITY:
            v = votes[i]
            name = v[-1] if isinstance(v[-1], str) else AFTER.get((t, n), ([], n))[1]
            groups[t, name].append(i)
            num[t, name] = np.sum([old[CITY, t][x][:len(parties) + 3] for x in AFTER[t, n][0]], axis=0) if (t, n) in AFTER else np.array(v[:len(parties) + 3])
    shape = {n: [r for i in g for r in rings[i]] for n, g in groups.items()}
    names = sorted(groups)
    near = defaultdict(set)
    for a, b in edges_of([shape[n] for n in names]):
        near[names[a]].add(names[b])
        near[names[b]].add(names[a])
    while empty := [n for n in names if n in num and num[n][-1] == 0]:
        n, host = next((n, max(h, key=lambda x: num[x][-1])) for n in empty if (h := [x for x in near[n] if x[0] == n[0] and x in num and num[x][-1] > 0]))
        shape[host] += shape.pop(n)
        near[host] |= near[n]
        for x in near[n]:
            near[x].add(host)
        del num[n]
    names = sorted(num)
    row = np.array([num[n] for n in names], float)
    every = sum(v[-1] for (c, _), t in old.items() if c == CITY for v in t.values())
    towns = sorted({t for t, _ in names})
    return {"names": names, "rings": [shape[n] for n in names], "town": [towns.index(t) for t, _ in names], "towns": towns, "lost": int(every - row[:, -1].sum()),
            "g": row[:, parties.index(PARTIES[0])], "k": row[:, parties.index(PARTIES[1])], "pop": row[:, -1]}


def today(c: dict) -> dict:
    """現行選區。→ {plan: 整個行政區都在同一選區的先放好（苓雅先放 −1）, share: 第 5 選區分到苓雅區多少比例的票}"""
    rows = [r for rs in json.loads((RAW / "legislator" / "L1_2024-01-13" / "tickets_D_64_000.json").read_text(encoding="utf-8")).values() for r in rs]
    by: dict = defaultdict(lambda: defaultdict(int))
    for r in rows:
        by[town_key(CITY, norm(r["area_name"]))][int(r["area_code"]) - 1] += r["ticket_num"]
    if set(by) != set(c["towns"]):
        raise SystemExit(f"行政區對不上：{set(by) ^ set(c['towns'])}")
    both = [t for t, d in by.items() if len(d) > 1]
    if both != ["苓雅"] or set(by["苓雅"]) != {4, 5}:
        raise SystemExit(f"跨選區的行政區跟預期不同：{both}")
    plan = np.array([-1 if t in both else next(iter(by[t])) for t, _ in c["names"]])
    return {"plan": plan, "part": by["苓雅"][4] / sum(by["苓雅"].values())}


def extremes(c: dict, now: dict) -> list[np.ndarray]:
    """苓雅區給第 5 選區的里：從民進黨比例最高的開始挑、或從最低的開始挑，到第 5 選區該有的票數為止。真正的分法一定在這兩個中間。"""
    free = np.flatnonzero(now["plan"] < 0)
    both = c["g"] + c["k"]
    rank = free[np.argsort(c["g"][free] / both[free])]
    out = []
    for order in (rank, rank[::-1]):
        plan = now["plan"].copy()
        take = np.cumsum(both[order]) <= both[free].sum() * now["part"]
        plan[order] = np.where(take, 4, 5)
        out.append(plan)
    return out


def sample(m: Map, g: np.ndarray, k: np.ndarray, steps: int, seed: int) -> dict:
    keep = int(steps * BURN)
    S, G, C, moved = np.empty((CHAINS, steps, m.seats)), np.empty((CHAINS, steps)), np.empty((CHAINS, steps)), 0
    for ch in range(CHAINS):
        rng = np.random.default_rng([seed, ch])
        plan = m.first(rng)
        for t in range(steps):
            new = m.step(plan, rng)
            moved += new is not plan
            plan = new
            S[ch, t], G[ch, t], C[ch, t] = shares(plan, g, k, m.seats), gap(plan, g, k, m.seats), m.cuts(plan)
            if t % (steps // 4) == 0 and not m.fine(plan):
                raise SystemExit("抽到不合法的畫法")
    return {"S": S[:, keep:], "gap": G[:, keep:], "cuts": C[:, keep:], "moved": moved / CHAINS / steps}


def summary(r: dict, base: float) -> dict:
    S = r["S"]
    flat = S.reshape(-1, S.shape[2])
    wins = {s: (flat + s / 100 > .5).sum(1) for s in SHIFT}
    return {"n": len(flat), "moved": round(r["moved"], 3), "rhat": round(max(rhat(S[:, :, j]) for j in range(S.shape[2])), 4), "ess": int(min(ess(S[:, :, j]) for j in range(S.shape[2]))),
            "cuts": round(float(r["cuts"].mean()), 2), "gap": [round(float(q) * 100, 1) for q in np.quantile(r["gap"], [.05, .5, .95])],
            "band": [[round(float(q) * 100, 1) for q in np.quantile(flat[:, j], [.05, .5, .95])] for j in range(S.shape[2])],
            "seats": {str(s): (np.bincount(w, minlength=S.shape[2] + 1) / len(w)).round(4).tolist() for s, w in wins.items()}, "base": round(float(base) * 100, 2)}


def main() -> None:
    steps = int(sys.argv[1]) if len(sys.argv) > 1 else STEPS
    c = city()
    edges = edges_of(c["rings"])
    pieces = len(parts(len(c["names"]), edges))
    added = link(c["rings"], edges)
    say = lambda i: "".join(c["names"][i])  # noqa: E731
    print(f"{len(c['names'])} 個村里節點、{len(edges)} 條相鄰；原本 {pieces} 塊，補了 {[(say(a), say(b)) for a, b in added]}；沒算進去的選舉人 {c['lost']}")
    m = Map(c["pop"], c["town"], edges, SEATS)
    base = c["g"].sum() / (c["g"].sum() + c["k"].sum())
    plans = extremes(c, now := today(c))
    sizes = [(np.bincount(p, c["pop"], SEATS) / m.mean - 1).round(3).tolist() for p in plans]
    print(f"兩黨得票率 {base:.4f}；苓雅給第 5 選區 {now['part']:.3f}；現行各區人數差 {sizes}")
    mine = [shares(p, c["g"], c["k"], SEATS) for p in plans]
    out = {"city": CITY, "seats": SEATS, "slack": SLACK, "wide_slack": WIDE, "splits": SPLITS, "chains": CHAINS, "date": "2024-01-13",
           "now": {"share": [sorted(round(float(s[j]) * 100, 1) for s in mine) for j in range(SEATS)], "gap": sorted(round(gap(p, c["g"], c["k"], SEATS) * 100, 1) for p in plans), "cuts": 1,
                   "size": round(max(abs(x) for s in sizes for x in s) * 100, 1), "seats": {str(s): sorted({int((v + s / 100 > .5).sum()) for v in mine}) for s in SHIFT}}}
    for name, slack, splits, seed, n in (("main", SLACK, SPLITS, 1, steps * 3), ("loose", SLACK, 99, 2, steps), ("wide", WIDE, SPLITS, 3, steps)):  # 換限制條件再跑，看結論會不會變
        m.slack, m.splits = slack, splits
        out[name] = {"steps": n, **summary(sample(m, c["g"], c["k"], n, seed), base)}
        print(name, {k: v for k, v in out[name].items() if k != "seats"})
    print("現行", out["now"])
    OUT.write_text("window.REDRAW=" + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
