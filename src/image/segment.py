"""Xử lý ảnh chụp bo mạch: nắn thẳng, tách đồng, tách pad, tìm lỗ khoan.

Ý tưởng: đưa ảnh về "mặt nạ đồng" (ảnh nhị phân: 1 = có đồng), sau đó mỗi mảng đồng liền nhau
là một đảo đồng, giống hệt bước hình học của nhánh Gerber.
"""
import cv2
import numpy as np

DEFAULT_PARAMS = {
    'px_per_mm': 15.0,     # độ phân giải ảnh sau khi nắn thẳng
    'copper_offset': 0,    # cộng vào ngưỡng Otsu để tách đồng (âm = nhận nhiều đồng hơn)
    'invert': False,       # True nếu đồng tối hơn nền (bo không phủ mặt nạ, ảnh ngược sáng...)
    'white_s_max': 60,     # pad: độ bão hoà thấp (HSV, 0..255)
    'white_v_min': 150,    # ... và sáng
    'silk_s_max': 100,     # in lụa: ngưỡng nới hơn vì nét mảnh bị mờ
    'silk_v_min': 110,
    'hole_v_max': 70,      # lỗ khoan: tối
    'pad_min_mm': 0.6,     # pad nhỏ nhất (mm) – nét in lụa mảnh hơn sẽ bị loại
    'hole_d_mm': (0.5, 3.5),
    'min_island_mm2': 0.3,
    'min_contrast': 22,
    'silk_mode': 'cut',
    'channel': 'auto',     # kênh tách đồng: 'auto' | 'L' | 'a' | 'b'
    'body_dist': 28,       # khoảng cách màu (Lab) để coi là thân linh kiện, không phải đồng/nền    # 'cut': chỗ in lụa coi là không có đồng; 'inpaint': lấp màu từ xung quanh    # chênh lệch sáng tối thiểu giữa đồng và nền; thấp hơn = mặt này không có đường đồng
}


def rectify(img, corners, size):
    """Nắn ảnh theo 4 góc bo (TL, TR, BR, BL theo ảnh chụp) thành ảnh phẳng kích thước size=(W, H)."""
    W, H = size
    src = np.float32(corners)
    dst = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    return cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (W, H))


def output_size(corners, board_mm, px_per_mm):
    """Kích thước ảnh phẳng. Có kích thước bo thật (mm) thì dùng, không thì ước từ 4 góc."""
    if board_mm:
        return int(round(board_mm[0] * px_per_mm)), int(round(board_mm[1] * px_per_mm))
    c = np.float32(corners)
    w = (np.linalg.norm(c[1] - c[0]) + np.linalg.norm(c[2] - c[3])) / 2
    h = (np.linalg.norm(c[3] - c[0]) + np.linalg.norm(c[2] - c[1])) / 2
    scale = 1000.0 / max(w, h)
    return int(w * scale), int(h * scale)


