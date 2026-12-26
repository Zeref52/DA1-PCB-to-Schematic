"""Tạo ảnh "chụp" giả lập mặt top / bottom từ bộ Gerber của bo mẫu, kèm đáp án.

Mục đích: có ảnh với netlist đã biết để kiểm tra phần xử lý ảnh trước khi có ảnh bo thật.
Ảnh gồm: nền bàn, bo phủ mặt nạ xanh, đường đồng dưới mặt nạ (xanh sáng hơn),
pad lộ kim loại (bạc), chữ in lụa (trắng), lỗ khoan (tối); thêm méo phối cảnh, nhiễu, đổ sáng.
Ảnh mặt dưới được lật trái-phải như khi lật bo để chụp.

Chạy:  python tools/make_photos.py data/boards/ecc83/gerber out/ecc83 [green|bare|populated]
Kết quả: top.jpg, bottom.jpg, truth.json (góc bo trên ảnh, hộp linh kiện, đáp án chân/net)
"""
import json, sys, warnings
from pathlib import Path
import cv2
import numpy as np
from gerbonara import GerberFile
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union, polygonize

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.core.loader import load_board
from src.core.geometry import layer_to_islands, primitive_to_polygon, courtyard_polygons

warnings.filterwarnings('ignore')
S = 30  # px / mm khi dựng ảnh phẳng


def layer_polys(gerber):
    """Đa giác của một lớp bất kỳ (mặt nạ, in lụa), có xét dark/clear."""
    return layer_to_islands(gerber)


def outline_polygon(gerber):
    segs = []
    for obj in gerber.objects:
        kind = type(obj).__name__
        lines = obj.approximate() if kind == 'Arc' else [obj] if kind == 'Line' else []
        for ln in lines:
            segs.append(LineString([(ln.x1, ln.y1), (ln.x2, ln.y2)]))
    polys = list(polygonize(unary_union(segs)))
    return max(polys, key=lambda p: p.area) if polys else None


def raster(polys, shape, x0, y1):
    """Tô các đa giác (có lỗ bên trong) – mỗi đa giác vẽ riêng rồi OR lại, để phần khoét của
    vùng đồng lớn không xoá mất đường mạch nằm bên trong nó."""
    m = np.zeros(shape, np.uint8)
    for p in polys:
        geoms = p.geoms if hasattr(p, 'geoms') else [p]
        for g in geoms:
            if g.is_empty:
                continue
            tmp = np.zeros(shape, np.uint8)
            ext = np.array([[(x - x0) * S, (y1 - y) * S] for x, y in g.exterior.coords], np.int32)
            cv2.fillPoly(tmp, [ext], 255)
            for hole in g.interiors:
                h = np.array([[(x - x0) * S, (y1 - y) * S] for x, y in hole.coords], np.int32)
                cv2.fillPoly(tmp, [h], 0)
            m |= tmp
    return m


def compose(cu, mask_open, silk, holes, board, style='green', bodies=None):
    """Tô màu một mặt bo (ảnh phẳng, BGR).
    style: 'green' – bo phủ mặt nạ xanh, pad bạc, có in lụa;
           'bare'  – bo đồng trần tự làm (không mặt nạ, không in lụa), đồng màu cam trên nền FR4;
           'populated' – như 'green' nhưng đã hàn linh kiện: mặt trên có thân linh kiện che,
                         mặt dưới có mối hàn thiếc to hơn pad và lỗ bị thiếc lấp."""
    h, w = cu.shape
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = (60, 70, 80)                                  # bàn
    if style == 'bare':
        img[board > 0] = (110, 170, 200)                   # FR4 vàng nhạt
        img[(cu > 0) & (board > 0)] = (70, 120, 215)       # đồng cam
        img[holes > 0] = (25, 25, 25)
        return img
    img[board > 0] = (40, 95, 25)                          # nền FR4 + mặt nạ xanh
    img[(cu > 0) & (board > 0)] = (70, 150, 55)            # đồng dưới mặt nạ: xanh sáng hơn
    exposed = (cu > 0) & (mask_open > 0)
    if style == 'populated' and bodies is None:            # mặt hàn: thiếc phủ kín pad (mặt nạ giữ thiếc
        img[(silk > 0) & (mask_open == 0) & (board > 0)] = (225, 230, 230)   # trong pad), lỗ bị lấp,
        img[exposed] = (205, 208, 212)                                        # giữa có đầu chân linh kiện
        n, lab = cv2.connectedComponents((holes > 0).astype(np.uint8))
        for i in range(1, n):
            ys, xs = np.nonzero(lab == i)
            cv2.circle(img, (int(xs.mean()), int(ys.mean())), max(2, int(0.3 * S)), (150, 150, 155), -1)
        return img
    img[exposed] = (185, 190, 195)                         # pad lộ kim loại (bạc)
    img[(silk > 0) & (mask_open == 0) & (board > 0)] = (225, 230, 230)   # in lụa
    img[holes > 0] = (25, 25, 25)                          # lỗ khoan
    if bodies is not None:                                 # thân linh kiện (mặt trên)
        for poly, color in bodies:
            cv2.fillPoly(img, [poly], color)
    return img


