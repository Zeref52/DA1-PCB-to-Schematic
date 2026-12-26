"""Tự tìm 4 góc bo mạch trên ảnh chụp.

Các bước:
 1. Thu nhỏ ảnh (cạnh dài ~1000 px) cho nhanh, làm mờ, chuyển sang không gian màu Lab.
 2. Ước lượng màu nền từ dải viền ảnh (bo thường nằm giữa ảnh, viền là mặt bàn/giấy).
 3. Khoảng cách màu của từng điểm tới màu nền → ngưỡng Otsu → mặt nạ "không phải nền".
 4. Đóng/mở hình thái học, lấp lỗ, lấy vùng liên thông lớn nhất (ưu tiên vùng chứa tâm ảnh).
 5. Bao lồi của vùng đó → xấp xỉ đa giác tăng dần sai số cho tới khi còn 4 đỉnh
    (không được thì dùng hình chữ nhật xoay nhỏ nhất bao vùng).
 6. Sắp 4 đỉnh theo thứ tự trên-trái, trên-phải, dưới-phải, dưới-trái của ảnh.
Kết quả chỉ là gợi ý: người dùng vẫn kiểm tra và kéo chỉnh trên giao diện.
"""
import cv2
import numpy as np


def order_corners(pts):
    """Sắp 4 điểm thành TL, TR, BR, BL theo toạ độ ảnh."""
    pts = np.asarray(pts, np.float32).reshape(4, 2)
    s, d = pts.sum(1), pts[:, 0] - pts[:, 1]
    return np.array([pts[np.argmin(s)], pts[np.argmax(d)], pts[np.argmax(s)], pts[np.argmin(d)]], np.float32)


def _refine(cnt, quad):
    """Khớp đường thẳng cho từng cạnh bằng các điểm biên gần cạnh đó, rồi lấy giao điểm các cạnh
    kề nhau làm góc mới – chính xác hơn đỉnh của đa giác xấp xỉ."""
    pts = cnt.reshape(-1, 2).astype(np.float32)
    lines = []
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        ab = b - a
        L = np.linalg.norm(ab)
        if L < 1:
            return quad
        n = np.array([-ab[1], ab[0]]) / L
        t = ((pts - a) @ ab) / (L * L)
        dpl = np.abs((pts - a) @ n)
        sel = pts[(t > 0.1) & (t < 0.9) & (dpl < 0.03 * L)]
        if len(sel) < 10:
            return quad
        vx, vy, x0, y0 = cv2.fitLine(sel, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        lines.append((np.array([x0, y0]), np.array([vx, vy])))
    out = []
    for i in range(4):
        (p1, d1), (p2, d2) = lines[i - 1], lines[i]
        A = np.array([d1, -d2]).T
        if abs(np.linalg.det(A)) < 1e-6:
            return quad
        s_ = np.linalg.solve(A, p2 - p1)
        out.append(p1 + s_[0] * d1)
    out = np.array(out, np.float32)
    return out if np.max(np.linalg.norm(out - quad, axis=1)) < 0.1 * np.linalg.norm(quad[0] - quad[2]) else quad


def find_corners(img, max_side=1000):
    """Trả về (corners [[x, y]]*4 theo toạ độ ảnh gốc, score 0..1). score = diện tích vùng bo /
    diện tích tứ giác tìm được (gần 1 nghĩa là tứ giác ôm khít vùng bo)."""
    h, w = img.shape[:2]
    k = min(1.0, max_side / max(h, w))
    small = cv2.resize(img, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA) if k < 1 else img.copy()
    small = cv2.GaussianBlur(small, (5, 5), 0)
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype(np.float32)
    sh, sw = lab.shape[:2]
    b = max(4, int(0.04 * min(sh, sw)))
    border = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3),
                             lab[:, :b].reshape(-1, 3), lab[:, -b:].reshape(-1, 3)])
    bg = np.median(border, axis=0)
    dist = np.linalg.norm(lab - bg, axis=2)
    # ngưỡng theo độ dao động màu của chính dải viền (là nền): điểm nào khác nền rõ hơn mức dao
    # động đó là bo. Cách này giữ được cả mép bo tối màu mà ngưỡng Otsu hay cắt mất.
    bd = np.linalg.norm(border - bg, axis=1)
    thr = max(float(np.percentile(bd, 99)) * 1.5, 12.0)
    fg = (dist > thr).astype(np.uint8) * 255
    r = max(3, int(0.01 * max(sh, sw)))
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, ker, iterations=2)
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, ker)
    cnts, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        raise ValueError('Không tìm thấy bo trên ảnh')
    center = (sw / 2, sh / 2)
    inside = [c for c in cnts if cv2.pointPolygonTest(c, center, False) >= 0]
    cnt = max(inside or cnts, key=cv2.contourArea)
    hull = cv2.convexHull(cnt)
    peri = cv2.arcLength(hull, True)
    quad = None
    for eps in np.linspace(0.01, 0.1, 19):
        ap = cv2.approxPolyDP(hull, eps * peri, True)
        if len(ap) == 4:
            quad = ap.reshape(4, 2)
            break
    if quad is None:
        quad = cv2.boxPoints(cv2.minAreaRect(cnt))
    quad = order_corners(quad)
    quad = _refine(cnt, quad)
    score = float(cv2.contourArea(cnt) / max(cv2.contourArea(quad.reshape(-1, 1, 2)), 1.0))
    return (quad / k).round(1).tolist(), round(min(score, 1.0), 3)
