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
from collections import defaultdict
from html import escape
import networkx as nx

PITCH, STUB, BOX_W, GAP = 18, 16, 90, 70
PALETTE = ['#c0392b', '#2471a3', '#1e8449', '#b9770e', '#7d3c98', '#117a65', '#a04000', '#2e4053',
           '#d35400', '#1f618d', '#239b56', '#af601a', '#6c3483', '#148f77', '#922b21', '#283747']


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


def render_wired_svg(components, nets, big_net=12, lane_gap=8, min_gap=40):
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
    Net nhiều hơn `big_net` chân (thường là GND/VCC) vẽ màu đen, nét mảnh hơn."""
    comps = [c for c in components if c['pins']]
    if not comps:
        return '<svg xmlns="http://www.w3.org/2000/svg" width="260" height="40"><text x="10" y="25">Không có linh kiện</text></svg>'
    ncol = max(1, math.ceil(math.sqrt(len(comps) * 1.4)))
    comps.sort(key=lambda c: c['y'])
    rows = [comps[i:i + ncol] for i in range(0, len(comps), ncol)]
    for r in rows:
        r.sort(key=lambda c: c['x'])
    nrow = len(rows)
    syms = {c['ref']: _symbol(c['ref'], c['pins']) for c in comps}
    cell_w = max(s[0] for s in syms.values()) + 2 * STUB + 24
    row_h = [max(syms[c['ref']][1] for c in r) + 46 for r in rows]

    # --- vị trí tương đối của chân trong ô: (hàng, cột, dx, dy, bên) ---
    pin_rel = {}
    for ri, r in enumerate(rows):
        for ci, c in enumerate(r):
            w, h, pts = syms[c['ref']]
            ox, oy = (cell_w - w) / 2, 22
            for p, (dx, dy, sd) in pts.items():
                pin_rel[p] = (ri, ci, ox + dx, oy + dy, sd, ox, w)

    # --- cây khung nhỏ nhất của từng net (theo vị trí lưới ước lượng) ---
    est = {p: (v[1] * (cell_w + min_gap) + v[2], sum(row_h[:v[0]]) + v[0] * min_gap + v[3]) for p, v in pin_rel.items()}
    edges = []                                   # (k, tên net, chân a, chân b)
    for k, n in enumerate(nets):
        pins = [p for p in n['pins'] if p in pin_rel]
        if len(pins) < 2:
            continue
        G = nx.Graph()
        for i, a in enumerate(pins):
            for b in pins[i + 1:]:
                G.add_edge(a, b, weight=abs(est[a][0] - est[b][0]) + abs(est[a][1] - est[b][1]))
        for a, b in nx.minimum_spanning_edges(G, data=False):
            edges.append((k, n['name'], a, b))

    def vbound(p):                               # chỉ số kênh dọc cạnh chân (0..ncol)
        ri, ci, *_, sd, _o, _w = pin_rel[p]
        return ci if sd == 'L' else ci + 1

    def hbound(ra, rb):                          # chỉ số kênh ngang (0..nrow)
        if ra == rb:
            return ra + 1
        return ra + 1 if rb > ra else ra

    # --- cấp làn: mỗi kênh, mỗi net một làn ---
    vuse, huse = defaultdict(dict), defaultdict(dict)
    for k, name, a, b in edges:
        for p in (a, b):
            side = 'from_left' if pin_rel[p][4] == 'R' else 'from_right'
            d = vuse[vbound(p)].setdefault(k, set())
            d.add(side)
        huse[hbound(pin_rel[a][0], pin_rel[b][0])].setdefault(k, set())
    vlane, hlane = {}, {}
    for bnd, used in vuse.items():
        order = sorted(used, key=lambda k: (0 if used[k] == {'from_left'} else 2 if used[k] == {'from_right'} else 1, k))
        for i, k in enumerate(order):
            vlane[(bnd, k)] = i
    for bnd, used in huse.items():
        for i, k in enumerate(sorted(used)):
            hlane[(bnd, k)] = i
    vw = [max(min_gap, (len(vuse.get(b, {})) + 1) * lane_gap) for b in range(ncol + 1)]
    hw = [max(min_gap, (len(huse.get(b, {})) + 1) * lane_gap) for b in range(nrow + 1)]
    col_x = [sum(vw[:c + 1]) + c * cell_w for c in range(ncol)]          # mép trái ô cột c
    row_y = [sum(hw[:r + 1]) + sum(row_h[:r]) for r in range(nrow)]       # mép trên ô hàng r
    vstart = [sum(vw[:b]) + b * cell_w for b in range(ncol + 1)]          # mép trái kênh dọc b
    hstart = [sum(hw[:b]) + sum(row_h[:b]) for b in range(nrow + 1)]      # mép trên kênh ngang b
    Wt, Ht = vstart[-1] + vw[-1], hstart[-1] + hw[-1]

    # --- vẽ ký hiệu ---
    out, pin_pos = [], {}
    for ri, r in enumerate(rows):
        for ci, c in enumerate(r):
            w, h, pts = syms[c['ref']]
            ox, oy = col_x[ci] + (cell_w - w) / 2, row_y[ri] + 22
            out.append(f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{w}" height="{h}" fill="#fffef5" stroke="#333" stroke-width="1.4"/>')
            out.append(f'<text x="{ox + w / 2:.1f}" y="{oy - 6:.1f}" text-anchor="middle" font-size="12" font-weight="bold">{escape(c["ref"])}</text>')
            if c.get('value'):
                out.append(f'<text x="{ox + w / 2:.1f}" y="{oy + h + 13:.1f}" text-anchor="middle" font-size="10" fill="#555">{escape(str(c["value"]))}</text>')
            for p, (dx, dy, sd) in pts.items():
                x0 = ox + (0 if sd == 'L' else w)
                x1, y1 = ox + dx, oy + dy
                out.append(f'<line x1="{x0:.1f}" y1="{y1:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="#333"/>')
                tx = x0 + (4 if sd == 'L' else -4)
                out.append(f'<text x="{tx:.1f}" y="{y1 + 3.5:.1f}" font-size="9" text-anchor="{"start" if sd == "L" else "end"}" fill="#333">{escape(p.split(".")[-1])}</text>')
                pin_pos[p] = (x1, y1)

    # --- vẽ dây ---
    wires, color_of, size_of = [], {}, {}
    for k, n in enumerate(nets):
        cnt = sum(p in pin_pos for p in n['pins'])
        size_of[k] = cnt
        color_of[k] = '#000000' if cnt > big_net else PALETTE[k % len(PALETTE)]
    for k, name, a, b in edges:
        (xa, ya), (xb, yb) = pin_pos[a], pin_pos[b]
        bs, bt = vbound(a), vbound(b)
        hb = hbound(pin_rel[a][0], pin_rel[b][0])
        xs = vstart[bs] + (vlane[(bs, k)] + 1) * lane_gap
        xt = vstart[bt] + (vlane[(bt, k)] + 1) * lane_gap
        yc = hstart[hb] + (hlane[(hb, k)] + 1) * lane_gap
        pts = [(xa, ya), (xs, ya), (xs, yc), (xt, yc), (xt, yb), (xb, yb)]
        d = ' '.join(f'{x:.1f},{y:.1f}' for x, y in pts)
        sw = 1.1 if size_of[k] > big_net else 1.7
        wires.append(f'<polyline points="{d}" fill="none" stroke="{color_of[k]}" stroke-width="{sw}" '
                     f'stroke-linejoin="round" data-net="{escape(name)}"/>')
    for k, n in enumerate(nets):
        pins = [p for p in n['pins'] if p in pin_pos]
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
        comps.append({'ref': c['ref'], 'value': c.get('value', ''), 'x': c['x'], 'y': -c['y'],
                      'pins': [p['name'] for p in ps]})
    return comps, [{'name': n['name'], 'pins': n['pads']} for n in r['nets']]
