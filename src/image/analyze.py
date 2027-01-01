"""Từ 2 ảnh chụp (mặt top, mặt bottom) → netlist có đánh số đầy đủ.

Các bước:
 1. Nắn thẳng 2 ảnh theo 4 góc bo; lật ảnh bottom trái-phải để trùng toạ độ với top.
 2. Tách đồng, pad, lỗ khoan (segment.py). Mỗi mảng đồng liền nhau = 1 đảo đồng.
 3. Lỗ khoan / chân xuyên lỗ nối đảo mặt trên với đảo mặt dưới → đồ thị → mỗi nhóm liên thông = 1 net.
 4. Pad nằm trong hộp linh kiện (người dùng khoanh) = chân của linh kiện đó; đánh số chân.
 5. Đánh số: linh kiện (theo tên người dùng đặt), chân (R1.1…), đảo đồng (T1… mặt trên, B1… mặt dưới),
    via (V1…), net (N1…), và mô tả đường đi của từng net qua các đảo và via.
"""
import cv2
import numpy as np
from collections import Counter, defaultdict

from .align import rectify_pair
from .segment import DEFAULT_PARAMS, rectify, output_size, segment, apply_edits, islands as label_islands, _disk


# ----------------------------------------------------------------------------- tiện ích
class DSU:
    def __init__(self):
        self.p = {}

    def find(self, a):
        self.p.setdefault(a, a)
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def _ring_label(lab, x, y, r_in, r_out):
    """Nhãn đảo đồng sát mép lỗ khoan: dò từng vành tròn từ trong ra ngoài, gặp đồng ở vành nào
    thì lấy nhãn phổ biến nhất ở vành đó. Như vậy lấy đúng vành pad của lỗ, không lấn sang
    vùng đồng bên ngoài khe hở cách điện."""
    h, w = lab.shape
    R = int(np.ceil(r_out)) + 2
    x0, x1 = int(max(0, x - R)), int(min(w, x + R + 1))
    y0, y1 = int(max(0, y - R)), int(min(h, y + R + 1))
    sub = lab[y0:y1, x0:x1]
    yy, xx = np.mgrid[y0:y1, x0:x1]
    d = np.hypot(xx - x, yy - y)
    rr = r_in
    while rr <= r_out:
        band = sub[(d >= rr) & (d < rr + 1.5)]
        band = band[band > 0]
        if band.size:
            return int(Counter(band.tolist()).most_common(1)[0][0])
        rr += 1.0
    return 0