def photo_effects(flat, rng, out_size=(4000, 3000), hard=None):
    """Đặt ảnh phẳng lên khung ảnh lớn với méo phối cảnh, đổ sáng, nhiễu, mờ.
    hard: điều kiện chụp khó – 'glare' (vệt chói đèn), 'tilt' (chụp nghiêng mạnh),
          'lowres' (ảnh nhỏ 1600x1200, mờ hơn, nén JPEG mạnh)."""
    h, w = flat.shape[:2]
    if hard == 'lowres':
        out_size = (1600, 1200)
    W, H = out_size
    scale = min(W * 0.78 / w, H * 0.78 / h)
    cx, cy = W / 2, H / 2
    bw, bh = w * scale, h * scale
    amp = 0.13 if hard == 'tilt' else 0.04
    jit = lambda: rng.uniform(-amp, amp) * min(bw, bh)
    dst = np.float32([[cx - bw / 2 + jit(), cy - bh / 2 + jit()], [cx + bw / 2 + jit(), cy - bh / 2 + jit()],
                      [cx + bw / 2 + jit(), cy + bh / 2 + jit()], [cx - bw / 2 + jit(), cy + bh / 2 + jit()]])
    if hard == 'tilt':                       # nghiêng hẳn về một phía: cạnh xa ngắn lại rõ rệt
        k = rng.choice([0, 1, 2, 3])
        a, b = [(0, 1), (1, 2), (2, 3), (3, 0)][k]
        mid = (dst[a] + dst[b]) / 2
        dst[a] = mid + (dst[a] - mid) * 0.8
        dst[b] = mid + (dst[b] - mid) * 0.8
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    M = cv2.getPerspectiveTransform(src, dst)
    out = cv2.warpPerspective(flat, M, (W, H), borderValue=(60, 70, 80))
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    light = 0.85 + 0.25 * (xx / W) * (1 - 0.3 * yy / H)
    out = out.astype(np.float32) * light[..., None]
    if hard == 'glare':                      # vệt chói: vùng sáng gần trắng, mềm dần ra ngoài
        for _ in range(2):
            gx, gy = rng.uniform(0.3, 0.7) * W, rng.uniform(0.3, 0.7) * H
            sx, sy = rng.uniform(0.04, 0.08) * W, rng.uniform(0.03, 0.06) * H
            g = np.exp(-(((xx - gx) / sx) ** 2 + ((yy - gy) / sy) ** 2))
            out = out + 200 * g[..., None]
    out = np.clip(out + rng.normal(0, 6, out.shape), 0, 255).astype(np.uint8)
    out = cv2.GaussianBlur(out, (5, 5) if hard == 'lowres' else (3, 3), 0)
    return out, dst.tolist()


def find_layer(folder, *keys):
    for p in sorted(Path(folder).glob('*.gbr')):
        n = p.name.lower()
        if all(k in n for k in keys):
            return GerberFile.open(p)
    return None


