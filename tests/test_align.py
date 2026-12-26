"""Kiểm thử căn mặt bottom theo mặt top bằng lỗ khoan, và nhận vệt chói."""
import json, sys
from pathlib import Path
import cv2
import numpy as np
import pytest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tools'))
import make_photos
from src.image.align import match_holes, rectify_pair
from src.image.segment import output_size, segment, rectify, DEFAULT_PARAMS

PPM = 15.0


def grid_holes():
    """Lỗ khoan kiểu DIP + điện trở rải khắp một bo 80 x 50 mm (đơn vị px)."""
    pts = [(20 + 2.54 * i, 15 + 7.62 * r) for r in range(2) for i in range(7)]
    pts += [(60 + 2.54 * i, 30 + 7.62 * r) for r in range(2) for i in range(4)]
    pts += [(10, 45), (20.16, 45), (70, 8), (75, 40), (5, 5)]
    return np.array(pts) * PPM


@pytest.mark.parametrize('shift_mm,rot_deg', [((1.4, -0.6), 0.8), ((-2.0, 1.1), -1.5), ((0.4, 0.3), 0.0)])
def test_match_holes_recovers_transform(shift_mm, rot_deg):
    top = grid_holes()
    c = top.mean(0)
    a = np.radians(rot_deg)
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    bot = (top - c) @ R.T + c + np.array(shift_mm) * PPM       # mặt bottom bị lệch
    rng = np.random.default_rng(0)
    bot += rng.normal(0, 0.5, bot.shape)
    M, info = match_holes(bot, top, PPM, extent=(80 * PPM, 50 * PPM))
    assert M is not None and info['applied']
    back = cv2.perspectiveTransform(bot.reshape(-1, 1, 2).astype(np.float32), M).reshape(-1, 2)
    assert np.abs(back - top).max() < 0.15 * PPM                   # sai số còn < 0,15 mm
    # dời ~ 2 mm: lớn hơn nửa bước chân 2,54 mm, ghép "lỗ gần nhất" ngây thơ sẽ ghép nhầm
    assert info['pairs'] == len(top)


def test_match_holes_skips_when_aligned_or_too_few():
    top = grid_holes()
    M, info = match_holes(top + 0.3, top, PPM)
    assert M is None and not info['applied']
    M, info = match_holes(top[:3], top[:3], PPM)
    assert M is None


def test_rectify_pair_aligns_bottom(tmp_path):
    make_photos.main(ROOT / 'data/boards/ecc83/gerber', tmp_path, style='green')
    t = json.load(open(tmp_path / 'truth.json'))
    top, bot = cv2.imread(str(tmp_path / 'top.jpg')), cv2.imread(str(tmp_path / 'bottom.jpg'))
    cs = {'top': t['corners']['top'], 'bottom': (np.array(t['corners']['bottom']) + [[25, 10], [18, 22], [30, 15], [20, 28]]).tolist()}
    W, H = output_size(cs['top'], t['board_mm'], PPM)
    p = {**DEFAULT_PARAMS, 'px_per_mm': PPM}

    def offset(flats):
        h = {s: np.array([(q['x'], q['y']) for q in segment(flats[s], p)['holes']]) for s in flats}
        D = np.linalg.norm(h['bottom'][:, None] - h['top'][None], axis=2)
        return np.median(D.min(1))

    f0, _ = rectify_pair(top, bot, cs, (W, H), p, align=False)
    f1, info = rectify_pair(top, bot, cs, (W, H), p)
    assert info['applied'] and offset(f0) > 3 and offset(f1) < 1.0


def test_glare_detected_only_when_present(tmp_path):
    for hard, expect in ((None, False), ('glare', True)):
        d = tmp_path / str(hard)
        make_photos.main(ROOT / 'data/boards/sonde_xilinx/gerber', d, style='green', hard=hard)
        t = json.load(open(d / 'truth.json'))
        W, H = output_size(t['corners']['top'], t['board_mm'], PPM)
        pct = max(segment(rectify(cv2.imread(str(d / f'{s}.jpg')), t['corners'][s], (W, H)))['glare_pct']
                  for s in ('top', 'bottom'))
        assert (pct > 0) == expect


def test_lowres_and_tilt_photos(tmp_path):
    make_photos.main(ROOT / 'data/boards/ecc83/gerber', tmp_path / 'lr', style='green', hard='lowres')
    assert cv2.imread(str(tmp_path / 'lr' / 'top.jpg')).shape[:2] == (1200, 1600)
    make_photos.main(ROOT / 'data/boards/ecc83/gerber', tmp_path / 'tl', style='green', hard='tilt')
    c = np.array(json.load(open(tmp_path / 'tl' / 'truth.json'))['corners']['top'])
    sides = [np.linalg.norm(c[i] - c[(i + 1) % 4]) for i in range(4)]
    assert max(sides[0] / sides[2], sides[2] / sides[0], sides[1] / sides[3], sides[3] / sides[1]) > 1.15


def test_lowres_photo_pads_recovered(tmp_path):
    """Ảnh nhỏ, mờ: vành pad mảnh bị phép mở xoá – phải được dựng lại quanh lỗ khoan."""
    import eval_photos
    make_photos.main(ROOT / 'data/boards/ecc83/gerber', tmp_path, style='green', hard='lowres')
    _, res, _, _ = eval_photos.evaluate(tmp_path, verbose=False)
    assert res['pins_found'] == res['pins_truth'] and res['f1'] >= 0.85


def test_small_offset_not_aligned():
    top = grid_holes()
    M, info = match_holes(top + 0.15 * PPM, top, PPM)          # lệch 0,2 mm: không cần căn
    assert M is None and info['reason'] == 'hai mặt đã khớp sẵn'