def _pads(pad_mask, ppm):
    """Tách từng pad từ mặt nạ pad: tâm, diện tích, độ 'vuông' (để tìm chân 1)."""
    out = []
    cnts, _ = cv2.findContours(pad_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in cnts:
        area = cv2.contourArea(c)
        if area < (0.4 * ppm) ** 2:
            continue
        m = cv2.moments(c)
        (rw, rh) = cv2.minAreaRect(c)[1]
        rect = area / max(rw * rh, 1)            # ≈1: vuông/chữ nhật, ≈0.785: tròn
        out.append({'x': m['m10'] / m['m00'], 'y': m['m01'] / m['m00'], 'area': area,
                    'rect': rect, 'contour': c})
    return out


# ----------------------------------------------------------------------------- đánh số chân
def number_pins(pads, ppm, force_p1=None, info=None):
    """Đánh số chân trong một linh kiện. Chân 1 = pad 'vuông' nhất (quy ước footprint);
    nếu không có pad vuông rõ ràng thì lấy pad gần góc trên-trái nhất.
    Thứ tự: 2 chân → chân còn lại; 1 hàng → dọc theo hàng; 2 hàng (DIP) → hình chữ U;
    còn lại (đế tròn, lưới) → quay quanh tâm, ngược chiều kim đồng hồ."""
    n = len(pads)
    if n == 0:
        return []
    rects = [p['rect'] for p in pads]
    order_r = sorted(range(n), key=lambda i: -rects[i])
    guessed = False                                             # chân 1 chỉ là đoán (không có dấu hiệu)
    if force_p1 is not None:
        p1 = force_p1
    elif rects[order_r[0]] > 0.88 and (n == 1 or rects[order_r[1]] < rects[order_r[0]] - 0.06):
        p1 = order_r[0]
    else:
        p1 = min(range(n), key=lambda i: pads[i]['x'] + pads[i]['y'])
        guessed = True
    if info is not None:
        info['guessed'] = guessed
    if n <= 2:
        return [p1] + [i for i in range(n) if i != p1]
    P = np.array([[p['x'], p['y']] for p in pads])
    C = P - P.mean(0)
    _, _, vt = np.linalg.svd(C, full_matrices=False)
    a, b = C @ vt[0], C @ vt[1]
    if np.ptp(b) < 0.6 * ppm:                                   # một hàng
        idx = sorted(range(n), key=lambda i: a[i])
        return idx if idx[0] == p1 or abs(a[p1] - a[idx[0]]) < abs(a[p1] - a[idx[-1]]) else idx[::-1]
    # hai hàng thẳng (DIP, header 2 hàng). Thử cả hai trục chính: DIP-8 có hộp chân gần vuông
    # (7,62 x 7,62 mm) nên trục chính của SVD không chắc là trục dọc theo hàng.
    for a, b in ((C @ vt[0], C @ vt[1]), (C @ vt[1], C @ vt[0])):
        gap_order = np.sort(b)
        gaps = np.diff(gap_order)
        k = int(np.argmax(gaps))
        cut = (gap_order[k] + gap_order[k + 1]) / 2
        rowA = [i for i in range(n) if (b[i] < cut) == (b[p1] < cut)]
        rowB = [i for i in range(n) if i not in rowA]
        straight = all(len(r) >= 2 and np.ptp(b[r]) < 0.5 * ppm for r in (rowA, rowB))
        if gaps[k] > 1.0 * ppm and straight:
            sgn = 1 if a[p1] <= np.median(a[rowA]) else -1
            rowA.sort(key=lambda i: sgn * a[i])
            rowB.sort(key=lambda i: -sgn * a[i])
            return rowA + rowB
    ang = np.arctan2(C[:, 1], C[:, 0])                         # quanh tâm
    if guessed:
        # đế tròn không có pad vuông (đế đèn noval/miniature, IC vỏ tròn): các chân cách đều và chừa một
        # khoảng trống ở chỗ giữa chân cuối và chân 1 → chân 1 là chân ngay sau khoảng trống lớn nhất
        # theo chiều đánh số (ngược chiều kim đồng hồ trên màn hình)
        o = sorted(range(n), key=lambda i: -ang[i])            # thứ tự theo chiều đánh số
        gaps = [(ang[o[j]] - ang[o[(j + 1) % n]]) % (2 * np.pi) for j in range(n)]
        g = int(np.argmax(gaps))
        if gaps[g] > 1.5 * np.median(gaps):
            p1 = o[(g + 1) % n]
    rel = (ang[p1] - ang) % (2 * np.pi)                        # giảm góc = ngược chiều kim đồng hồ trên màn hình
    return sorted(range(n), key=lambda i: rel[i])


# ----------------------------------------------------------------------------- chương trình chính
def analyze(top_img, bottom_img, corners, components, board_mm=None, params=None, edits=None):
    """top_img/bottom_img: ảnh BGR (numpy) hoặc None.
    corners: {'top': [[x,y]*4], 'bottom': [[x,y]*4]} – góc bo TL, TR, BR, BL theo ảnh chụp.
    components: [{'ref': 'R1', 'value': '10k', 'box': [x0, y0, x1, y1]}] – toạ độ 0..1 theo mặt top.
    board_mm: [rộng, cao] của bo (mm), không bắt buộc.
    edits: {'top': [nét cọ], 'bottom': [nét cọ]} – sửa tay mặt nạ đồng (xem segment.apply_edits).
    components[i]['pin1']: [x, y] (0..1) – người dùng bấm chọn chân 1, không bắt buộc."""
    p = {**DEFAULT_PARAMS, **(params or {})}
    ppm = p['px_per_mm']
    ref_corners = corners.get('top') or corners.get('bottom')
    W, H = output_size(ref_corners, board_mm, ppm)
    if not board_mm:
        ppm = W / 100.0 if W else ppm               # không biết kích thước thật: coi bo rộng 100 mm
        p['px_per_mm'] = ppm
    # --- hộp linh kiện (px) – cần trước khi tách đồng để bỏ qua thân linh kiện ---
    comps = []
    for c in components:
        x0, y0, x1, y1 = c['box']
        comps.append({'ref': c['ref'], 'value': c.get('value', ''), 'pin1': c.get('pin1'),
                      'box': [min(x0, x1) * W, min(y0, y1) * H, max(x0, x1) * W, max(y0, y1) * H]})
    p['_boxes'] = [c['box'] for c in comps]
    sides = {}
    flats, align_info = rectify_pair(top_img, bottom_img, corners, (W, H), p)
    for side, flat in flats.items():
        seg = segment(flat, p)
        if edits and edits.get(side):
            seg['copper'] = apply_edits(seg['copper'], edits[side])
        lab, info = label_islands(seg['copper'], p['min_island_mm2'] * ppm * ppm)
        sides[side] = {'img': flat, 'seg': seg, 'lab': lab, 'info': {i['label']: i for i in info},
                       'pads': _pads(seg['pad'], ppm)}
    if not sides:
        raise ValueError('Cần ít nhất một ảnh kèm 4 góc bo')

    def comp_at(x, y):
        inside = [c for c in comps if c['box'][0] <= x <= c['box'][2] and c['box'][1] <= y <= c['box'][3]]
        return min(inside, key=lambda c: (c['box'][2] - c['box'][0]) * (c['box'][3] - c['box'][1])) if inside else None

    # --- gộp pad hai mặt thành chân ---
    pins = []
    for side in ('top', 'bottom'):
        if side not in sides:
            continue
        for pd in sides[side]['pads']:
            near = [q for q in pins if np.hypot(q['x'] - pd['x'], q['y'] - pd['y']) < 1.1 * ppm]
            if near:
                near[0]['sides'].append(side)
                near[0]['pads'][side] = pd
                continue
            pins.append({'x': pd['x'], 'y': pd['y'], 'sides': [side], 'pads': {side: pd}, 'rect': pd['rect']})
    # lỗ khoan trong hộp linh kiện mà chưa có pad → vẫn coi là chân (pad bị thiếc/linh kiện che)
    all_holes = []
    for side in sides:
        for h in sides[side]['seg']['holes']:
            if not any(np.hypot(h['x'] - q['x'], h['y'] - q['y']) < 0.8 * ppm for q in all_holes):
                all_holes.append(dict(h))
    for h in all_holes:
        hit = [q for q in pins if np.hypot(q['x'] - h['x'], q['y'] - h['y']) < max(h['r'] + 0.3 * ppm, 0.8 * ppm)]
        if hit:
            hit[0]['hole'] = h
            h['pin'] = True
        elif comp_at(h['x'], h['y']):
            pins.append({'x': h['x'], 'y': h['y'], 'sides': list(sides), 'pads': {}, 'rect': 0.78, 'hole': h})
            h['pin'] = True

    # pad tròn chỉ thấy ở một mặt, nằm trong hộp linh kiện, không thấy lỗ (bị thiếc lấp / thân linh kiện che)
    # → coi là chân xuyên lỗ: nối với đồng mặt kia. Pad chữ nhật một mặt (connector cạnh bo, linh kiện dán) giữ nguyên.
    if len(sides) == 2:
        for q in pins:
            if 'hole' not in q and len(q['sides']) == 1 and q['rect'] < 0.9 and comp_at(q['x'], q['y']):
                pd = next(iter(q['pads'].values()))
                q['hole'] = {'x': q['x'], 'y': q['y'], 'r': max(1.0, np.sqrt(pd['area'] / np.pi) * 0.5), 'guess': True}

    # --- đảo đồng của từng chân, đồ thị nối hai mặt ---
    dsu = DSU()
    S = {'top': 'T', 'bottom': 'B'}
    for q in pins:
        q['islands'] = {}
        check = list(sides) if 'hole' in q else q['sides']
        for side in check:
            lab = sides[side]['lab']
            pd = q['pads'].get(side)
            if pd is not None:
                m = np.zeros(lab.shape, np.uint8)
                cv2.drawContours(m, [pd['contour']], -1, 1, -1)
                vals = lab[(m > 0) & (lab > 0)]
                l = int(Counter(vals.tolist()).most_common(1)[0][0]) if vals.size else 0
            else:
                r = q.get('hole', {}).get('r', 0.4 * ppm)
                l = _ring_label(lab, q['x'], q['y'], r + 1, r + 0.5 * ppm)
            if l:
                q['islands'][side] = l
                dsu.find((side, l))
        ks = [(s, l) for s, l in q['islands'].items()]
        for k in ks[1:]:
            dsu.union(ks[0], k)
    vias = []
    for h in all_holes:
        if h.get('pin'):
            continue
        links = {}
        for side in sides:
            l = _ring_label(sides[side]['lab'], h['x'], h['y'], h['r'] + 1, h['r'] + 0.5 * ppm)
            if l:
                links[side] = l
        if len(links) == 2:
            dsu.union(('top', links['top']), ('bottom', links['bottom']))
        vias.append({**h, 'islands': links})

    # --- gán chân vào linh kiện và đánh số ---
    by_comp = defaultdict(list)
    for q in pins:
        c = comp_at(q['x'], q['y'])
        q['ref'] = c['ref'] if c else None
        by_comp[q['ref']].append(q)
    for ref, lst in by_comp.items():
        if ref is None:
            for k, q in enumerate(sorted(lst, key=lambda q: (q['y'], q['x'])), 1):
                q['number'], q['name'] = k, f'TP{k}'          # pad lẻ (điểm đo, pad không thuộc linh kiện)
            continue
        tops = [q for q in lst if q['sides'] == ['top'] and 'hole' not in q]
        bots = [q for q in lst if q['sides'] == ['bottom'] and 'hole' not in q]
        if tops and bots and len(tops) + len(bots) == len(lst):
            # connector cắm cạnh bo: chân dán ở cả hai mặt → đánh số hết mặt trên rồi đến mặt dưới,
            # cùng chiều với mặt trên
            # mặt có nhiều chân hơn được đánh số trước (DB9: 5+4, DB25: 13+12)
            first, second = (tops, bots) if len(tops) >= len(bots) else (bots, tops)
            seq = [first[i] for i in number_pins(first, ppm)]
            d = np.array([seq[-1]['x'] - seq[0]['x'], seq[-1]['y'] - seq[0]['y']]) if len(seq) > 1 else np.array([0, 1])
            seq += sorted(second, key=lambda q: q['x'] * d[0] + q['y'] * d[1])
        else:
            c = next(c for c in comps if c['ref'] == ref)
            force = None
            if c.get('pin1'):                       # người dùng bấm chọn chân 1
                px, py = c['pin1'][0] * W, c['pin1'][1] * H
                force = min(range(len(lst)), key=lambda i: np.hypot(lst[i]['x'] - px, lst[i]['y'] - py))
                lst[force]['pin1_marked'] = True
            info = {}
            seq = [lst[i] for i in number_pins(lst, ppm, force, info)]
            if not info.get('guessed') and seq:
                seq[0]['pin1_marked'] = True       # chân 1 có dấu hiệu (pad vuông hoặc người dùng chọn)
        for k, q in enumerate(seq, 1):
            q['number'], q['name'] = k, f'{ref}.{k}'

    # --- đặt tên đảo đồng có ý nghĩa (chạm chân hoặc via), net, via ---
    used = defaultdict(set)
    for q in pins:
        for s, l in q['islands'].items():
            used[s].add(l)
    for v in vias:
        for s, l in v['islands'].items():
            used[s].add(l)
    # đảo chỉ gồm đúng 1 pad (không có đường mạch, không via) thì không đánh số cho đỡ rối;
    # vẫn dùng nội bộ để nối hai mặt
    touch = defaultdict(int)
    for q in pins:
        for s_, l in q['islands'].items():
            touch[(s_, l)] += 1
    for v in vias:
        for s_, l in v['islands'].items():
            touch[(s_, l)] += 2
    island_name = {}
    for side in sides:
        info = sides[side]['info']
        real = [l for l in used[side] if touch[(side, l)] > 1 or info[l]['area'] > 6 * ppm * ppm]
        ordered = sorted(real, key=lambda l: (round(info[l]['cy'] / (5 * ppm)), info[l]['cx']))
        for k, l in enumerate(ordered, 1):
            island_name[(side, l)] = f'{S[side]}{k}'
    vias.sort(key=lambda v: (round(v['y'] / (5 * ppm)), v['x']))
    for k, v in enumerate(vias, 1):
        v['id'] = f'V{k}'

    groups = defaultdict(list)
    for q in pins:
        if q['islands']:
            groups[dsu.find(next(iter(q['islands'].items())))].append(q)
        else:
            groups[('nc', id(q))].append(q)
    ordered_groups = sorted(groups.values(), key=lambda g: (-len(g), min(q['y'] for q in g)))
    root_to_net = {}
    for k, g in enumerate(ordered_groups, 1):
        name = f'N{k}' if g[0]['islands'] else 'NC'
        for q in g:
            q['net'] = name
        if g[0]['islands']:
            root_to_net[dsu.find(next(iter(g[0]['islands'].items())))] = name

    # --- bảng đảo đồng ---
    isl = {}
    for (side, l), name in island_name.items():
        info = sides[side]['info'][l]
        mask = (sides[side]['lab'] == l).astype(np.uint8)
        dist = cv2.distanceTransform(mask, cv2.DIST_L2, 3)
        yy, xx = np.unravel_index(int(np.argmax(dist)), dist.shape)
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        contour = [] if not cnts else cv2.approxPolyDP(max(cnts, key=cv2.contourArea), 1.0, True)[:, 0, :].tolist()
        isl[name] = {'id': name, 'side': side, 'label': l, 'area_mm2': round(info['area'] / ppm / ppm, 2),
                     'x': float(xx), 'y': float(yy), 'pins': [], 'components': [], 'vias': [],
                     'net': root_to_net.get(dsu.find((side, l)), 'NC'), 'contour': contour}
    for q in pins:
        q['island_ids'] = {s: island_name[(s, l)] for s, l in q['islands'].items() if (s, l) in island_name}
        for s, iid in q['island_ids'].items():
            isl[iid]['pins'].append(q['name'])
            if q['ref'] and q['ref'] not in isl[iid]['components']:
                isl[iid]['components'].append(q['ref'])
    for v in vias:
        v['island_ids'] = {s: island_name[(s, l)] for s, l in v['islands'].items() if (s, l) in island_name}
        for iid in v['island_ids'].values():
            isl[iid]['vias'].append(v['id'])
        v['net'] = root_to_net.get(dsu.find(next(iter(v['islands'].items()))), 'NC') if v['islands'] else 'NC'

    # --- net và đường đi ---
    nets = []
    for g in ordered_groups:
        name = g[0]['net']
        if name == 'NC':
            continue
        iids = sorted({iid for q in g for iid in q['island_ids'].values()} |
                      {iid for v in vias if v['net'] == name for iid in v['island_ids'].values()})
        nets.append({'name': name, 'pins': sorted(q['name'] for q in g),
                     'components': sorted({q['ref'] for q in g if q['ref']}),
                     'islands': iids, 'vias': [v['id'] for v in vias if v['net'] == name],
                     'route': _route(name, g, vias, isl)})

    return {
        'board': {'width_px': W, 'height_px': H, 'px_per_mm': ppm, 'board_mm': board_mm},
        'align': align_info,
        'components': [{'ref': c['ref'], 'value': c['value'], 'box': c['box'],
                        'pins': [q['name'] for q in sorted(by_comp.get(c['ref'], []), key=lambda q: q['number'])]}
                       for c in comps],
        'pins': [{'name': q['name'], 'ref': q['ref'], 'number': q['number'], 'x': q['x'], 'y': q['y'],
                  'sides': q['sides'], 'islands': q['island_ids'], 'net': q['net'],
                  'tht': 'hole' in q, 'pin1_marked': q.get('pin1_marked', False)} for q in pins],
        'islands': sorted(isl.values(), key=lambda i: (i['side'] != 'top', int(i['id'][1:]))),
        'vias': [{'id': v['id'], 'x': v['x'], 'y': v['y'], 'r': v['r'], 'islands': v['island_ids'], 'net': v['net']} for v in vias],
        'nets': nets,
        'bridges': _bridges(sides, pins, ppm),
        '_sides': sides,          # dùng nội bộ để vẽ ảnh chú thích, không trả qua API
    }


def _bridges(sides, pins, ppm, max_gap_mm=1.2, min_cover=0.6):
    """Gợi ý nối chỗ đường đồng bị vệt in lụa cắt đứt.
    Với mỗi chân linh kiện nằm một mình một net (net 1 chân), tìm đảo đồng gần nhất thuộc net khác (có chân linh kiện)
    mà khe hở giữa hai bên ngắn (≤ max_gap_mm) và phần lớn khe (≥ min_cover) là vệt in lụa hoặc đồng – tức là đồng có
    thể vẫn chạy bên dưới nét in lụa. Khe là nền trống (khoảng cách an toàn thật giữa hai đường mạch) thì không gợi ý.
    Trả về [{'side', 'pin', 'to_pin', 'gap_mm', 'r', 'points': [[x, y], [x, y]]}] – người dùng bấm "Nối thử" mới áp dụng."""
    count = Counter(q['net'] for q in pins)
    by_isl = defaultdict(list)
    for q in pins:
        if q['ref']:
            for s_, l in q['islands'].items():
                by_isl[(s_, l)].append(q)
    out, rad = [], int(round(max_gap_mm * ppm))
    for q in pins:
        if not q['ref'] or q['net'] == 'NC' or count[q['net']] != 1:
            continue
        best = None
        for side, l in q['islands'].items():
            sd = sides[side]
            lab, silk = sd['lab'], sd['seg']['silk']
            ys, xs = np.nonzero(lab == l)
            if not len(xs):
                continue
            y0, y1 = max(0, ys.min() - rad), min(lab.shape[0], ys.max() + rad + 1)
            x0, x1 = max(0, xs.min() - rad), min(lab.shape[1], xs.max() + rad + 1)
            roi = lab[y0:y1, x0:x1]
            me = (roi == l).astype(np.uint8)
            dist = cv2.distanceTransform(1 - me, cv2.DIST_L2, 3)
            near = (dist <= rad) & (roi > 0) & (roi != l)
            glare = sd['seg'].get('glare')
            passable = cv2.dilate(silk[y0:y1, x0:x1], _disk(2)) > 0
            if glare is not None:
                passable &= glare[y0:y1, x0:x1] == 0
            for l2 in np.unique(roi[near]):
                owners = [o for o in by_isl.get((side, int(l2)), []) if o['net'] != q['net']]
                if not owners:
                    continue
                cand = near & (roi == l2)
                k = int(np.argmin(np.where(cand, dist, np.inf)))
                by, bx = divmod(k, roi.shape[1])
                my, mx = np.nonzero(me)
                j = int(np.argmin((mx - bx) ** 2 + (my - by) ** 2))
                ax, ay = int(mx[j]), int(my[j])
                n = max(2, int(np.hypot(bx - ax, by - ay)))
                tx = np.linspace(ax, bx, n).round().astype(int)
                ty = np.linspace(ay, by, n).round().astype(int)
                lane = roi[ty, tx]
                gapmask = (lane != l) & (lane != l2)              # phần khe thật sự (bỏ hai đầu nằm trên đồng)
                if (lane[gapmask] > 0).any():                     # khe cắt qua đảo đồng thứ ba → không nối
                    continue
                cover = float(passable[ty, tx][gapmask].mean()) if gapmask.any() else 1.0
                gap = float(np.hypot(bx - ax, by - ay)) / ppm
                if cover < min_cover or gap > max_gap_mm:
                    continue
                if best is None or (cover, -gap) > (best['cover'], -best['gap_mm']):
                    best = {'cover': round(cover, 2), 'side': side, 'pin': q['name'], 'to_pin': sorted(o['name'] for o in owners)[0],
                            'gap_mm': round(gap, 2), 'r': max(2, int(round(0.25 * ppm))),
                            'points': [[ax + x0, ay + y0], [int(bx) + x0, int(by) + y0]]}
        if best:
            out.append(best)
    return out


def _route(name, g, vias, isl):
    """Mô tả đường đi của một net: đi qua các đảo đồng nào, nối sang mặt kia qua via/chân xuyên lỗ nào,
    mỗi đảo nối những chân nào. Duyệt theo chiều rộng từ đảo chứa chân đầu tiên."""
    adj = defaultdict(list)
    for q in g:                                   # chân xuyên lỗ nối 2 đảo hai mặt
        ids = list(q['island_ids'].values())
        if len(ids) == 2:
            adj[ids[0]].append((ids[1], q['name']))
            adj[ids[1]].append((ids[0], q['name']))
    for v in vias:
        if v['net'] == name and len(v['island_ids']) == 2:
            a, b = v['island_ids']['top'], v['island_ids']['bottom']
            adj[a].append((b, v['id']))
            adj[b].append((a, v['id']))
    start = next((iid for q in sorted(g, key=lambda q: q['name']) for iid in q['island_ids'].values()), None)
    if start is None:
        return []
    steps, seen, queue = [], {start}, [(start, None, None)]
    while queue:
        cur, frm, via = queue.pop(0)
        steps.append({'island': cur, 'side': isl[cur]['side'], 'from': frm, 'through': via,
                      'pins': sorted(isl[cur]['pins'])})
        for nxt, through in sorted(adj[cur]):
            if nxt not in seen:
                seen.add(nxt)
                queue.append((nxt, cur, through))
    return steps


def route_text(net):
    """Chuỗi dễ đọc, ví dụ: 'T3 [R1.2, C1.1] →(V2)→ B5 [U1.4]'."""
    parts = []
    for st in net['route']:
        seg = f"{st['island']} [{', '.join(st['pins'])}]" if st['pins'] else st['island']
        parts.append(seg if st['from'] is None else f"→({st['through']})→ {seg}")
    return ' '.join(parts)
