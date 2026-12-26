"""Chấm điểm gợi ý hộp linh kiện trên ảnh thử (truth.json): một linh kiện thật được coi là "tìm thấy"
nếu có hộp gợi ý trùng với nó (IoU >= 0.3) hoặc gom đúng tập chân của nó.
Chạy: python tools/eval_suggest.py /tmp/img/sonde_xilinx_green"""
import json, sys
from pathlib import Path
import cv2
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.image.suggest import suggest


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0


def pins_in(box, pins):
    return {i for i, p in enumerate(pins) if box[0] <= p['x'] <= box[2] and box[1] <= p['y'] <= box[3]}


def evaluate(folder, verbose=True, corners='truth', params=None):
    folder = Path(folder)
    t = json.load(open(folder / 'truth.json'))
    top, bot = cv2.imread(str(folder / 'top.jpg')), cv2.imread(str(folder / 'bottom.jpg'))
    cs = t['corners']
    if corners == 'auto':
        from src.image.corners import find_corners
        cs = {'top': find_corners(top)[0], 'bottom': find_corners(bot)[0]}
    s = suggest(top, bot, cs, t['board_mm'], params)
    truth_pins = {c['ref']: {i for i, p in enumerate(t['pins']) if p['ref'] == c['ref']} for c in t['components']}
    found, used = 0, set()
    for c in t['components']:
        tp = truth_pins[c['ref']]
        for k, g in enumerate(s):
            if k in used:
                continue
            if iou(c['box'], g['box']) >= 0.3 or (tp and pins_in(g['box'], t['pins']) == tp):
                found += 1; used.add(k); break
    res = {'truth': len(t['components']), 'suggested': len(s), 'found': found, 'extra': len(s) - len(used),
           'recall': round(found / max(1, len(t['components'])), 3)}
    if verbose:
        print(folder.name, res)
    return res, s, t


if __name__ == '__main__':
    evaluate(sys.argv[1])
