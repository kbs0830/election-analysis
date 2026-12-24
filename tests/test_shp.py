"""界線：合併鄉鎮成縣市、洞的歸屬。"""
import numpy as np

import geo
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


def test_centroid_of_a_flat_ring_is_the_vertex_mean():
    assert shp.centroid([np.array([[0, 0], [2, 2], [4, 4], [0, 0]], float)]) == (2, 2)


def test_hole_is_matched_by_shape_not_by_bounding_box():
    c = np.array([[0, 0], [0, 10], [10, 10], [10, 9], [1, 9], [1, 1], [10, 1], [10, 0], [0, 0]], float)  # C 字形，外框包得住旁邊那塊的洞
    g = shp.geometry([c, sq(2, 2, 30, 8), sq(4, 4, 5, 5, hole=True)])
    assert [len(p) for p in g["coordinates"]] == [1, 2]


def test_dissolve_splits_at_touching_corners():
    out = shp.dissolve([sq(x, y, x + 1, y + 1) for x, y in ((1, 0), (0, 1), (2, 1), (1, 2))])  # 四格只在角落相碰
    assert [shp.area2(r) for r in out] == [-2] * 4


def test_simplified_neighbours_share_the_same_border():
    wave = [[1 + 0.05 * (i % 3), i / 10] for i in range(11)]
    left = np.array([[0, 0], [0, 1], *wave[::-1], [0, 0]], float)
    right = np.array([*wave, [2, 1], [2, 0.5], [2, 0], wave[0]], float)
    lake = sq(0.3, 0.3, 0.6, 0.6)  # 被左邊整個包住
    g = {"左": shp.geometry([left, lake[::-1]]), "右": shp.geometry([right]), "湖": shp.geometry([lake])}
    for tol in (0.02, 0.2):
        s = geo.simplify(g, tol, 0)
        a, b = ({tuple(p) for p in s[k]["rings"][0].tolist() if 0.9 < p[0] < 1.2} for k in "左右")
        assert a == b and len(a) < 11
        assert {tuple(p) for p in s["左"]["holes"][0].tolist()} == {tuple(p) for p in s["湖"]["rings"][0].tolist()}
