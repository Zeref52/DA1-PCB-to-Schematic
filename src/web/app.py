"""API cho front end.
- POST /api/analyze          : file .zip Gerber -> netlist + schematic (nhánh Gerber)
- POST /api/find-corners     : 1–2 ảnh -> gợi ý 4 góc bo cho mỗi ảnh
- POST /api/rectify          : 2 ảnh + 4 góc bo -> ảnh đã nắn thẳng (để người dùng khoanh linh kiện)
- POST /api/suggest-components : 2 ảnh + 4 góc -> các hộp linh kiện gợi ý (gom chân theo quy luật footprint)
- POST /api/analyze-images   : 2 ảnh + 4 góc + hộp linh kiện -> netlist, đảo đồng, via, đường đi, schematic có dây
- POST /api/relabel          : kết quả phân tích (JSON) + tên net gắn theo chân -> net, schematic, netlist, cảnh báo mới
                               (đổi tên nhanh, không phải xử lý lại ảnh)
"""
import tempfile, zipfile
from pathlib import Path
from flask import Flask, request, jsonify
from src.core.loader import load_board
from src.core.netlist import extract_netlist
from src.core.evaluate import ground_truth, score, component_truth, component_accuracy
from src.schematic.render import render_svg
from src.schematic.wired import render_wired_svg, from_image_result, from_gerber_result
import json
import cv2
import numpy as np
from src.image.analyze import analyze as analyze_photos, route_text
from src.image.segment import DEFAULT_PARAMS, rectify, output_size, segment, apply_edits
from src.image.render import overlay, to_jpg_b64
from src.image.corners import find_corners
from src.image.align import rectify_pair
from src.image.suggest import suggest as suggest_components
from src.core import export as kexport
from src.core.check import check_nets, apply_net_labels, from_gerber

app = Flask(__name__)

from flask import render_template

@app.get('/')
def index():
    return render_template('index.html')

@app.post('/api/analyze')
def analyze():
    f = request.files.get('file')
    if not f or not f.filename.lower().endswith('.zip'):
        return jsonify(error='Hãy tải lên 1 file .zip chứa Gerber + drill (+ .pos)'), 400
    with tempfile.TemporaryDirectory() as tmp:
        zipfile.ZipFile(f.stream).extractall(tmp)
        try:
            board = load_board(Path(tmp))
            result = extract_netlist(board)
        except Exception as e:
            return jsonify(error=str(e)), 422
        layers = {'top': board['top'], 'bottom': board['bottom']}
        truth = ground_truth(layers)
        if truth:                                   # chỉ chấm điểm khi Gerber có kèm đáp án (netlist attributes)
            result['score'] = score(result, truth)
            result['score']['component_accuracy'] = component_accuracy(result, component_truth(layers))
        else:
            result['score'] = None
        result['schematic_svg'] = render_svg(result)
        result['schematic_wired_svg'] = render_wired_svg(*from_gerber_result(result))
        result['kicad_netlist'] = kexport.from_gerber_result(result, f.filename)
        result['checks'] = check_nets(from_gerber(result))
        result['layers_svg'] = {'top': str(board['top'].to_svg()), 'bottom': str(board['bottom'].to_svg())}
    return jsonify(result)


# ----------------------------------------------------------------------------- nhánh ảnh chụp
@app.get('/image')
def image_page():
    return render_template('image.html')


def _read_images():
    imgs = {}
    for side in ('top', 'bottom'):
        f = request.files.get(side)
        if f and f.filename:
            data = np.frombuffer(f.read(), np.uint8)
            img = cv2.imdecode(data, cv2.IMREAD_COLOR)
            if img is None:
                raise ValueError(f'Không đọc được ảnh {side}')
            imgs[side] = img
    return imgs


def _meta():
    try:
        return json.loads(request.form.get('meta', '{}'))
    except json.JSONDecodeError:
        raise ValueError('Trường meta không phải JSON hợp lệ')


@app.post('/api/find-corners')
def api_find_corners():
    """Tự tìm 4 góc bo trên từng ảnh gửi lên (gợi ý, người dùng kiểm tra và chỉnh lại)."""
    try:
        imgs = _read_images()
        if not imgs:
            return jsonify(error='Hãy chọn ảnh trước'), 400
        out = {}
        for side, img in imgs.items():
            c, score = find_corners(img)
            out[side] = {'corners': c, 'score': score}
        return jsonify(out)
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except Exception as e:
        return jsonify(error=f'Lỗi tìm góc: {e}'), 422


