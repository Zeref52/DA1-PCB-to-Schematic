"""Căn mặt bottom theo mặt top bằng vị trí lỗ khoan.

Lỗ khoan xuyên bo nên xuất hiện ở đúng cùng vị trí trên cả hai mặt. Khi 4 góc bo trên mỗi ảnh được
chọn lệch vài pixel (bấm tay hoặc tự tìm), hai ảnh đã nắn thẳng lệch nhau 0,5–2 mm – đủ để pad hai mặt
không gộp được thành một chân. Sau khi nắn, ta:
 1. Bỏ phiếu độ dời: mọi cặp lỗ (top, bottom) cách nhau < 4 mm cho một vectơ dời; đỉnh của biểu đồ
    2 chiều là độ dời thật (độ dời sai đúng một bước chân 2,54 mm chỉ khớp được một phần hàng lỗ).
 2. Ghép từng lỗ bottom với lỗ top gần nhất sau khi dời, rồi ước lượng phép biến đổi bằng RANSAC:
    phép chiếu (homography) nếu đủ ≥ 8 cặp – đúng dạng sai số do chọn lệch góc –, ngược lại phép
    đồng dạng (dời + xoay + co giãn).
 3. Chỉ áp dụng khi phép biến đổi hợp lý (dời < 6 mm, xoay < 3°, co giãn < 5 %) và đủ cặp khớp.
"""
import numpy as np
import cv2

from .segment import DEFAULT_PARAMS, rectify, segment


def _shift_vote(src, dst, ppm, radius_mm=4.0, bin_mm=0.25):
    d = dst[None, :, :] - src[:, None, :]                     # (nsrc, ndst, 2)
    d = d.reshape(-1, 2)
    d = d[np.hypot(d[:, 0], d[:, 1]) < radius_mm * ppm]
    if len(d) == 0:
        return None
    b = bin_mm * ppm
    n = int(np.ceil(radius_mm * ppm / b))
    hist, xe, ye = np.histogram2d(d[:, 0], d[:, 1], bins=2 * n + 1, range=[[-(n + .5) * b, (n + .5) * b]] * 2)
    hist = cv2.GaussianBlur(hist.astype(np.float32), (3, 3), 0)
    i, j = np.unravel_index(np.argmax(hist), hist.shape)
    peak = np.array([(xe[i] + xe[i + 1]) / 2, (ye[j] + ye[j + 1]) / 2])
    near = d[np.hypot(*(d - peak).T) < 0.5 * ppm]
    return near.mean(0) if len(near) else peak