def _disk(r):
    r = max(1, int(round(r)))
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def segment(img, params=None):
    """Trả về dict các mặt nạ của một mặt bo (ảnh đã nắn thẳng):
    copper (đồng, gồm cả pad), pad (kim loại lộ ra), silk (in lụa), holes (danh sách lỗ)."""
    p = {**DEFAULT_PARAMS, **(params or {})}
    ppm = p['px_per_mm']
    img = cv2.medianBlur(img, 3)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    s, v = hsv[..., 1], hsv[..., 2]

    # 1. Lỗ khoan: vùng tối, gần tròn, đường kính trong khoảng cho phép
    dark = (v <= p['hole_v_max']).astype(np.uint8) * 255
    holes = []
    hole_mask = np.zeros_like(dark)
    n, lab, st, cen = cv2.connectedComponentsWithStats(dark, 8)
    dmin, dmax = p['hole_d_mm'][0] * ppm, p['hole_d_mm'][1] * ppm
    for i in range(1, n):
        x, y, w, h, area = st[i]
        d = (w + h) / 2
        if not (dmin <= d <= dmax) or abs(w - h) > 0.35 * d:
            continue
        if area < 0.55 * np.pi * (d / 2) ** 2:      # không đủ tròn
            continue
        holes.append({'x': float(cen[i][0]), 'y': float(cen[i][1]), 'r': float(d / 2)})
        hole_mask[lab == i] = 255

    # 2. Vùng trắng/bạc = pad lộ kim loại + chữ in lụa. Lấp lỗ khoan vào trước (pad xuyên lỗ là vành
    #    mỏng quanh lỗ), rồi "mở" bằng đĩa cỡ pad nhỏ nhất: giữ pad (khối đặc), loại nét in lụa (mảnh).
    white = ((s <= p['white_s_max']) & (v >= p['white_v_min'])).astype(np.uint8) * 255
    filled = cv2.bitwise_or(white, cv2.dilate(hole_mask, _disk(1)))
    pad = cv2.morphologyEx(filled, cv2.MORPH_OPEN, _disk(p['pad_min_mm'] * ppm / 2))
    pad = cv2.bitwise_and(pad, cv2.bitwise_not(hole_mask))
    whiteish = ((s <= p['silk_s_max']) & (v >= p['silk_v_min'])).astype(np.uint8) * 255
    silk = cv2.bitwise_and(whiteish, cv2.bitwise_not(cv2.dilate(pad, _disk(2))))

    # 3. Xoá chữ in lụa bằng inpaint: chỗ chữ đè lên đường mạch sẽ được nối liền lại
    clean = cv2.inpaint(img, cv2.dilate(silk, _disk(2)), 4, cv2.INPAINT_TELEA)

    # 4. Tách đồng khỏi nền. Thử 3 kênh màu Lab (L: độ sáng, a: xanh↔đỏ, b: lam↔vàng), lấy ngưỡng
    #    Otsu trên từng kênh và chọn kênh tách hai lớp rõ nhất (tiêu chí Fisher). Bo phủ mặt nạ xanh
    #    thường tách tốt theo L (đồng sáng hơn); bo đồng trần tách tốt theo a (đồng đỏ hơn nền FR4).
    lab3 = cv2.cvtColor(clean, cv2.COLOR_BGR2LAB)
    valid = (pad == 0) & (dark == 0) & (silk == 0)
    occl_boxes = p.get('_boxes') or []
    box_mask = np.zeros(dark.shape, bool)
    for x0, y0, x1, y1 in occl_boxes:
        box_mask[int(y0):int(y1), int(x0):int(x1)] = True
    fit = valid & ~box_mask if (valid & ~box_mask).sum() > 1000 else valid
    # điểm mốc chắc chắn là đồng: vành quanh lỗ khoan và pad lộ kim loại
    anchor = np.zeros(dark.shape, np.uint8)
    for h in holes:
        cv2.circle(anchor, (int(h['x']), int(h['y'])), int(h['r'] + 0.25 * ppm), 255, -1)
        cv2.circle(anchor, (int(h['x']), int(h['y'])), int(h['r'] + 1), 0, -1)
    anchor = (anchor > 0) | (pad > 0)
    chans = {'L': 0, 'a': 1, 'b': 2}
    min_c = {'L': p['min_contrast'], 'a': p['min_contrast'] * 0.45, 'b': p['min_contrast'] * 0.45}
    best = None
    for name in ([p['channel']] if p.get('channel') in chans else chans):
        ch = lab3[..., chans[name]]
        if name == 'L':
            ch = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(ch)
        ch = cv2.GaussianBlur(ch, (5, 5), 0)
        v = ch[fit]
        t, _ = cv2.threshold(v.reshape(-1, 1), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        hi, lo = v[v > t], v[v <= t]
        if hi.size < 50 or lo.size < 50:
            continue
        diff = float(hi.mean() - lo.mean())
        fisher = diff ** 2 / (hi.var() + lo.var() + 1e-6)
        # lớp nào chứa nhiều điểm mốc hơn thì là đồng
        a_vals = ch[anchor]
        copper_high = True if a_vals.size == 0 else (a_vals > t).mean() >= 0.5
        # ưu tiên kênh độ sáng L (ổn định hơn với ánh sáng); kênh màu phải tách rõ hơn gấp đôi mới được chọn
        score = fisher * (1.0 if name == 'L' else 0.5)
        cand = {'name': name, 'ch': ch, 't': float(t), 'diff': diff, 'fisher': fisher, 'score': score, 'high': copper_high}
        if diff >= min_c[name] and (best is None or score > best['score']):
            best = cand
    if best is None:                                # không kênh nào có độ tương phản đủ: mặt này chỉ có pad
        cu = np.zeros(dark.shape, bool)
        thr, contrast, chan = 0.0, 0.0, None
    else:
        thr = best['t'] + p['copper_offset']
        high = best['high'] != p['invert']
        cu = (best['ch'] > thr) if high else (best['ch'] < thr)
        contrast, chan = best['diff'], best['name']
    # 5. Thân linh kiện: trong hộp linh kiện, điểm có màu khác hẳn cả đồng lẫn nền thì không phải đồng
    if occl_boxes and best is not None:
        labf = lab3.astype(np.float32)
        m_cu = labf[fit & cu].mean(0) if (fit & cu).any() else None
        m_bg = labf[fit & ~cu].mean(0) if (fit & ~cu).any() else None
        if m_cu is not None and m_bg is not None:
            d = np.minimum(np.linalg.norm(labf - m_cu, axis=2), np.linalg.norm(labf - m_bg, axis=2))
            body = box_mask & (d > p['body_dist']) & (pad == 0)
            body = cv2.morphologyEx(body.astype(np.uint8), cv2.MORPH_OPEN, _disk(1)) > 0
            cu = cu & ~body
    copper = (cu.astype(np.uint8) * 255)
    if p['silk_mode'] == 'cut':
        copper[cv2.dilate(silk, _disk(1)) > 0] = 0
    copper = cv2.morphologyEx(copper, cv2.MORPH_OPEN, _disk(1))
    # pad cũng là đồng; co pad 1 px vì viền pad trên ảnh bị nhoè, dễ chạm sang vùng đồng bên cạnh
    copper = cv2.bitwise_or(copper, cv2.erode(pad, _disk(1)))
    return {'copper': copper, 'pad': pad, 'silk': silk, 'holes': holes, 'threshold': float(thr), 'contrast': contrast, 'channel': chan, 'clean': clean}


def apply_edits(copper, edits):
    """Sửa tay mặt nạ đồng bằng các nét cọ người dùng vẽ trên ảnh đã nắn thẳng.
    edits: [{'mode': 'add' | 'erase', 'r': bán kính (px), 'points': [[x, y], ...]}]."""
    out = copper.copy()
    for e in edits or []:
        pts = np.int32(e.get('points') or [])
        if len(pts) == 0:
            continue
        val = 255 if e.get('mode') == 'add' else 0
        r = max(1, int(round(e.get('r', 3))))
        if len(pts) == 1:
            cv2.circle(out, tuple(map(int, pts[0])), r, val, -1)
        else:
            cv2.polylines(out, [pts.reshape(-1, 1, 2)], False, val, 2 * r, cv2.LINE_8)
            for x, y in pts[[0, -1]]:
                cv2.circle(out, (int(x), int(y)), r, val, -1)
    return out


def islands(copper, min_area_px):
    """Gán nhãn các đảo đồng (mảng đồng liền nhau). Trả về ảnh nhãn và thống kê."""
    n, lab, st, cen = cv2.connectedComponentsWithStats(copper, 8)
    keep = np.zeros(n, np.int32)
    k = 0
    info = []
    for i in range(1, n):
        if st[i][4] >= min_area_px:
            k += 1
            keep[i] = k
            info.append({'label': k, 'area': int(st[i][4]), 'cx': float(cen[i][0]), 'cy': float(cen[i][1])})
    return keep[lab], info
