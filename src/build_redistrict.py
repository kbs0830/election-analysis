"""六個直轄市的立委選區換很多種畫法，看席次有多少來自票的分布、多少來自現在的界線 → site/redraw-data.js（席次頁用）

做法是 ReCom（重組式抽樣）：一次挑兩個相鄰選區合起來，隨機長一棵生成樹，再從人數平衡的地方剪成兩半，重複很多次。
單位是村里（不切開村里）；合法的畫法要同時符合：
  連通      每個選區自己連成一塊。地圖上斷開但實際相通的另外接上，見 link()
  人數平衡  每區 2024 選舉人數跟平均差 ±15% 以內
  行政區    切開行政區的刀數最多比現在的選區多 EXTRA 刀；生成樹先連完同一個行政區再往外連，所以會優先沿著行政區界剪
每個市跑三組條件（main、loose 切幾刀不限、wide 人數放寬到現在的選區也合格），看結論會不會變。每組 4 條鏈，跑到 R-hat ≤ 1.01、有效樣本 ≥ 1000 才停。
得票用 2024 總統民進黨與國民黨的村里得票，不是立委選舉的得票：立委選舉的候選人每區不同，換了界線就不知道會是誰選。
現在的選區：2024 區域立委的村里得票檔（fetch_village_map.py），每個里在哪一區是確定的。
抽樣偏好「形狀緊湊」的畫法（這是 ReCom 的性質），不是所有合法畫法機會均等。
每個市算完就存到 dist/redistrict/，中斷了再跑會接著做。用法：python src/build_redistrict.py [--force] [--jobs 核心數] [縣市…，預設六都]；6 個核心約 20 分鐘，用幾個核心結果都一樣
"""
import argparse
import json
import os
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextlib import nullcontext

import numpy as np

import slices
from build_village_lisa import load
from build_village_site import president
from fetch_village_map import DISTRICT
from paths import RAW, ROOT
from prepare_town import norm, town_key
from prepare_village import first
from spatial_econ import PARTIES

OUT = ROOT / "site" / "redraw-data.js"
PARTS = ROOT / "dist" / "redistrict"
CITIES = {"台北市": "63_000", "新北市": "65_000", "桃園市": "68_000", "台中市": "66_000", "台南市": "67_000", "高雄市": "64_000"}
SLACK, EXTRA = 0.15, 2
CHAINS, BLOCK, MOST, BURN = 4, 10_000, 400_000, 0.1
# 2024 之後改制的里：(行政區, 現在的里) → (2024 年的舊里, 節點名)。依里名與位置推定；宏南里、縣口里（共約一千票）併到哪裡沒有資料，不算
AFTER = {("鼓山", "北美術館里"): (["龍水里"], "龍水里"), ("鼓山", "南美術館里"): (["龍水里"], "龍水里"), ("鹽埕", "北端里"): (["慈愛里", "博愛里"], "北端里"),
         ("左營", "崇聖里"): (["中南里", "祥和里", "聖西里", "聖南里"], "崇聖里"), ("左營", "廍後里"): (["廍北里", "廍南里"], "廍後里")}
ROADS = {"高雄市": [("旗津", "前鎮"), ("旗津", "鼓山")]}  # 旗津沒有陸地相連：過港隧道到前鎮、渡輪到鼓山（接最近的兩個里當代表）
LONG = {"新北市": (100_000, 3_000_000, 10)}  # 12 席、限制緊，走得慢：(每幾步檢查一次, 最多幾步, 每幾步記一次)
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


def link(rings: list[list[np.ndarray]], edges: set[tuple[int, int]], town=None, roads=()) -> list[tuple[int, int]]:
    """補上地圖看不出來的相連，回傳加了哪些：
    同一個行政區斷成幾塊的（中間隔著沒編里的河床、山區），接最近的兩個里；roads＝(行政區, 行政區) 有橋或隧道的；最後還有沒連上的一塊，接到最近的村里。"""
    pts = [np.concatenate(r) for r in rings]
    added = []

    def join(xs, ys) -> None:
        _, i, j = min((float(((pts[i][:, None] - pts[j][None]) ** 2).sum(2).min()), i, j) for i in xs for j in ys)
        e = (min(i, j), max(i, j))
        edges.add(e)
        added.append(e)

    if town is not None:
        town = np.asarray(town)
        for t in np.unique(town):
            n = np.flatnonzero(town == t).tolist()
            while len(ps := parts(len(n), [(n.index(a), n.index(b)) for a, b in edges if town[a] == t == town[b]])) > 1:
                join([n[i] for i in sorted(ps[-1])], [n[i] for s in ps[:-1] for i in s])
        for a, b in roads:
            join(np.flatnonzero(town == a).tolist(), np.flatnonzero(town == b).tolist())
    while len(ps := parts(len(rings), edges)) > 1:
        join(sorted(ps[-1]), [j for s in ps[:-1] for j in s])
    return added


