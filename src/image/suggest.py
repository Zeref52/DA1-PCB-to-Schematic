"""Gợi ý hộp linh kiện tự động từ vị trí các chân trên ảnh đã nắn thẳng.

Ý tưởng: footprint linh kiện tuân theo quy luật hình học, nên có thể gom chân thành linh kiện:
 1. Hàng chân: các chân thẳng hàng, cách đều một bước chuẩn (2,54 / 2,0 / 1,27 mm; 1,385 mm cho
    connector cạnh bo có chân xen kẽ hai mặt). Hàng ≥ 3 chân.
 2. Hai hàng song song, cùng số chân, cách nhau 7,62 / 10,16 / 15,24 mm và thẳng đầu nhau → IC hai
    hàng chân (DIP) → "U?". Hàng còn lại → connector/header → "J?".
 3. Nhóm ≥ 5 chân nằm trên một đường tròn → đế tròn (đèn, IC vỏ tròn) → "U?".
 4. Các chân còn lại ghép cặp "láng giềng gần nhất của nhau" trong khoảng 2–26 mm → linh kiện
    2 chân: khoảng cách ≥ 7 mm đoán là điện trở "R?", ngắn hơn đoán là tụ "C?".
 5. Chân lẻ còn lại (lỗ bắt vít, điểm đo) không gợi ý.
Đây chỉ là gợi ý: người dùng đặt tên thật, xoá hoặc sửa hộp trên giao diện.
"""
import numpy as np
import cv2

from .segment import DEFAULT_PARAMS, rectify, output_size, segment
from .analyze import _pads
from .align import rectify_pair

PITCHES = (2.54, 2.0, 1.27, 1.385, 1.5)
DIP_GAPS = (7.62, 10.16, 15.24)


def detect_pins(flats, ppm, params=None, evidence=None):
    """flats: {'top': ảnh phẳng, 'bottom': ảnh phẳng (đã lật)}. Trả về danh sách chân {x, y (px), r, rect}.
    evidence (dict, tuỳ chọn): được điền mặt nạ "in lụa + thân linh kiện" của từng mặt."""
    p = {**DEFAULT_PARAMS, **(params or {}), 'px_per_mm': ppm}
    pins, holes = [], []
    for side, img in flats.items():
        h, w = img.shape[:2]
        seg = segment(img, {**p, '_boxes': [[0, 0, w, h]]})
        if evidence is not None:
            evidence[side] = cv2.bitwise_or(seg['silk'], seg['body'])
        for pd in _pads(seg['pad'], ppm):
            if pd['area'] > np.pi * (2.0 * ppm) ** 2:          # vòng đồng lỗ bắt vít, không phải chân
                continue
            near = [q for q in pins if np.hypot(q['x'] - pd['x'], q['y'] - pd['y']) < 1.1 * ppm]
            if not near:
                pins.append({'x': pd['x'], 'y': pd['y'], 'rect': pd['rect'], 'r': np.sqrt(pd['area'] / np.pi)})
        holes += seg['holes']
    for h in holes:                       # lỗ không có pad (bị che) nhưng đủ to → vẫn là chân; lỗ nhỏ là via
        if 0.3 * ppm <= h['r'] <= 1.1 * ppm and not any(np.hypot(q['x'] - h['x'], q['y'] - h['y']) < 1.1 * ppm for q in pins):
            pins.append({'x': h['x'], 'y': h['y'], 'rect': 0.78, 'r': h['r']})
    return pins


def _rows(P, used, tol=0.35):
    """Tìm các hàng chân đều bước. P: toạ độ (mm). Trả về list các mảng chỉ số, dài trước."""
    n = len(P)
    found = []
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            d = np.linalg.norm(P[j] - P[i])
            pitch = min(PITCHES, key=lambda q: abs(d - q))
            if abs(d - pitch) > 0.12 * pitch:
                continue
            row = [i, j]
            while True:                                      # đi tiếp theo đúng bước đo được của hai chân cuối
                tgt = 2 * P[row[-1]] - P[row[-2]]
                dist = np.linalg.norm(P - tgt, axis=1)
                m = int(np.argmin(dist))
                if dist[m] > tol * min(1.0, pitch / 2.54) or m in row or m in used:
                    break
                row.append(m)
            if len(row) >= 3:
                found.append((pitch, tuple(row)))
    found.sort(key=lambda r: -len(r[1]))
    rows, taken = [], set(used)
    for pitch, r in found:
        if taken.isdisjoint(r):
            rows.append((pitch, list(r)))
            taken.update(r)
    return rows


