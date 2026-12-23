"""地圖與圖表的可讀性（GitHub issue 4）。"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import PathPatch

import charts
from datasets import PARTY_COLOR
from map_mayor import area_path, shade


def test_every_party_shade_is_readable():
    for party, color in PARTY_COLOR.items():
        for margin in range(0, 41):
            fill = shade(color, margin)
            assert charts.contrast(charts.text_on(fill), fill) >= 4.5, (party, margin)


def test_hole_is_not_filled():
    def sq(a, b):
        return np.array([[a, a], [b, a], [b, b], [a, b], [a, a]], float)

    fig = plt.figure(figsize=(1, 1), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.axis("off")
    ax.set(xlim=(0, 10), ylim=(0, 10))
    ax.add_patch(PathPatch(area_path([sq(0, 10), sq(4, 6)]), facecolor="black"))  # 洞跟外環同方向給進來也要挖空
    fig.canvas.draw()
    px = np.asarray(fig.canvas.buffer_rgba())[..., 0]
    plt.close(fig)
    assert px[10, 10] == 0 and px[50, 50] == 255