class Map:
    """村里圖：pop 選舉人數、town 行政區序號、edges 相鄰。"""

    def __init__(self, pop, town, edges, seats, slack=SLACK, splits=99):
        self.pop, self.town = np.asarray(pop, float), np.asarray(town)
        e = np.array(sorted(edges))
        self.a, self.b = e[:, 0], e[:, 1]
        self.cross = (self.town[self.a] != self.town[self.b]).astype(float)
        self.seats, self.slack, self.splits, self.mean = seats, slack, splits, self.pop.sum() / seats
        names, no = np.unique(self.town, return_inverse=True)
        self.part, self.towns = no * seats, len(names)

    def cuts(self, plan) -> int:
        """行政區一共被切幾刀。"""
        return int(np.count_nonzero(np.bincount(self.part + plan))) - self.towns

    def fine(self, plan) -> bool:
        p = np.bincount(plan, self.pop, self.seats)
        return bool((np.abs(p / self.mean - 1) <= self.slack).all()) and self.cuts(plan) <= self.splits and all(len(parts_in(self, plan, d)) == 1 for d in range(self.seats))

    def tree_cut(self, nodes: np.ndarray, rng, k: int = 1, of: int = 2) -> np.ndarray | None:
        """nodes 這一塊剪出「k 席份」的一半（另一半是 of−k 席）；剪不出平衡的就回 None。回傳被剪下來的節點。
        這裡是最花時間的地方：節點先換成 0…n−1 的編號，用 list 不用 dict。亂數的用法與順序不能動，動了結果就會變。"""
        n = len(nodes)
        at = np.full(len(self.pop), -1)
        at[nodes] = np.arange(n)
        e = np.flatnonzero((at[self.a] >= 0) & (at[self.b] >= 0))
        e = e[np.argsort(rng.random(len(e)) + self.cross[e])]  # 同一個行政區的先連
        root = list(range(n))
        near: list[list] = [[] for _ in range(n)]
        need = n - 1
        for a, b, x in zip(at[self.a[e]].tolist(), at[self.b[e]].tolist(), self.cross[e].tolist()):
            i, j = a, b
            while root[i] != i:
                root[i] = i = root[root[i]]
            while root[j] != j:
                root[j] = j = root[root[j]]
            if i != j:
                root[i] = j
                near[a].append((b, x))
                near[b].append((a, x))
                need -= 1
                if not need:
                    break
        if need:
            return None
        start = int(rng.integers(n))
        order, up, over = [start], [-1] * n, [0.0] * n  # up＝往起點的上一個，over＝那條線是不是跨行政區
        for i in order:
            back = up[i]
            for j, x in near[i]:
                if j != back:
                    up[j], over[j] = i, x
                    order.append(j)
        size = self.pop[nodes].tolist()
        for i in reversed(order[1:]):
            size[up[i]] += size[i]
        whole = size[start]
        low, high = (k * self.mean * (1 - self.slack), k * self.mean * (1 + self.slack)), ((of - k) * self.mean * (1 - self.slack), (of - k) * self.mean * (1 + self.slack))
        good = [i for i in order[1:] if low[0] <= size[i] <= low[1] and high[0] <= whole - size[i] <= high[1]]
        good = [i for i in good if over[i]] or good  # 有沿著行政區界的剪法就用
        if not good:
            return None
        out = [good[rng.integers(len(good))]]
        for i in out:
            back = up[i]
            out += [j for j, _ in near[i] if j != back]
        return nodes[out]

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
        pa, pb = plan[self.a], plan[self.b]
        d = np.flatnonzero(pa != pb)
        e = d[rng.integers(len(d))]
        x, y = pa[e], pb[e]
        both = np.flatnonzero((plan == x) | (plan == y))
        got = self.tree_cut(both, rng)
        if got is None:
            return plan
        new = plan.copy()
        new[both] = x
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


