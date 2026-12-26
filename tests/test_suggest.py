"""Kiểm thử gợi ý hộp linh kiện: luật gom chân trên dữ liệu tự dựng và độ phủ trên ảnh thử."""
import sys
from pathlib import Path
import numpy as np
import pytest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tools'))
from src.image.suggest import group_pins, combine, boxes

PPM = 10.0


def pins_mm(pts):
    return [{'x': x * PPM, 'y': y * PPM, 'r': 0.8 * PPM, 'rect': 0.78} for x, y in pts]


def kinds(groups, pins):
    return sorted((g['kind'], len(g['pins'])) for g in groups)


def test_dip_header_resistor_ring():
    pts = [(10 + 2.54 * i, 10) for i in range(7)] + [(10 + 2.54 * i, 17.62) for i in range(7)]   # DIP-14
    pts += [(10 + 2.54 * i, 30) for i in range(5)]                                               # header 1x5
    pts += [(40, 10), (50.16, 10)]                                                               # điện trở 10,16 mm
    pts += [(60 + 6 * np.cos(a), 30 + 6 * np.sin(a)) for a in np.radians(np.arange(9) * 36)]    # đế noval 9 chân
    g = group_pins(pins_mm(pts), PPM)
    assert kinds(g, pts) == [('J', 5), ('R', 2), ('U', 9), ('U', 14)]


def test_stacked_resistors_pair_along_leads():
    # 4 điện trở xếp song song cách nhau 3,3 mm: không được ghép theo chiều dọc
    pts = [(p, 5 + 3.3 * k) for k in range(4) for p in (10, 20.16)]
    g = group_pins(pins_mm(pts), PPM)
    assert len(g) == 4
    for x in g:
        a, b = (pts[i] for i in x['pins'])
        assert abs(a[1] - b[1]) < 0.01 and x['kind'] == 'R'


def test_no_pin_between_pair():
    # ba chân thẳng hàng cách 7,62 mm: cặp ngoài cùng bị chặn vì có chân ở giữa
    pts = [(0, 0), (7.62, 0), (15.24, 0), (30, 0)]
    for x in group_pins(pins_mm(pts), PPM):
        assert set(x['pins']) != {0, 2}


def test_boxes_cover_pins():
    pts = [(10, 10), (20.16, 10)]
    p = pins_mm(pts)
    b = boxes(group_pins(p, PPM), p, 400, 300, PPM)
    assert len(b) == 1 and b[0]['ref'] == 'R?1' and b[0]['suggested']
    x0, y0, x1, y1 = b[0]['box']
    assert x0 * 400 < 100 < 201.6 < x1 * 400 and y0 * 300 < 100 < y1 * 300


def test_combine_without_evidence_equals_geometry():
    p = pins_mm([(10, 10), (20.16, 10), (40, 10), (40, 17.62)])
    assert kinds(combine(p, {}, PPM), p) == [('R', 2), ('R', 2)]


@pytest.mark.parametrize('style', ['green', 'bare', 'populated'])
def test_recall_on_photos(tmp_path, style):
    import make_photos, eval_suggest
    make_photos.main(ROOT / 'data/boards/ecc83/gerber', tmp_path, style=style)
    res, _, _ = eval_suggest.evaluate(tmp_path, verbose=False)
    assert res['recall'] >= 0.9 and res['extra'] <= 2
