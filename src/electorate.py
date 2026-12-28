"""兩張選票能不能直接相減：選民範圍不同就擋下來。

政黨票含原住民選民，區域立委與區域議員不含；台東、花蓮的政黨票有效票因此多三到四成，
相減會變成假的「個人票」（#75 第一版就是這樣錯的）。凡是跨兩張票比較的統計，都要先過這裡。
"""
FAR = 1.1  # 有效票差超過一成就不能比；5% 與 20% 的結論相同（見 README）


def alike(a: float, b: float) -> bool:
    """兩張票在同一個地方的有效票差不多。"""
    return a > 0 and b > 0 and max(a, b) / min(a, b) <= FAR


def require(places) -> int:
    """places：[(名稱, 甲票有效票, 乙票有效票)]，要拿來相減的每一個地方。有一個不能比就停，回傳地方數。"""
    places = list(places)
    if bad := [f"{n}（{a:,.0f}／{b:,.0f}）" for n, a, b in places if not alike(a, b)]:
        raise SystemExit(f"兩張票的選民範圍不同，不能相減：{len(bad)} 個，例如 {'、'.join(bad[:5])}")
    if not places:
        raise SystemExit("沒有任何地方可以比，檢查等於沒有做")
    return len(places)