def city(name: str) -> dict:
    """一個市的村里圖。合併計票的村里併成一個節點；2024 之後才改制、那年沒有票的里，照 AFTER 放回舊里的票，其他的併到隔壁人最多的里（大里分出來的，票還記在大里）。"""
    keys, rings, votes, parties = load(joined=True)
    old = president()[1]
    groups: dict = defaultdict(list)
    num: dict = {}
    for i, (c, t, n) in enumerate(keys):
        if c == name:
            v = votes[i]
            node = v[-1] if isinstance(v[-1], str) else AFTER.get((t, n), ([], n))[1]
            groups[t, node].append(i)
            num[t, node] = np.sum([old[name, t][x][:len(parties) + 3] for x in AFTER[t, n][0]], axis=0) if (t, n) in AFTER else np.array(v[:len(parties) + 3])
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
    every = sum(v[-1] for (c, _), t in old.items() if c == name for v in t.values())
    towns = sorted({t for t, _ in names})
    return {"names": names, "rings": [shape[n] for n in names], "town": [towns.index(t) for t, _ in names], "towns": towns, "lost": int(every - row[:, -1].sum()),
            "g": row[:, parties.index(PARTIES[0])], "k": row[:, parties.index(PARTIES[1])], "pop": row[:, -1]}


def tickets(name: str) -> list[dict]:
    return [r for rs in json.loads((DISTRICT / f"tickets_{CITIES[name]}.json").read_text(encoding="utf-8")).values() for r in rs]


def today(name: str, c: dict, seats: int) -> np.ndarray:
    """現在的選區：每個節點在第幾區（從 0 開始）。"""
    towns = {r["dept_code"]: norm(r["area_name"]) for r in first(RAW / "village" / "hist_2022-11-26" / f"profiles_{CITIES[name]}.json")}
    at: dict = {}
    for r in tickets(name):
        for v in norm(r["area_name"]).replace("売", "壳").split("、"):
            at.setdefault((town_key(name, towns[r["dept_code"]]), v), set()).add(int(r["area_code"]) - 1)
    was = {(t, node): olds for (t, _), (olds, node) in AFTER.items()}
    plan = []
    for t, n in c["names"]:
        got = set().union(*(at.get((t, v), set()) for v in was.get((t, n), n.split("、"))))
        if len(got) != 1:
            raise SystemExit(f"{name}{t}{n} 不知道在哪一個選區：{got}")
        plan.append(got.pop())
    if set(plan) != set(range(seats)):
        raise SystemExit(f"{name} 的選區不是 {seats} 個")
    return np.array(plan)