def _circle(P, idx):
    """Khớp đường tròn cho các điểm; trả về (cx, cy, r, sai số chuẩn của bán kính)."""
    pts = P[idx]
    A = np.c_[2 * pts, np.ones(len(pts))]
    b = (pts ** 2).sum(1)
    cx, cy, c = np.linalg.lstsq(A, b, rcond=None)[0]
    r = np.sqrt(c + cx ** 2 + cy ** 2)
    return cx, cy, r, float(np.std(np.linalg.norm(pts - [cx, cy], axis=1)))


def _ring(P, idx, tol=0.5):
    """Tìm nhóm ≥ 5 chân trên cùng một đường tròn bán kính 3–12 mm, các chân cách nhau gần đều
    (đế đèn điện tử, IC vỏ tròn TO-5/TO-99). Trả về danh sách chân hoặc None."""
    from itertools import combinations
    Q = P[idx]
    best = None
    for a, b, c in combinations(range(len(idx)), 3):
        A, B, C = Q[a], Q[b], Q[c]
        if max(np.linalg.norm(A - B), np.linalg.norm(A - C), np.linalg.norm(B - C)) > 24:
            continue
        d = 2 * (A[0] * (B[1] - C[1]) + B[0] * (C[1] - A[1]) + C[0] * (A[1] - B[1]))
        if abs(d) < 1e-6:
            continue
        ux = ((A @ A) * (B[1] - C[1]) + (B @ B) * (C[1] - A[1]) + (C @ C) * (A[1] - B[1])) / d
        uy = ((A @ A) * (C[0] - B[0]) + (B @ B) * (A[0] - C[0]) + (C @ C) * (B[0] - A[0])) / d
        r = np.linalg.norm(A - [ux, uy])
        if not 3 <= r <= 12:
            continue
        on = np.where(np.abs(np.linalg.norm(Q - [ux, uy], axis=1) - r) < tol)[0]
        if len(on) < 5 or (best is not None and len(on) <= len(best)):
            continue
        ang = np.sort(np.arctan2(Q[on, 1] - uy, Q[on, 0] - ux))
        gaps = np.diff(np.r_[ang, ang[0] + 2 * np.pi])
        step = np.median(gaps)
        k = np.round(gaps / step)
        # các chân cách đều; cho phép thiếu tối đa một chân (vd. đế noval 9 chân có một khoảng trống)
        if step <= np.radians(75) and np.all(np.abs(gaps / step - k) < 0.2) and np.all(k <= 2) and (k == 2).sum() <= 1:
            best = [idx[k] for k in on]
    return best


def _classify(P, idx):
    """Đoán loại linh kiện từ hình học các chân của nó."""
    if len(idx) == 2:
        return 'R' if np.linalg.norm(P[idx[0]] - P[idx[1]]) >= 7 else 'C'
    sub = _rows(P[idx], set())
    if len(sub) == 1 and len(sub[0][1]) == len(idx):
        return 'J'
    return 'U'


def group_by_evidence(pins, evidence, ppm):
    """Gom chân theo vùng liền khối "chân + nét in lụa + thân linh kiện" (dãn nhẹ để nối nét đứt).
    Trả về (các nhóm, tập chân chưa gom được). Nhóm quá lớn (vd in lụa viền bo nối mọi thứ) bị bỏ."""
    masks = [m for m in (evidence or {}).values() if m is not None]
    if not pins or not masks:
        return [], set(range(len(pins)))
    m = np.zeros_like(masks[0])
    for e in masks:
        m = cv2.bitwise_or(m, e)
    if m.mean() / 255 < 0.002:                                     # gần như không có in lụa/thân linh kiện
        return [], set(range(len(pins)))
    k = max(1, int(round(0.35 * ppm)))
    m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1)))
    for q in pins:
        cv2.circle(m, (int(q['x']), int(q['y'])), int(q['r'] + 0.35 * ppm), 255, -1)
    n, lab = cv2.connectedComponents(m, connectivity=8)
    by = {}
    for i, q in enumerate(pins):
        by.setdefault(int(lab[int(q['y']), int(q['x'])]), []).append(i)
    P = np.array([[q['x'], q['y']] for q in pins]) / ppm
    H, W = m.shape
    groups, rest = [], set()
    for l, idx in by.items():
        span = np.ptp(P[idx], axis=0) * ppm if len(idx) > 1 else np.zeros(2)
        if len(idx) < 2 or len(idx) > 48 or span[0] > 0.6 * W or span[1] > 0.6 * H:
            rest.update(idx)
        else:
            groups.append({'kind': _classify(P, idx), 'pins': idx})
    return groups, rest


