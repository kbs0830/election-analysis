"""村里層級的群聚檢定（2024 總統，民進黨與國民黨得票率）→ dist/village-lisa.json

方法跟鄉鎮版（spatial_econ.py）一樣：Local Moran、條件式置換 99,999 次、雙尾 p ≤ 0.05，再對全台所有村里一起做 Benjamini–Hochberg 校正（q ≤ 0.05）。
相鄰＝共用界線頂點；沒有陸地鄰居的取最近 3 個村里。合併計票、當年沒有資料的村里不列入。單核心約 5 分鐘。
格式：{perms, n, count: [[民進黨校正前, 校正後], [國民黨…]], towns: {縣市: {鄉鎮鍵: [民進黨字串, 國民黨字串]}}}，
字串一個字一個村里（順序同村里頁：名稱排序）：H L h l ＝高高／低低／自己高周圍低／自己低周圍高且校正後仍顯著，校正後不顯著的換成 A B a b，. ＝不明顯，- ＝沒有資料。
用法：python src/build_village_lisa.py
"""
import numpy as np

import slices
from build_village_site import place, president
from paths import ROOT
from spatial_econ import LISA_PERMS, PARTIES, fdr, lisa, weights

GEO = ROOT / "dist" / "village-geo"
OUT = ROOT / "dist" / "village-lisa.json"
CODE = {"HH": "HA", "LL": "LB", "HL": "ha", "LH": "lb"}  # 類型 → 校正後仍顯著、只有校正前顯著


def points(ring: list[int]) -> np.ndarray:
    return np.cumsum(np.asarray(ring).reshape(-1, 2), axis=0)


def load(joined: bool = False) -> tuple[list[tuple[str, str, str]], list, list, list[str]]:
    """→ (村里鍵, 環, [各候選人得票, 有效票, 投票數, 選舉人數], 候選人政黨)。
    合併計票的村里沒有自己的數字：joined 時每個成員都放合併後的數字、最後多一項合併名稱，不然放 0。"""
    cands, pres = president()
    keys, rings, votes = [], [], []
    for county, code in slices.COUNTY_CODE.items():
        for tk, shapes in slices.read(GEO / f"{code}.json")["towns"].items():
            names = sorted(shapes)
            got, _ = place(pres[county, tk], names)
            for n, g in zip(names, got):
                keys.append((county, tk, n))
                rings.append([points(r) for r in shapes[n]])
                votes.append(g if g and (joined or len(g) == len(cands) + 3) else [0] * (len(cands) + 3))
    return keys, rings, votes, [p for _, p in cands]


def main() -> None:
    keys, rings, votes, parties = load()
    votes = np.array(votes, float)
    have = np.flatnonzero(votes[:, -3] > 0)
    sub = [rings[i] for i in have]
    near = weights(sub, np.array([np.concatenate(r).mean(0) for r in sub]))
    X = np.array([votes[have, parties.index(p)] / votes[have, -3] for p in PARTIES])
    kind, p = lisa(X, near, np.random.default_rng(0))
    text = np.full((2, len(keys)), "-")
    count = []
    for j in range(2):
        raw, ok = p[j] <= 0.05, fdr(p[j])
        text[j, have] = [CODE[k][0 if o else 1] if r else "." for k, r, o in zip(kind[j], raw, ok)]
        count.append([int(raw.sum()), int(ok.sum())])
    towns: dict = {}
    for i, (c, t, _) in enumerate(keys):
        pair = towns.setdefault(c, {}).setdefault(t, ["", ""])
        for j in range(2):
            pair[j] += text[j, i]
    slices.dump(OUT, {"perms": LISA_PERMS, "n": len(have), "count": count, "towns": towns})
    print(f"{len(have)} 個村里（{len(keys) - len(have)} 個沒有自己的數字），平均 {np.mean([len(n) for n in near]):.1f} 個鄰居；校正前→後：{count}")


if __name__ == "__main__":
    main()