@app.post('/api/rectify')
def api_rectify():
    """Nắn thẳng ảnh theo 4 góc, trả ảnh JPEG base64 (mặt bottom đã lật để trùng toạ độ mặt top)."""
    try:
        imgs, meta = _read_images(), _meta()
        corners, board_mm = meta.get('corners', {}), meta.get('board_mm')
        ppm = (meta.get('params') or {}).get('px_per_mm', DEFAULT_PARAMS['px_per_mm'])
        ref = corners.get('top') or corners.get('bottom')
        if not imgs or not ref:
            return jsonify(error='Cần ảnh và 4 góc bo'), 400
        W, H = output_size(ref, board_mm, ppm)
        out = {'width': W, 'height': H}
        prm0 = {**DEFAULT_PARAMS, **(meta.get('params') or {}), 'px_per_mm': ppm if board_mm else W / 100.0}
        flats, out['align'] = rectify_pair(imgs.get('top'), imgs.get('bottom'), corners, (W, H), prm0)
        for side, flat in flats.items():
            out[side] = to_jpg_b64(flat)
            prm = dict(prm0)
            comps = meta.get('components') or []
            prm['_boxes'] = [[min(c['box'][0], c['box'][2]) * W, min(c['box'][1], c['box'][3]) * H,
                              max(c['box'][0], c['box'][2]) * W, max(c['box'][1], c['box'][3]) * H] for c in comps]
            seg = segment(flat, prm)
            mask = apply_edits(seg['copper'], (meta.get('edits') or {}).get(side))
            out[side + '_mask'] = to_jpg_b64(mask)
            out[side + '_info'] = {'channel': seg['channel'], 'contrast': round(seg['contrast'], 1),
                                   'glare_pct': seg['glare_pct']}
        return jsonify(out)
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except Exception as e:
        return jsonify(error=f'Lỗi xử lý ảnh: {e}'), 422


@app.post('/api/suggest-components')
def api_suggest_components():
    """Gợi ý hộp linh kiện (nét đứt trên giao diện); người dùng đặt tên thật, xoá hoặc sửa."""
    try:
        imgs, meta = _read_images(), _meta()
        corners = meta.get('corners', {})
        if not imgs or not (corners.get('top') or corners.get('bottom')):
            return jsonify(error='Cần ảnh và 4 góc bo'), 400
        s = suggest_components(imgs.get('top'), imgs.get('bottom'), corners, meta.get('board_mm'),
                               meta.get('params'), meta.get('components'))
        return jsonify(suggestions=s)
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except Exception as e:
        return jsonify(error=f'Lỗi gợi ý linh kiện: {e}'), 422


@app.post('/api/analyze-images')
def api_analyze_images():
    try:
        imgs, meta = _read_images(), _meta()
        if not imgs:
            return jsonify(error='Hãy tải lên ít nhất một ảnh (top/bottom)'), 400
        r = analyze_photos(imgs.get('top'), imgs.get('bottom'), meta.get('corners', {}),
                           meta.get('components', []), meta.get('board_mm'), meta.get('params'), meta.get('edits'))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except Exception as e:
        return jsonify(error=f'Lỗi xử lý ảnh: {e}'), 422
    r = apply_net_labels(r, meta.get('net_labels'))
    out = _finish(r)
    out['images'] = {side: to_jpg_b64(sd['img']) for side, sd in r['_sides'].items()}
    out['overlays'] = {side: to_jpg_b64(overlay(r, side)) for side in r['_sides']}
    return _json(out)


def _json(out):
    return app.response_class(json.dumps(out, ensure_ascii=False, default=float), mimetype='application/json')


def _finish(r):
    """Phần kết quả phụ thuộc tên net: đường đi dạng chữ, schematic, netlist KiCad, cảnh báo kiểm tra."""
    out = {k: v for k, v in r.items() if not k.startswith('_')}
    for n in out['nets']:
        n['route_text'] = route_text(n)
    out['schematic_wired_svg'] = render_wired_svg(*from_image_result(r))
    out['kicad_netlist'] = kexport.from_image_result(r, 'anh chup bo mach')
    out['checks'] = check_nets(r)
    return out


@app.post('/api/relabel')
def api_relabel():
    """Đổi tên net (gắn tên vào chân, ví dụ {"U1.7": "GND"}) trên kết quả đã phân tích, không xử lý lại ảnh."""
    body = request.get_json(silent=True) or {}
    res = body.get('result') or {}
    if not all(k in res for k in ('components', 'pins', 'nets')):
        return jsonify(error='Thiếu kết quả phân tích (components, pins, nets)'), 400
    try:
        r = apply_net_labels({k: res.get(k, []) for k in ('components', 'pins', 'islands', 'vias', 'nets', 'bridges')},
                             body.get('net_labels'))
        out = _finish(r)
    except (KeyError, TypeError) as e:
        return jsonify(error=f'Kết quả phân tích không hợp lệ: {e}'), 400
    return _json({k: out[k] for k in ('nets', 'pins', 'islands', 'vias', 'schematic_wired_svg', 'kicad_netlist', 'checks')})


if __name__ == '__main__':
    app.run(debug=True)