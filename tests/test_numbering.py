"""Kiểm thử đánh số chân: đế tròn có khoảng trống, chân 1 có/không có dấu hiệu."""
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.image.analyze import number_pins

PPM = 15.0


def pads(pts, rects=None):
    return [{'x': x * PPM, 'y': y * PPM, 'rect': (rects or {}).get(i, 0.78), 'area': 100} for i, (x, y) in enumerate(pts)]


def test_noval_socket_starts_after_gap():
    # đế noval: 9 chân cách nhau 36°, vị trí thứ 10 bỏ trống; chân 1 nằm ngay sau chỗ trống
    for rot in (0, 50, 133, 250):
        ang = np.radians(rot - np.arange(10) * 36.0)      # giảm góc = chiều đánh số trên màn hình
        pts = [(20 + 6 * np.cos(a), 20 + 6 * np.sin(a)) for a in ang[:9]]   # bỏ vị trí thứ 10
        order = number_pins(pads(pts), PPM)
        assert order[:3] == [0, 1, 2], (rot, order)


def test_square_pad_wins_and_is_reported():
    pts = [(10, 10), (20.16, 10)]
    info = {}
    assert number_pins(pads(pts, {1: 0.97}), PPM, info=info)[0] == 1 and info['guessed'] is False
    info = {}
    number_pins(pads(pts), PPM, info=info)
    assert info['guessed'] is True


def test_dip_u_shape():
    pts = [(10 + 2.54 * i, 10) for i in range(4)] + [(10 + 2.54 * i, 17.62) for i in range(4)]
    order = number_pins(pads(pts, {0: 0.97}), PPM)
    assert order == [0, 1, 2, 3, 7, 6, 5, 4]