def main(folder, outdir, seed=1, style='green', hard=None):
    rng = np.random.default_rng(seed)
    out = Path(outdir); out.mkdir(parents=True, exist_ok=True)
    b = load_board(folder)
    edge = outline_polygon(find_layer(folder, 'edge'))
    x0, y0, x1, y1 = edge.bounds
    x0, y0, x1, y1 = x0 - 0.3, y0 - 0.3, x1 + 0.3, y1 + 0.3
    shape = (int((y1 - y0) * S) + 1, int((x1 - x0) * S) + 1)
    board = raster([edge], shape, x0, y1)
    holes = np.zeros(shape, np.uint8)
    for x, y, d, plated in b['drills']:
        cv2.circle(holes, (int((x - x0) * S), int((y1 - y) * S)), max(2, int(d / 2 * S)), 255, -1)
    bodies = None
    if style == 'populated':                               # thân linh kiện = courtyard thu nhỏ, màu theo loại
        from shapely.geometry import Point as _P
        cols = {'U': (35, 35, 35), 'R': (190, 165, 120), 'C': (60, 150, 210), 'D': (45, 45, 45),
                'J': (70, 70, 70), 'P': (40, 40, 40)}
        cps = courtyard_polygons(b['courtyards']['top'])
        bodies = []
        for c in b['components']:
            if c.get('side', 'top') != 'top':
                continue
            cand = [p for p in cps if p.contains(_P(c['x'], c['y']))]
            if not cand:
                continue
            body = min(cand, key=lambda p: p.area).buffer(-0.6)
            if body.is_empty or body.geom_type != 'Polygon':
                continue
            pts = np.array([[(x - x0) * S, (y1 - y) * S] for x, y in body.exterior.coords], np.int32)
            bodies.append((pts, cols.get(c['ref'][0], (80, 80, 80))))
    imgs, corners = {}, {}
    for side, cu_key, m_key, s_key in [('top', 'top', 'f_mask', 'f_silk'), ('bottom', 'bottom', 'b_mask', 'b_silk')]:
        cu = raster(layer_to_islands(b[cu_key]), shape, x0, y1)
        mo = raster(layer_polys(find_layer(folder, m_key)), shape, x0, y1)
        sk = raster(layer_polys(find_layer(folder, s_key)), shape, x0, y1)
        flat = compose(cu, mo, sk, holes, board, style, bodies if side == 'top' else None)
        if side == 'bottom':
            flat = cv2.flip(flat, 1)          # lật bo trái-phải để chụp mặt dưới
        photo, dst = photo_effects(flat, rng, hard=hard)
        cv2.imwrite(str(out / f'{side}.jpg'), photo, [cv2.IMWRITE_JPEG_QUALITY, 70 if hard == 'lowres' else 92])
        corners[side] = dst                   # TL, TR, BR, BL theo ảnh chụp
    # hộp linh kiện (người dùng sẽ khoanh trên giao diện) – lấy từ courtyard, toạ độ chuẩn hoá theo mặt top
    polys = courtyard_polygons(b['courtyards']['top']) + courtyard_polygons(b['courtyards']['bottom'])
    W, H = (x1 - x0), (y1 - y0)
    comps = []
    from shapely.geometry import Point
    for c in b['components']:
        cand = [p for p in polys if p.contains(Point(c['x'], c['y']))]
        if not cand:
            continue
        bx0, by0, bx1, by1 = min(cand, key=lambda p: p.area).bounds
        comps.append({'ref': c['ref'], 'value': c.get('value', ''),
                      'box': [(bx0 - x0) / W, (y1 - by1) / H, (bx1 - x0) / W, (y1 - by0) / H]})
    # đáp án: mỗi chân (vị trí chuẩn hoá theo mặt top) -> ref, số chân, net
    truth, seen = [], set()
    for side in ('top', 'bottom'):
        for obj in b[side].objects:
            if type(obj).__name__ == 'Flash' and '.P' in obj.attrs and '.N' in obj.attrs:
                key = (round(obj.x, 3), round(obj.y, 3))
                if key in seen:
                    continue
                seen.add(key)
                truth.append({'x': (obj.x - x0) / W, 'y': (y1 - obj.y) / H, 'side': side,
                              'ref': obj.attrs['.P'][0], 'pin': obj.attrs['.P'][1], 'net': obj.attrs['.N'][0]})
    json.dump({'corners': corners, 'board_mm': [W, H], 'components': comps, 'pins': truth},
              open(out / 'truth.json', 'w'), indent=1, ensure_ascii=False)
    print(out, 'pins', len(truth), 'components', len(comps))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], style=sys.argv[3] if len(sys.argv) > 3 else 'green',
         hard=sys.argv[4] if len(sys.argv) > 4 else None)
