"""界線：合併鄉鎮成縣市、洞的歸屬。"""
import numpy as np

import shp


def sq(x0, y0, x1, y1, hole=False):
    r = np.array([[x0, y0], [x0, y1], [x1, y1], [x1, y0], [x0, y0]], float)  # 順時針＝外環
    return r[::-1] if hole else r


def test_dissolve_drops_the_shared_border():
    out = shp.dissolve([sq(0, 0, 1, 1), sq(1, 0, 2, 1)])
    assert len(out) == 1 and shp.area2(out[0]) == -4 and out[0].max(0).tolist() == [2, 1]


def test_dissolve_keeps_an_enclosed_hole():
    ring = [sq(x, y, x + 1, y + 1) for x in range(3) for y in range(3) if (x, y) != (1, 1)]
    out = sorted(shp.dissolve(ring), key=shp.area2)
    assert [shp.area2(r) for r in out] == [-18, 2]


def test_hole_belongs_to_the_smallest_outer_ring():
    g = shp.geometry([sq(0, 0, 10, 10), sq(20, 0, 22, 2), sq(4, 4, 5, 5, hole=True)])
    assert [len(p) for p in g["coordinates"]] == [2, 1]


def test_centroid_ignores_vertex_density():
    r = np.array([[0, 0], [0, 1], [0, 2], [0, 3], [0, 4], [4, 4], [4, 0], [0, 0]], float)
    assert shp.centroid([r, sq(9, 9, 10, 10)]) == (2, 2)