def _std(d, tol=0.4):
    """Khoảng cách d (mm) có gần bội số của 2,54 mm (lưới chuẩn của footprint xuyên lỗ) không."""
    k = round(d / 2.54)
    return k >= 1 and abs(d - 2.54 * k) < tol


def group_pins(pins, ppm, only=None, min_row=3, pairs=True):
    """Gom chân thành linh kiện theo hình học.
    only: chỉ xét các chân này; min_row: số chân tối thiểu của một hàng; pairs=False: chỉ tìm hàng/DIP/đế tròn.
    Trả về [{'kind': 'U'|'J'|'R'|'C', 'pins': [chỉ số]}]."""
    if not pins:
        return []
    P = np.array([[q['x'], q['y']] for q in pins]) / ppm          # mm
    groups = []
    used = set(range(len(pins))) - set(only) if only is not None else set()
    skip = set(used)
    rows = [r for r in _rows(P, used) if len(r[1]) >= min_row]
    paired = set()
    for a in range(len(rows)):                                    # hai hàng song song → DIP
        if a in paired:
            continue
        pa, ra = rows[a]
        va = P[ra[-1]] - P[ra[0]]
        va /= np.linalg.norm(va)
        for b in range(a + 1, len(rows)):
            if b in paired or len(rows[b][1]) != len(ra):
                continue
            rb = rows[b][1]
            vb = P[rb[-1]] - P[rb[0]]
            vb /= np.linalg.norm(vb)
            if abs(va @ vb) < 0.98:
                continue
            off = P[rb[0]] - P[ra[0]]
            perp = abs(off @ np.array([-va[1], va[0]]))
            along = min(abs(off @ va), abs((P[rb[-1]] - P[ra[0]]) @ va))
            if any(abs(perp - g) < 1.0 for g in DIP_GAPS) and along < 1.0:
                groups.append({'kind': 'U', 'pins': ra + rb})
                paired.update((a, b))
                break
    for k, (pitch, r) in enumerate(rows):
        if k not in paired:
            groups.append({'kind': 'J', 'pins': r})
    for g in groups:
        used.update(g['pins'])
    rest = [i for i in range(len(P)) if i not in used]
    # đế tròn: ≥ 5 chân nằm đều trên một đường tròn (tìm kiểu RANSAC qua bộ 3 chân)
    while len(rest) >= 5:
        best = _ring(P, rest)
        if best is None:
            break
        groups.append({'kind': 'U', 'pins': best})
        used.update(best)
        rest = [i for i in rest if i not in used]
    if pairs:
        groups += _pair(P, rest)
    return [x for x in groups if not skip.intersection(x['pins'])]


def _clear(P, i, j, r=1.0):
    """Không có chân nào khác nằm giữa hai chân i, j (cách đoạn thẳng < r mm) – linh kiện 2 chân không
    bao giờ có chân khác nằm giữa hai chân của nó."""
    a, b = P[i], P[j]
    v = b - a
    L2 = float(v @ v)
    t = np.clip(((P - a) @ v) / L2, 0, 1)
    dist = np.linalg.norm(P - (a + t[:, None] * v), axis=1)
    inside = (t > 0.05) & (t < 0.95) & (dist < r)
    inside[[i, j]] = False
    return not inside.any()