def match_holes(src, dst, ppm, min_pairs=5, extent=None, p_min_rms=0.25):
    """src: lỗ trên mặt bottom (px, đã nắn+lật), dst: lỗ trên mặt top. Trả về (ma trận 3x3, thông tin) hoặc
    (None, thông tin) nếu không căn được. extent: (rộng, cao) ảnh nắn, để xét độ trải rộng của các lỗ."""
    src = np.float32(src).reshape(-1, 2)
    dst = np.float32(dst).reshape(-1, 2)
    info = {'applied': False, 'holes': [len(src), len(dst)], 'pairs': 0}
    if len(src) < min_pairs or len(dst) < min_pairs:
        info['reason'] = 'ít lỗ khoan'
        return None, info
    t = _shift_vote(src, dst, ppm)
    if t is None:
        info['reason'] = 'không có cặp lỗ gần nhau'
        return None, info
    moved = src + t
    D = np.linalg.norm(moved[:, None] - dst[None], axis=2)
    j = D.argmin(1)
    ok = (D[np.arange(len(src)), j] < 0.8 * ppm) & (D.argmin(0)[j] == np.arange(len(src)))   # ghép hai chiều
    a, b = src[ok], dst[j[ok]]
    info['pairs'] = int(ok.sum())
    if len(a) < min_pairs:
        info['reason'] = 'ít cặp lỗ khớp'
        return None, info
    rms0 = float(np.sqrt((np.linalg.norm(a - b, axis=1) ** 2).mean()) / ppm)
    info['rms_before_mm'] = round(rms0, 3)
    # Dưới ~0,25 mm, lệch hai mặt không làm sai việc gộp chân (bán kính gộp 1,1 mm) mà nắn lại ảnh chỉ làm
    # dịch các khe hở mảnh 1–2 px → trên ảnh mờ/chói, đảo đồng có thể dính/đứt ngẫu nhiên. Nên chỉ căn khi
    # lệch thật sự (đo trên bộ ảnh thử: căn ở mức lệch 0,13–0,17 mm làm F1 ảnh chói/ảnh nhỏ giảm).
    if rms0 < p_min_rms:
        info['reason'] = 'hai mặt đã khớp sẵn'
        return None, info
    thr = 0.35 * ppm
    # phép chiếu chỉ ổn định khi các lỗ trải rộng khắp bo; nếu lỗ dồn một chỗ, phép chiếu ngoại suy rất sai
    # ra mép bo (vd. connector cạnh bo) → dùng phép đồng dạng
    span = np.ptp(b, axis=0) / np.maximum(extent, 1) if extent is not None else np.zeros(2)
    if len(a) >= 12 and span.min() > 0.7:
        M, inl = cv2.findHomography(a, b, cv2.RANSAC, thr)
    else:
        A, inl = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=thr)
        M = None if A is None else np.vstack([A, [0, 0, 1]])
    if M is None:
        info['reason'] = 'RANSAC thất bại'
        return None, info
    # vòng tinh chỉnh: ghép lại TẤT CẢ lỗ theo phép biến đổi vừa tìm (bắt được cả lỗ ở xa tâm khi bo bị xoay)
    moved = cv2.perspectiveTransform(src.reshape(-1, 1, 2), M).reshape(-1, 2)
    D = np.linalg.norm(moved[:, None] - dst[None], axis=2)
    j = D.argmin(1)
    ok2 = (D[np.arange(len(src)), j] < 0.5 * ppm) & (D.argmin(0)[j] == np.arange(len(src)))
    if ok2.sum() > len(a):
        a, b = src[ok2], dst[j[ok2]]
        info['pairs'] = int(ok2.sum())
        if M[2, 0] or M[2, 1]:
            M2, inl2 = cv2.findHomography(a, b, cv2.RANSAC, thr)
        else:
            A2, inl2 = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=thr)
            M2 = None if A2 is None else np.vstack([A2, [0, 0, 1]])
        if M2 is not None:
            M, inl = M2, inl2
    inl = inl.ravel().astype(bool)
    # kiểm tra phép biến đổi quanh tâm đám lỗ
    c = a.mean(0)
    pts = np.float32([c, c + [10 * ppm, 0], c + [0, 10 * ppm]]).reshape(-1, 1, 2)
    q = cv2.perspectiveTransform(pts, M).reshape(-1, 2)
    shift = np.linalg.norm(q[0] - c) / ppm
    vx, vy = q[1] - q[0], q[2] - q[0]
    scale = (np.linalg.norm(vx) + np.linalg.norm(vy)) / (20 * ppm)
    rot = np.degrees(np.arctan2(vx[1], vx[0]))
    err = np.linalg.norm(cv2.perspectiveTransform(a[inl].reshape(-1, 1, 2), M).reshape(-1, 2) - b[inl], axis=1)
    info.update({'inliers': int(inl.sum()), 'shift_mm': round(float(shift), 2), 'rot_deg': round(float(rot), 2),
                 'scale': round(float(scale), 4), 'rms_mm': round(float(np.sqrt((err ** 2).mean()) / ppm), 3)})
    if inl.sum() < min_pairs or shift > 6 or abs(rot) > 3 or abs(scale - 1) > 0.05:
        info['reason'] = 'phép căn không hợp lý'
        return None, info
    info['applied'] = True
    return M, info


def rectify_pair(top_img, bottom_img, corners, size, params=None, align=True):
    """Nắn thẳng cả hai ảnh về cùng khung (mặt bottom đã lật trái-phải) và căn bottom theo top.
    Trả về (flats {'top':…, 'bottom':…}, thông tin căn)."""
    p = {**DEFAULT_PARAMS, **(params or {})}
    flats = {}
    for side, img in (('top', top_img), ('bottom', bottom_img)):
        if img is not None and corners.get(side):
            f = rectify(img, corners[side], size)
            flats[side] = cv2.flip(f, 1) if side == 'bottom' else f
    info = {'applied': False}
    if align and p.get('align', True) and len(flats) == 2:
        pts = {}
        for s in flats:
            seg = segment(flats[s], p)
            pts[s] = [(h['x'], h['y']) for h in seg['holes']]
            if len(pts[s]) < 8:            # bo đã hàn: lỗ bị thiếc lấp → dùng tâm pad (pad xuyên lỗ có ở cả hai mặt)
                n, lab, st, cen = cv2.connectedComponentsWithStats(seg['pad'])
                pts[s] += [tuple(cen[i]) for i in range(1, n) if st[i, 4] < np.pi * (1.5 * p['px_per_mm']) ** 2]
        M, info = match_holes(pts['bottom'], pts['top'], p['px_per_mm'], extent=size)
        if M is not None:
            # nắn lại ảnh gốc MỘT lần với phép biến đổi gộp (nắn → lật → căn) thay vì nội suy ảnh đã nắn
            # thêm lần nữa: nội suy hai lần làm mờ khe hở mảnh giữa các đường mạch, có thể làm đứt/dính đảo đồng
            W, H = size
            R = cv2.getPerspectiveTransform(np.float32(corners['bottom']),
                                            np.float32([[0, 0], [W, 0], [W, H], [0, H]]))
            F = np.array([[-1, 0, W - 1], [0, 1, 0], [0, 0, 1]], np.float64)     # = cv2.flip(…, 1)
            flats['bottom'] = cv2.warpPerspective(bottom_img, M @ F @ R, size)
    return flats, info
