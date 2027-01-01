"""Schematic có dây nối thật giữa các chân (không chỉ ghi nhãn net).

Bố cục: linh kiện xếp thành lưới theo vị trí trên bo (hàng theo y, cột theo x), nên schematic
gần giống bố cục bo. Mỗi linh kiện là một ký hiệu hộp: linh kiện 2 chân nằm ngang (chân 1 trái,
chân 2 phải); linh kiện nhiều chân chia nửa đầu bên trái, nửa sau bên phải (kiểu IC).

Đi dây: mỗi net nối các chân bằng cây khung nhỏ nhất (NetworkX). Mỗi cạnh đi theo các "kênh"
trống giữa các ô lưới: ra kênh dọc cạnh chân nguồn → kênh ngang giữa hai hàng → kênh dọc cạnh
chân đích → vào chân đích. Vì kênh nằm ngoài ký hiệu nên dây không bao giờ cắt qua linh kiện.
Mỗi net có một làn lệch nhẹ và một màu riêng để dễ phân biệt.
"""
import math
import re
from collections import defaultdict
from html import escape
import networkx as nx

PITCH, STUB, BOX_W, GAP = 18, 16, 90, 70
PALETTE = ['#c0392b', '#2471a3', '#1e8449', '#b9770e', '#7d3c98', '#117a65', '#a04000', '#2e4053',
           '#d35400', '#1f618d', '#239b56', '#af601a', '#6c3483', '#148f77', '#922b21', '#283747']


_GROUND = re.compile(r'^(?:(?:GND|AGND|DGND|PGND|VSS|EARTH|GROUND)(?![A-Z0-9])(?!_?SENSE)|0V(?![\d.]))', re.I)
_POWER = re.compile(r'(?<![A-Z])(VCC|VDD|VEE|VBAT|VIN)(?![A-Z])|PWR|(?<![\w.])\+?\d+(\.\d+)?V\d*(?![\w])|(?<![\w])\d+V\d+', re.I)


def net_role(name, n_pins, big_net=12):
    """Cách vẽ một net trong schematic:
    'ground' – net mass (GND, VSS…): ký hiệu đất ở từng chân, không kéo dây;
    'power'  – net nguồn (VCC, VDD, +5V, 3V3, PWR…): ký hiệu nguồn ở từng chân;
    'flag'   – net quá nhiều chân (> big_net) không rõ tên: nhãn cờ ghi tên net ở từng chân;
    'wire'   – còn lại: nối dây như thường."""
    n = (name or '').lstrip('/')
    if _GROUND.match(n):
        return 'ground'
    if _POWER.search(n):
        return 'power'
    if n_pins > big_net:
        return 'flag'
    return 'wire'


def _symbol_extent(role, name):
    """Khoảng ký hiệu chìa ra ngoài đầu chân theo phương ngang (px) – để chừa chỗ trong kênh đi dây."""
    if role == 'flag':
        return 9 + 5 + 6 + 5.2 * len(name)
    if role == 'power':
        return 9 + max(7, 2.4 * len(name))
    return 9 + 7 if role == 'ground' else 0


