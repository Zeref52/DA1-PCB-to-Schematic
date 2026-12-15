"""Chấm điểm phần xử lý ảnh trên ảnh giả lập (có đáp án truth.json).

Chạy:  python tools/eval_photos.py /tmp/img/ecc83
"""
import json, sys, time
from itertools import combinations
from pathlib import Path
import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.image.analyze import analyze, route_text


def evaluate(folder, params=None, verbose=True):
    folder = Path(folder)
    t = json.load(open(folder / 'truth.json'))
    top, bot = cv2.imread(str(folder / 'top.jpg')), cv2.imread(str(folder / 'bottom.jpg'))
    t0 = time.time()
    r = analyze(top, bot, t['corners'], t['components'], t['board_mm'], params)
    dt = time.time() - t0
    W, H, ppm = r['board']['width_px'], r['board']['height_px'], r['board']['px_per_mm']
    det = r['pins']
    match = {}
    for i, tp in enumerate(t['pins']):
        tx, ty = tp['x'] * W, tp['y'] * H
        d = [np.hypot(q['x'] - tx, q['y'] - ty) for q in det]
        j = int(np.argmin(d)) if d else -1
        if j >= 0 and d[j] < 1.0 * ppm:
            match[i] = j
    used = set(match.values())
    tp_, fp_, fn_ = 0, 0, 0
    for a, b in combinations(match, 2):
        same_t = t['pins'][a]['net'] == t['pins'][b]['net']
        same_d = det[match[a]]['net'] == det[match[b]]['net'] and det[match[a]]['net'] != 'NC'
        tp_ += same_t and same_d
        fp_ += (not same_t) and same_d
        fn_ += same_t and not same_d
    prec = tp_ / (tp_ + fp_) if tp_ + fp_ else 1.0
    rec = tp_ / (tp_ + fn_) if tp_ + fn_ else 1.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    comp_ok = sum(det[j]['ref'] == t['pins'][i]['ref'] for i, j in match.items())
    num_ok = sum(det[j]['ref'] == t['pins'][i]['ref'] and str(det[j]['number']) == str(t['pins'][i]['pin'])
                 for i, j in match.items())
    res = {'pins_truth': len(t['pins']), 'pins_found': len(match), 'pins_extra': len(det) - len(used),
           'precision': round(prec, 3), 'recall': round(rec, 3), 'f1': round(f1, 3),
           'component_acc': round(comp_ok / max(len(match), 1), 3),
           'pin_number_acc': round(num_ok / max(len(match), 1), 3),
           'nets': len(r['nets']), 'islands': len(r['islands']), 'vias': len(r['vias']), 'time_s': round(dt, 2)}
    if verbose:
        print(folder.name, res)
    return r, res, t, match


if __name__ == '__main__':
    r, res, t, match = evaluate(sys.argv[1])
    for n in r['nets'][:5]:
        print(n['name'], n['pins'], '|', route_text(n))