def walk(m: Map, g: np.ndarray, k: np.ndarray, plan: np.ndarray, rng, block: int, thin: int) -> tuple:
    """一條鏈往前走 block 步。亂數跟著鏈走，所以在哪個核心、什麼時候算，結果都一樣。"""
    s, cuts, moved, old = np.empty((block // thin, m.seats)), np.empty(block // thin), 0, None
    row, cut = None, 0
    for t in range(block):
        new = m.step(plan, rng)
        moved += new is not plan
        plan = new
        if t % thin == thin - 1:
            if plan is not old:  # 留在原地就不用重算
                old, row, cut = plan, shares(plan, g, k, m.seats), m.cuts(plan)
            s[t // thin], cuts[t // thin] = row, cut
    if not m.fine(plan):
        raise SystemExit("抽到不合法的畫法")
    return plan, rng, s, cuts, moved


def sample(m: Map, g: np.ndarray, k: np.ndarray, seed: int, block: int = BLOCK, most: int = MOST, thin: int = 1, pool=None) -> dict:
    """跑到收斂為止（每 block 步檢查一次，前 10% 不算）；跑了 most 步還沒收斂就停下來報錯。"""
    rngs = [np.random.default_rng([seed, ch]) for ch in range(CHAINS)]
    plans = [m.first(r) for r in rngs]
    S, C, moved = np.empty((CHAINS, 0, m.seats)), np.empty((CHAINS, 0)), 0
    while S.shape[1] * thin < most:
        jobs = [(m, g, k, plan, rng, block, thin) for plan, rng in zip(plans, rngs)]
        got = [f.result() for f in [pool.submit(walk, *x) for x in jobs]] if pool else [walk(*x) for x in jobs]
        plans, rngs, s, cuts, n = (list(x) for x in zip(*got))
        moved += sum(n)
        S, C = np.concatenate([S, np.array(s)], axis=1), np.concatenate([C, np.array(cuts)], axis=1)
        rows, steps = S.shape[1], S.shape[1] * thin
        out = {"S": S[:, rows // 10:], "cuts": C[:, rows // 10:], "moved": moved / CHAINS / steps, "steps": steps, "thin": thin}
        out["rhat"] = max(rhat(out["S"][:, :, j]) for j in range(m.seats))
        out["ess"] = min(ess(out["S"][:, :, j]) for j in range(m.seats))
        if out["rhat"] <= 1.01 and out["ess"] >= 1000:
            return out
    raise SystemExit(f"跑了 {most} 步還沒收斂：R-hat {out['rhat']:.4f}、有效樣本 {out['ess']:.0f}")


def summary(r: dict) -> dict:
    flat = r["S"].reshape(-1, r["S"].shape[2])
    n = flat.shape[1]
    return {"steps": r["steps"], "n": len(flat) * r["thin"], "moved": round(r["moved"], 3), "rhat": round(r["rhat"], 4), "ess": int(r["ess"]), "cuts": round(float(r["cuts"].mean()), 2),
            "band": [[round(float(q) * 100, 1) for q in np.quantile(flat[:, j], [.05, .5, .95])] for j in range(n)],
            "seats": {str(s): (np.bincount((flat + s / 100 > .5).sum(1), minlength=n + 1) / len(flat)).round(4).tolist() for s in SHIFT}}


def ready(name: str) -> tuple[dict, dict]:
    """一個市要輸出的基本資料，與三組條件各自要抽的東西（給 sample 的參數）。"""
    c = city(name)
    edges = edges_of(c["rings"])
    pieces = len(parts(len(c["names"]), edges))
    added = [["".join(c["names"][i]) for i in e] for e in link(c["rings"], edges, c["town"], [(c["towns"].index(a), c["towns"].index(b)) for a, b in ROADS.get(name, [])])]
    seats = len({r["area_code"] for r in tickets(name)})
    m, plan = Map(c["pop"], c["town"], edges, seats), today(name, c, seats)
    size, cuts = float(np.abs(np.bincount(plan, c["pop"], seats) / m.mean - 1).max()), m.cuts(plan)
    broken = [d + 1 for d in range(seats) if len(parts_in(m, plan, d)) > 1]
    base, mine = c["g"].sum() / (c["g"].sum() + c["k"].sum()), shares(plan, c["g"], c["k"], seats)
    print(f"{name} {seats} 席：{len(c['names'])} 個節點、{len(edges)} 條相鄰、原本 {pieces} 塊，補 {added}；沒算進去的選舉人 {c['lost']}；現在的選區人數最多差 {size:.1%}、切 {cuts} 刀、沒連成一塊的 {broken}", flush=True)
    wide = max(0.2, float(np.ceil(size * 100) / 100))
    out = {"seats": seats, "slack": SLACK, "wide_slack": wide, "splits": cuts + EXTRA, "chains": CHAINS, "base": round(float(base) * 100, 2), "nodes": len(c["names"]), "link": added, "lost": c["lost"],
           "now": {"share": [round(float(s) * 100, 1) for s in mine], "cuts": cuts, "size": round(size * 100, 1), "broken": broken, "seats": {str(s): int((mine + s / 100 > .5).sum()) for s in SHIFT}}}
    rules = (("main", SLACK, cuts + EXTRA, 1), ("loose", SLACK, 999, 2), ("wide", wide, cuts + EXTRA, 3))
    return out, {key: (Map(c["pop"], c["town"], edges, seats, slack, splits), c["g"], c["k"], seed, *LONG.get(name, ())) for key, slack, splits, seed in rules}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("city", nargs="*")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2), help="最多用幾個核心；1＝不開別的行程")
    o = ap.parse_args()
    file = {n: PARTS / f"{c}.json" for n, c in CITIES.items()}
    todo = sorted((n for n in o.city or CITIES if o.force or not file[n].exists()), key=lambda n: n not in LONG)  # 最久的新北市先跑
    # 每組 4 條鏈同時跑，所以同時跑（核心數 ÷ 4）組；等結果的是執行緒，計算在別的行程
    with (ProcessPoolExecutor(o.jobs) if o.jobs > 1 else nullcontext()) as pool, ThreadPoolExecutor(max(1, o.jobs // CHAINS)) as wait:
        plan = {n: ready(n) for n in todo}
        run = {n: {key: wait.submit(lambda a: summary(sample(*a, pool=pool)), a) for key, a in rules.items()} for n, (_, rules) in plan.items()}
        for n in todo:
            out = plan[n][0]
            for key, f in run[n].items():
                out[key] = f.result()
                print(n, key, {k: v for k, v in out[key].items() if k not in ("seats", "band")}, flush=True)
            slices.dump(file[n], out)
    done = {n: slices.read(f) for n, f in file.items() if f.exists()}
    OUT.write_text("window.REDRAW=" + json.dumps(done, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8", newline="\n")
    print("寫好", "、".join(done))


if __name__ == "__main__":
    main()