def _pair(P, idx):
    """Ghép các chân còn lại thành linh kiện 2 chân.
    Ưu tiên cặp có khoảng cách là bội của 2,54 mm và ≥ 5 mm (bước chân chuẩn của R, C, D xuyên lỗ),
    nằm ngang/dọc; sau đó mới đến cặp "láng giềng gần nhất của nhau"."""
    idx = list(idx)
    out, used = [], set()
    cand = []
    for x in range(len(idx)):
        for y in range(x + 1, len(idx)):
            v = P[idx[y]] - P[idx[x]]
            d = float(np.hypot(*v))
            if 4.6 <= d <= 26 and _std(d) and min(abs(v[0]), abs(v[1])) < 0.6 and _clear(P, idx[x], idx[y]):
                cand.append((d, idx[x], idx[y]))
    deg = {}
    for d, i, j in cand:
        deg[i] = deg.get(i, 0) + 1
        deg[j] = deg.get(j, 0) + 1
    # tranh chấp kiểu 4 chân xếp chữ nhật (hai linh kiện xếp song song): chọn cặp dài hơn, vì linh kiện
    # thường xếp sát nhau hơn khoảng cách hai chân của chính nó
    cand.sort(key=lambda c: (deg[c[1]] + deg[c[2]] > 4, -c[0]))
    for d, i, j in cand:
        if i not in used and j not in used:
            out.append({'kind': 'R' if d >= 7 else 'C', 'pins': [i, j]})
            used.update((i, j))
    while True:
        R = [i for i in idx if i not in used]
        if len(R) < 2:
            break
        D = np.linalg.norm(P[R][:, None] - P[R][None], axis=2)
        np.fill_diagonal(D, np.inf)
        nn = D.argmin(1)
        made = False
        for a in range(len(R)):
            b = nn[a]
            if nn[b] == a and a < b and 2.0 <= D[a, b] <= 26 and _clear(P, R[a], R[b]):
                out.append({'kind': 'R' if D[a, b] >= 7 else 'C', 'pins': [R[a], R[b]]})
                used.update((R[a], R[b]))
                made = True
        if not made:
            break
    return out


def combine(pins, evidence, ppm):
    """Quy trình gom: (1) hàng dài ≥ 5 chân / DIP / đế tròn – dấu hiệu hình học mạnh nhất;
    (2) vùng in lụa + thân linh kiện; mỗi vùng được tách tiếp bằng hình học nếu tách hết được chân
    (vd. hai điện trở sát nhau có viền in lụa dính vào nhau); (3) chân còn lại ghép theo hình học."""
    groups = group_pins(pins, ppm, min_row=5, pairs=False)
    used = {i for g in groups for i in g['pins']}
    rest = [i for i in range(len(pins)) if i not in used]
    sub = [pins[i] for i in rest]
    ev, left = group_by_evidence(sub, evidence, ppm)
    left = {rest[i] for i in left}
    for g in ev:
        idx = [rest[i] for i in g['pins']]
        parts = group_pins(pins, ppm, only=idx)
        if sum(len(p['pins']) for p in parts) == len(idx):
            groups += parts
        else:
            groups.append({'kind': g['kind'], 'pins': idx})
    groups += group_pins(pins, ppm, only=sorted(left))
    return groups


def boxes(groups, pins, W, H, ppm, margin_mm=1.3):
    """Hộp bao (toạ độ 0..1) cho mỗi nhóm, kèm tên tạm R?1, C?2, U?1…"""
    out, count = [], {}
    order = sorted(groups, key=lambda g: (min(pins[i]['y'] for i in g['pins']), min(pins[i]['x'] for i in g['pins'])))
    for g in order:
        xs = [pins[i]['x'] for i in g['pins']]
        ys = [pins[i]['y'] for i in g['pins']]
        m = margin_mm * ppm
        count[g['kind']] = count.get(g['kind'], 0) + 1
        out.append({'ref': f"{g['kind']}?{count[g['kind']]}", 'value': '', 'suggested': True, 'pin1': None,
                    'box': [max(0, (min(xs) - m) / W), max(0, (min(ys) - m) / H),
                            min(1, (max(xs) + m) / W), min(1, (max(ys) + m) / H)]})
    return out


def suggest(top_img, bottom_img, corners, board_mm=None, params=None, existing=None):
    """Nắn thẳng ảnh, tìm chân, gom nhóm và trả về danh sách hộp gợi ý.
    existing: các linh kiện người dùng đã khoanh ({'box': [x0,y0,x1,y1] 0..1}) – chân nằm trong đó được bỏ qua."""
    p = {**DEFAULT_PARAMS, **(params or {})}
    ref = corners.get('top') or corners.get('bottom')
    W, H = output_size(ref, board_mm, p['px_per_mm'])
    ppm = p['px_per_mm'] if board_mm else W / 100.0
    flats, _ = rectify_pair(top_img, bottom_img, corners, (W, H), {**p, 'px_per_mm': ppm})
    evidence = {}
    pins = detect_pins(flats, ppm, params, evidence)
    for c in existing or []:
        b = c['box']
        x0, x1 = sorted((b[0] * W, b[2] * W))
        y0, y1 = sorted((b[1] * H, b[3] * H))
        pins = [q for q in pins if not (x0 <= q['x'] <= x1 and y0 <= q['y'] <= y1)]
    groups = combine(pins, evidence, ppm)
    return boxes(groups, pins, W, H, ppm)
