"""Kiểm thử nhánh ảnh: tạo ảnh giả lập từ Gerber (có đáp án) cho 3 kiểu bo rồi chấm điểm.
Chạy: pytest -q"""
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tools'))
import make_photos
from eval_photos import evaluate

CASES = [  # kiểu bo, bo mẫu, F1 tối thiểu, tỷ lệ chân tìm được tối thiểu
    ('green', 'ecc83', 0.99, 1.0), ('green', 'sonde_xilinx', 0.9, 1.0),
    ('bare', 'ecc83', 0.99, 0.85), ('bare', 'sonde_xilinx', 0.99, 0.65),        # bo trần: pad dán trùng màu đường mạch
    ('populated', 'ecc83', 0.9, 1.0), ('populated', 'sonde_xilinx', 0.9, 0.85),  # thân linh kiện che bớt pad
]


@pytest.mark.parametrize('style,board,min_f1,min_found', CASES)
def test_photo_pipeline(tmp_path, style, board, min_f1, min_found):
    make_photos.main(ROOT / 'data/boards' / board / 'gerber', tmp_path, style=style)
    r, res, t, match = evaluate(tmp_path, verbose=False)
    assert res['pins_found'] >= min_found * res['pins_truth']
    assert res['precision'] == 1.0                      # không nối nhầm net
    assert res['f1'] >= min_f1
    assert res['component_acc'] >= 0.85


def test_pin1_and_edits(tmp_path):
    """Chọn chân 1 bằng tay đánh số đúng đế tròn U1; nét cọ xoá cắt mạch làm tăng số net."""
    import json, cv2, numpy as np
    from src.image.analyze import analyze
    make_photos.main(ROOT / 'data/boards/ecc83/gerber', tmp_path)
    t = json.load(open(tmp_path / 'truth.json'))
    top, bot = cv2.imread(str(tmp_path / 'top.jpg')), cv2.imread(str(tmp_path / 'bottom.jpg'))
    comps = [dict(c) for c in t['components']]
    p1 = next(p for p in t['pins'] if p['ref'] == 'U1' and p['pin'] == '1')
    next(c for c in comps if c['ref'] == 'U1')['pin1'] = [p1['x'], p1['y']]
    r = analyze(top, bot, t['corners'], comps, t['board_mm'])
    W, H = r['board']['width_px'], r['board']['height_px']
    for tp in (p for p in t['pins'] if p['ref'] == 'U1'):
        q = min(r['pins'], key=lambda q: np.hypot(q['x'] - tp['x'] * W, q['y'] - tp['y'] * H))
        assert str(q['number']) == tp['pin']
    cut = {'bottom': [{'mode': 'erase', 'r': 6, 'points': [[0, H / 2], [W, H / 2]]}]}
    r2 = analyze(top, bot, t['corners'], comps, t['board_mm'], edits=cut)
    assert len(r2['nets']) > len(r['nets'])
