"""Vẽ ảnh chú thích cho từng mặt bo: tô màu đảo đồng theo net, ghi số đảo (T1/B1…),
khung và tên linh kiện, số chân, số via."""
import colorsys
import cv2
import numpy as np


def net_colors(nets):
    out = {}
    for k, n in enumerate(nets):
        h = (k * 0.618034) % 1.0
        r, g, b = colorsys.hsv_to_rgb(h, 0.85, 1.0)
        out[n['name']] = (int(b * 255), int(g * 255), int(r * 255))
    return out


def _text(img, s, org, scale, color=(255, 255, 255), thick=1):
    cv2.putText(img, s, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), thick + 2, cv2.LINE_AA)
    cv2.putText(img, s, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, thick, cv2.LINE_AA)


def overlay(result, side, highlight=None):
    """Ảnh BGR chú thích cho mặt `side` ('top' / 'bottom'), nhìn từ mặt trên.
    highlight: tên net cần làm nổi bật (các net khác bị làm mờ)."""
    sd = result['_sides'][side]
    img = sd['img'].copy()
    ppm = result['board']['px_per_mm']
    base = (img * 0.45).astype(np.uint8)
    col = net_colors(result['nets'])
    layer = base.copy()
    for isl in result['islands']:
        if isl['side'] != side:
            continue
        c = col.get(isl['net'], (160, 160, 160))
        if highlight and isl['net'] != highlight:
            c = tuple(int(v * 0.3) for v in c)
        layer[sd['lab'] == isl['label']] = c
    img = cv2.addWeighted(base, 0.35, layer, 0.65, 0)
    fs = max(0.35, ppm / 30)
    for isl in result['islands']:
        if isl['side'] == side:
            _text(img, isl['id'], (int(isl['x']) - 8, int(isl['y']) + 5), fs * 1.1, (255, 255, 255), 1)
    for c in result['components']:
        x0, y0, x1, y1 = map(int, c['box'])
        cv2.rectangle(img, (x0, y0), (x1, y1), (0, 220, 255), 1)
        _text(img, c['ref'], (x0 + 2, max(12, y0 - 4)), fs * 1.2, (0, 230, 255), 1)
    for q in result['pins']:
        if side not in q['sides'] and not q['tht']:
            continue
        x, y = int(q['x']), int(q['y'])
        cv2.circle(img, (x, y), max(2, int(0.35 * ppm)), (255, 255, 255), 1)
        _text(img, str(q['number']), (x + 4, y - 4), fs * 0.9, (255, 255, 160), 1)
    for v in result['vias']:
        x, y = int(v['x']), int(v['y'])
        cv2.circle(img, (x, y), max(2, int(v['r'])), (255, 0, 255), 1)
        _text(img, v['id'], (x + 4, y + 10), fs * 0.8, (255, 120, 255), 1)
    return img


def to_png_b64(img):
    import base64
    ok, buf = cv2.imencode('.png', img)
    return base64.b64encode(buf.tobytes()).decode()


def to_jpg_b64(img, q=88):
    import base64
    ok, buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, q])
    return base64.b64encode(buf.tobytes()).decode()