def _role_symbol(role, name, x, y, side):
    """Ký hiệu đặt ở đầu ngoài của chân (x, y); side 'L' = chân bên trái (ký hiệu chìa sang trái)."""
    d = -1 if side == 'L' else 1
    xe = x + d * 9
    nm = escape(name)
    g = [f'<g data-net="{nm}" data-role="{role}" stroke="#000" stroke-width="1.3" fill="none">',
         f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{xe:.1f}" y2="{y:.1f}"/>']
    if role == 'ground':
        g.append(f'<line x1="{xe:.1f}" y1="{y:.1f}" x2="{xe:.1f}" y2="{y + 8:.1f}"/>')
        for i, hw in enumerate((7, 4.5, 2)):
            yy = y + 8 + i * 3
            g.append(f'<line x1="{xe - hw:.1f}" y1="{yy:.1f}" x2="{xe + hw:.1f}" y2="{yy:.1f}"/>')
        if name.lstrip('/').upper() != 'GND':          # mass khác (AGND, VSS…) ghi tên để không lẫn với GND
            g.append(f'<text x="{xe:.1f}" y="{y + 24:.1f}" font-size="7.5" text-anchor="middle" fill="#000" stroke="none">{nm}</text>')
    elif role == 'power':
        g.append(f'<line x1="{xe:.1f}" y1="{y:.1f}" x2="{xe:.1f}" y2="{y - 8:.1f}"/>')
        g.append(f'<line x1="{xe - 7:.1f}" y1="{y - 8:.1f}" x2="{xe + 7:.1f}" y2="{y - 8:.1f}"/>')
        g.append(f'<text x="{xe:.1f}" y="{y - 11:.1f}" font-size="8" text-anchor="middle" fill="#000" stroke="none">{nm}</text>')
    else:                                                        # nhãn cờ
        w = 6 + 5.2 * len(name)
        x2 = xe + d * w
        pts = [(xe, y), (xe + d * 5, y - 6), (x2, y - 6), (x2, y + 6), (xe + d * 5, y + 6)]
        g.append('<polygon points="' + ' '.join(f'{a:.1f},{b:.1f}' for a, b in pts) + '" fill="#fff"/>')
        g.append(f'<text x="{(xe + d * 5 + x2) / 2:.1f}" y="{y + 3:.1f}" font-size="8.5" text-anchor="middle" fill="#000" stroke="none">{nm}</text>')
    g.append('</g>')
    return ''.join(g)


def _kind(ref, value='', footprint=''):
    """Loại ký hiệu theo tiền tố tên linh kiện (quy ước IEC/KiCad) và giá trị/footprint."""
    import re
    r = ref.upper()
    v, f = str(value or '').upper().replace('µ', 'U'), str(footprint or '').upper()
    pre = re.match(r'[A-Z]+', r)
    pre = pre.group(0) if pre else ''
    if pre in ('R', 'RV', 'VR'):
        return 'R'
    if pre == 'C':
        m = re.match(r'([0-9.,]+)\s*U', v)
        big = m and float(m.group(1).replace(',', '.') or 0) >= 10
        return 'CP' if f.startswith('CP') or 'ELEC' in f or big else 'C'
    if pre in ('LED',) or 'LED' in v:
        return 'LED'
    if pre == 'D':
        return 'D'
    if pre in ('L', 'FB'):
        return 'L'
    if pre in ('J', 'P', 'CN', 'CON', 'X', 'K'):
        return 'CONN'
    return 'IC'


def _symbol(ref, pins):
    """Kích thước hộp và toạ độ tương đối của đầu chân (điểm nối dây) cho mỗi chân."""
    n = len(pins)
    if n <= 2:
        w, h = 56, 22
        pts = {pins[0]: (-STUB, h / 2, 'L')}
        if n == 2:
            pts[pins[1]] = (w + STUB, h / 2, 'R')
        return w, h, pts
    left = pins[:math.ceil(n / 2)]
    right = pins[math.ceil(n / 2):][::-1]
    rows = max(len(left), len(right))
    w, h = BOX_W, (rows + 1) * PITCH
    pts = {}
    for i, p in enumerate(left):
        pts[p] = (-STUB, (i + 1) * PITCH, 'L')
    for i, p in enumerate(right):
        pts[p] = (w + STUB, (i + 1) * PITCH, 'R')
    return w, h, pts


def _body(kind, ox, oy, w, h, n):
    """Vẽ thân ký hiệu. Linh kiện 2 chân: chân 1 ở trái, chân 2 ở phải (trục giữa y = oy + h/2)."""
    cy = oy + h / 2
    L, R = ox, ox + w
    st = 'stroke="#222" stroke-width="1.5" fill="none"'
    if n <= 2 and kind == 'R':                                         # điện trở: đường zigzag
        a, b = L + 10, R - 10
        pts = [(L, cy), (a, cy)]
        for i in range(6):
            pts.append((a + (b - a) * (i + 0.5) / 6, cy + (-6 if i % 2 == 0 else 6)))
        pts += [(b, cy), (R, cy)]
        return f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" {st}/>'
    if n <= 2 and kind in ('C', 'CP'):                                 # tụ: hai bản cực
        m = (L + R) / 2
        out = [f'<line x1="{L}" y1="{cy}" x2="{m - 4}" y2="{cy}" {st}/>', f'<line x1="{m + 4}" y1="{cy}" x2="{R}" y2="{cy}" {st}/>',
               f'<line x1="{m - 4}" y1="{cy - 10}" x2="{m - 4}" y2="{cy + 10}" {st}/>']
        if kind == 'CP':                                               # tụ phân cực: bản cong + dấu "+" ở chân 1
            out.append(f'<path d="M{m + 7} {cy - 10} Q{m + 2} {cy} {m + 7} {cy + 10}" {st}/>')
            out.append(f'<text x="{m - 12}" y="{cy - 6}" font-size="10" fill="#222">+</text>')
        else:
            out.append(f'<line x1="{m + 4}" y1="{cy - 10}" x2="{m + 4}" y2="{cy + 10}" {st}/>')
        return ''.join(out)
    if n <= 2 and kind in ('D', 'LED'):                                # diode: chân 1 = K (vạch), chân 2 = A
        m = (L + R) / 2
        out = [f'<line x1="{L}" y1="{cy}" x2="{m - 7}" y2="{cy}" {st}/>', f'<line x1="{m + 7}" y1="{cy}" x2="{R}" y2="{cy}" {st}/>',
               f'<polygon points="{m + 7},{cy - 8} {m + 7},{cy + 8} {m - 7},{cy}" fill="#fffef5" stroke="#222" stroke-width="1.5"/>',
               f'<line x1="{m - 7}" y1="{cy - 8}" x2="{m - 7}" y2="{cy + 8}" {st}/>']
        if kind == 'LED':
            for dx in (0, 6):
                out.append(f'<path d="M{m + dx - 2} {cy - 10} l6 -7 m-3 0 l3 0 l0 3" {st}/>')
        return ''.join(out)
    if n <= 2 and kind == 'L':                                         # cuộn cảm: các vòng cung
        a, b = L + 8, R - 8
        d = f'M{L} {cy} L{a} {cy} ' + ' '.join(f'A{(b - a) / 8:.1f} {(b - a) / 8:.1f} 0 0 1 {a + (b - a) * (i + 1) / 4:.1f} {cy}' for i in range(4))
        return f'<path d="{d} L{R} {cy}" {st}/>'
    fill = '#eaf3fb' if kind == 'CONN' else '#fffef5'
    out = f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{w}" height="{h}" fill="{fill}" stroke="#333" stroke-width="1.4"/>'
    if kind == 'IC' and n > 2:                                         # IC: khuyết đánh dấu chân 1
        out += f'<path d="M{ox + w / 2 - 6:.1f} {oy:.1f} A6 6 0 0 0 {ox + w / 2 + 6:.1f} {oy:.1f}" stroke="#333" stroke-width="1.2" fill="none"/>'
    return out


def _place(comps, syms, nets, ncol, big_net, iters=4000, seed=0):
    """Đặt linh kiện vào lưới ô. Khởi đầu theo vị trí trên bo (hàng theo y, cột theo x), sau đó
    hoán đổi từng cặp ô (kể cả ô trống) và giữ lại phép hoán đổi nào làm giảm tổng chiều dài dây
    ước lượng (HPWL: nửa chu vi hình chữ nhật bao các chân của mỗi net). Net quá nhiều chân
    (GND/VCC) không tính vì nối khắp nơi. Kết quả: linh kiện nối nhiều với nhau nằm gần nhau."""
    import random
    n = len(comps)
    nrow = math.ceil(n / ncol)
    slots = [None] * (nrow * ncol)
    order = sorted(comps, key=lambda c: c['y'])
    rows0 = [sorted(order[i:i + ncol], key=lambda c: c['x']) for i in range(0, n, ncol)]
    for ri, r in enumerate(rows0):
        for ci, c in enumerate(r):
            slots[ri * ncol + ci] = c['ref']
    CW = max(s[0] for s in syms.values()) + 2 * STUB + 64
    RH = max(s[1] for s in syms.values()) + 86
    pin_of = {}
    for c in comps:
        for p, (dx, dy, sd) in syms[c['ref']][2].items():
            pin_of[p] = (c['ref'], dx + CW / 2 - syms[c['ref']][0] / 2, dy)
    use = [[p for p in nt['pins'] if p in pin_of] for nt in nets]
    use = [ps for ps in use if 2 <= len(ps) <= big_net]

    def cost(where):
        tot = 0.0
        for ps in use:
            xs, ys = [], []
            for p in ps:
                ref, dx, dy = pin_of[p]
                k = where[ref]
                xs.append((k % ncol) * CW + dx)
                ys.append((k // ncol) * RH + dy)
            tot += max(xs) - min(xs) + max(ys) - min(ys)
        return tot

    where = {ref: k for k, ref in enumerate(slots) if ref}
    best = cost(where)
    rng = random.Random(seed)
    m = len(slots)
    for _ in range(iters if m > 1 else 0):
        i, j = rng.randrange(m), rng.randrange(m)
        if i == j or (slots[i] is None and slots[j] is None):
            continue
        slots[i], slots[j] = slots[j], slots[i]
        for k in (i, j):
            if slots[k]:
                where[slots[k]] = k
        c = cost(where)
        if c < best:
            best = c
        else:
            slots[i], slots[j] = slots[j], slots[i]
            for k in (i, j):
                if slots[k]:
                    where[slots[k]] = k
    by = {c['ref']: c for c in comps}
    rows = [[by[r] if r else None for r in slots[ri * ncol:(ri + 1) * ncol]] for ri in range(nrow)]
    return [r for r in rows if any(r)], best


def render_wired_svg(components, nets, big_net=12, lane_gap=8, min_gap=40, optimize=True, power_symbols=True):
    """components: [{'ref','value','x','y','pins':[tên chân theo thứ tự số]}]
    nets: [{'name','pins':[...]}].

    Đi dây theo kênh, mỗi net một làn riêng:
      - Kênh dọc nằm giữa hai cột ô lưới, kênh ngang nằm giữa hai hàng.
      - Mỗi cạnh của cây khung nhỏ nhất đi: chân nguồn → kênh dọc cạnh chân → kênh ngang →
        kênh dọc cạnh chân đích → chân đích.
      - Trong mỗi kênh, mỗi net được cấp một làn riêng cách nhau `lane_gap` px, nên dây của các
        net khác nhau chỉ cắt nhau chứ không bao giờ chồng lên nhau. Độ rộng kênh tự nới theo số làn.
      - Net vào kênh từ ô bên trái được xếp làn bên trái, net từ ô bên phải xếp làn bên phải,
        để đoạn dây ngang từ chân vào làn ít bị cắt nhau.
    Net mass/nguồn (theo tên) và net nhiều hơn `big_net` chân không kéo dây: mỗi chân có ký hiệu đất,
    ký hiệu nguồn hoặc nhãn cờ ghi tên net (xem net_role). power_symbols=False: mọi net đều nối dây."""
    comps = [c for c in components if c['pins']]
    if not comps:
        return '<svg xmlns="http://www.w3.org/2000/svg" width="260" height="40"><text x="10" y="25">Không có linh kiện</text></svg>'
    ncol = max(1, math.ceil(math.sqrt(len(comps) * 1.4)))
    syms = {c['ref']: _symbol(c['ref'], c['pins']) for c in comps}
    present = {p for c in comps for p in c['pins']}
    role = {k: (net_role(n['name'], sum(p in present for p in n['pins']), big_net) if power_symbols else 'wire')
            for k, n in enumerate(nets)}
    wire_nets = [n for k, n in enumerate(nets) if role[k] == 'wire']
    rows, _ = (_place(comps, syms, wire_nets, ncol, big_net) if optimize
               else _place(comps, syms, wire_nets, ncol, big_net, iters=0))
    nrow = len(rows)
    cell_w = max(s[0] for s in syms.values()) + 2 * STUB + 24
    row_h = [max(syms[c['ref']][1] for c in r if c) + 46 for r in rows]

    pin_rel = {}
    for ri, r in enumerate(rows):
        for ci, c in enumerate(r):
            if c is None:
                continue
            w, h, pts = syms[c['ref']]
            ox, oy = (cell_w - w) / 2, 22
            for p, (dx, dy, sd) in pts.items():
                pin_rel[p] = (ri, ci, ox + dx, oy + dy, sd, ox, w)

    est = {p: (v[1] * (cell_w + min_gap) + v[2], sum(row_h[:v[0]]) + v[0] * min_gap + v[3]) for p, v in pin_rel.items()}
    edges = []
    for k, n in enumerate(nets):
        pins = [p for p in n['pins'] if p in pin_rel]
        if len(pins) < 2 or role[k] != 'wire':
            continue
        G = nx.Graph()
        for i, a in enumerate(pins):
            for b in pins[i + 1:]:
                G.add_edge(a, b, weight=abs(est[a][0] - est[b][0]) + abs(est[a][1] - est[b][1]))
        for a, b in nx.minimum_spanning_edges(G, data=False):
            edges.append((k, n['name'], a, b))

    def vbound(p):
        ri, ci, *_, sd, _o, _w = pin_rel[p]
        return ci if sd == 'L' else ci + 1

    def hbound(ra, rb):
        if ra == rb:
            return ra + 1
        return ra + 1 if rb > ra else ra

    vuse, huse = defaultdict(dict), defaultdict(dict)
    for k, name, a, b in edges:
        for p in (a, b):
            side = 'from_left' if pin_rel[p][4] == 'R' else 'from_right'
            vuse[vbound(p)].setdefault(k, set()).add(side)
        if vbound(a) != vbound(b):
            huse[hbound(pin_rel[a][0], pin_rel[b][0])].setdefault(k, set())
    vlane, hlane = {}, {}
    for bnd, used in vuse.items():
        order = sorted(used, key=lambda k: (0 if used[k] == {'from_left'} else 2 if used[k] == {'from_right'} else 1, k))
        for i, k in enumerate(order):
            vlane[(bnd, k)] = i
    for bnd, used in huse.items():
        for i, k in enumerate(sorted(used)):
            hlane[(bnd, k)] = i
    # chừa chỗ cho ký hiệu nguồn/mass/nhãn cờ ở hai mép kênh dọc: chân phải (R) của cột bên trái chìa
    # vào mép trái kênh, chân trái (L) của cột bên phải chìa vào mép phải kênh
    margin = (cell_w - max(s[0] for s in syms.values())) / 2 - STUB    # khoảng trống sẵn có giữa đầu chân và mép ô
    ext_l, ext_r = defaultdict(float), defaultdict(float)
    for k, n in enumerate(nets):
        if role[k] == 'wire':
            continue
        e = _symbol_extent(role[k], n['name'])
        for p in n['pins']:
            if p in pin_rel:
                ri, ci, _x, _y, sd, _o, _w = pin_rel[p]
                if sd == 'R':
                    ext_l[ci + 1] = max(ext_l[ci + 1], e - margin + 4)
                else:
                    ext_r[ci] = max(ext_r[ci], e - margin + 4)
    ext_l = {b: max(0.0, v) for b, v in ext_l.items()}
    ext_r = {b: max(0.0, v) for b, v in ext_r.items()}
    vw = [max(min_gap, ext_l.get(b, 0) + (len(vuse.get(b, {})) + 1) * lane_gap + ext_r.get(b, 0)) for b in range(ncol + 1)]
    hw = [max(min_gap, (len(huse.get(b, {})) + 1) * lane_gap) for b in range(nrow + 1)]
    col_x = [sum(vw[:c + 1]) + c * cell_w for c in range(ncol)]
    row_y = [sum(hw[:r + 1]) + sum(row_h[:r]) for r in range(nrow)]
    vstart = [sum(vw[:b]) + b * cell_w for b in range(ncol + 1)]
    hstart = [sum(hw[:b]) + sum(row_h[:b]) for b in range(nrow + 1)]
    Wt, Ht = vstart[-1] + vw[-1], hstart[-1] + hw[-1]

    out, pin_pos = [], {}
    for ri, r in enumerate(rows):
        for ci, c in enumerate(r):
            if c is None:
                continue
            w, h, pts = syms[c['ref']]
            ox, oy = col_x[ci] + (cell_w - w) / 2, row_y[ri] + 22
            kind = _kind(c['ref'], c.get('value', ''), c.get('footprint', ''))
            out.append(f'<g data-ref="{escape(c["ref"])}" data-kind="{kind}">' + _body(kind, ox, oy, w, h, len(c['pins'])) + '</g>')
            out.append(f'<text x="{ox + w / 2:.1f}" y="{oy - 6:.1f}" text-anchor="middle" font-size="12" font-weight="bold">{escape(c["ref"])}</text>')
            if c.get('value'):
                out.append(f'<text x="{ox + w / 2:.1f}" y="{oy + h + 13:.1f}" text-anchor="middle" font-size="10" fill="#555">{escape(str(c["value"]))}</text>')
            for p, (dx, dy, sd) in pts.items():
                x0 = ox + (0 if sd == 'L' else w)
                x1, y1 = ox + dx, oy + dy
                out.append(f'<line x1="{x0:.1f}" y1="{y1:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="#333"/>')
                if len(c['pins']) <= 2:                     # ký hiệu 2 chân: số chân ghi phía trên chân
                    out.append(f'<text x="{(x0 + x1) / 2:.1f}" y="{y1 - 3:.1f}" font-size="8" text-anchor="middle" fill="#666">{escape(p.split(".")[-1])}</text>')
                else:
                    tx = x0 + (4 if sd == 'L' else -4)
                    out.append(f'<text x="{tx:.1f}" y="{y1 + 3.5:.1f}" font-size="9" text-anchor="{"start" if sd == "L" else "end"}" fill="#333">{escape(p.split(".")[-1])}</text>')
                pin_pos[p] = (x1, y1)

    wires, color_of, size_of = [], {}, {}
    for k, n in enumerate(nets):
        cnt = sum(p in pin_pos for p in n['pins'])
        size_of[k] = cnt
        color_of[k] = '#000000' if cnt > big_net else PALETTE[k % len(PALETTE)]
    for k, name, a, b in edges:
        (xa, ya), (xb, yb) = pin_pos[a], pin_pos[b]
        bs, bt = vbound(a), vbound(b)
        hb = hbound(pin_rel[a][0], pin_rel[b][0])
        xs = vstart[bs] + ext_l.get(bs, 0) + (vlane[(bs, k)] + 1) * lane_gap
        xt = vstart[bt] + ext_l.get(bt, 0) + (vlane[(bt, k)] + 1) * lane_gap
        if bs == bt:                                   # cùng kênh dọc: đi thẳng trong kênh, không vòng xuống kênh ngang
            pts = [(xa, ya), (xs, ya), (xs, yb), (xb, yb)]
        else:
            yc = hstart[hb] + (hlane[(hb, k)] + 1) * lane_gap
            pts = [(xa, ya), (xs, ya), (xs, yc), (xt, yc), (xt, yb), (xb, yb)]
        d = ' '.join(f'{x:.1f},{y:.1f}' for x, y in pts)
        sw = 1.1 if size_of[k] > big_net else 1.7
        wires.append(f'<polyline points="{d}" fill="none" stroke="{color_of[k]}" stroke-width="{sw}" '
                     f'stroke-linejoin="round" data-net="{escape(name)}"/>')
    for k, n in enumerate(nets):
        pins = [p for p in n['pins'] if p in pin_pos]
        if role[k] != 'wire':
            for p in pins:
                x, y = pin_pos[p]
                wires.append(_role_symbol(role[k], n['name'], x, y, pin_rel[p][4]))
            continue
        if len(pins) < 2:
            continue
        for p in pins:
            x, y = pin_pos[p]
            wires.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.6" fill="{color_of[k]}" data-net="{escape(n["name"])}"/>')
        x, y = pin_pos[pins[0]]
        sd = pin_rel[pins[0]][4]
        wires.append(f'<text x="{x + (-3 if sd == "L" else 3):.1f}" y="{y - 4:.1f}" font-size="9" fill="{color_of[k]}" '
                     f'text-anchor="{"end" if sd == "L" else "start"}" data-net="{escape(n["name"])}">{escape(n["name"])}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wt:.0f}" height="{Ht:.0f}" viewBox="0 0 {Wt:.0f} {Ht:.0f}" '
            f'font-family="Arial, sans-serif"><rect width="100%" height="100%" fill="white"/>'
            + ''.join(wires) + ''.join(out) + '</svg>')


def from_image_result(r):
    """Chuyển kết quả xử lý ảnh sang đầu vào của render_wired_svg."""
    comps = []
    for c in r['components']:
        x0, y0, x1, y1 = c['box']
        comps.append({'ref': c['ref'], 'value': c.get('value', ''), 'x': (x0 + x1) / 2, 'y': (y0 + y1) / 2,
                      'pins': c['pins']})
    return comps, [{'name': n['name'], 'pins': n['pins']} for n in r['nets']]


def from_gerber_result(r):
    """Chuyển kết quả nhánh Gerber (netlist.extract_netlist) sang đầu vào của render_wired_svg."""
    by = {}
    for p in r['pads']:
        if p.get('ref'):
            by.setdefault(p['ref'], []).append(p)
    comps = []
    for c in r['components']:
        ps = sorted(by.get(c['ref'], []), key=lambda p: int(p['name'].split('.')[-1]))
        comps.append({'ref': c['ref'], 'value': c.get('value', ''), 'footprint': c.get('footprint', ''), 'x': c['x'], 'y': -c['y'],
                      'pins': [p['name'] for p in ps]})
    return comps, [{'name': n['name'], 'pins': n['pads']} for n in r['nets']]
