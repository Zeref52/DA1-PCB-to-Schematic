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


def render_wired_svg(components, nets, big_net=12):
    """components: [{'ref','value','x','y','pins':[tên chân theo thứ tự số]}]
    nets: [{'name','pins':[...]}]. Net nhiều hơn `big_net` chân (thường là GND/VCC) vẫn được
    nối dây nhưng vẽ mảnh hơn và có thêm nhãn ở từng chân."""
    comps = [c for c in components if c['pins']]
    if not comps:
        return '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="40"><text x="10" y="25">Không có linh kiện</text></svg>'
    ncol = max(1, math.ceil(math.sqrt(len(comps) * 1.4)))
    comps.sort(key=lambda c: c['y'])
    rows = [comps[i:i + ncol] for i in range(0, len(comps), ncol)]
    for r in rows:
        r.sort(key=lambda c: c['x'])
    syms = {c['ref']: _symbol(c['ref'], c['pins']) for c in comps}
    cw = max(s[0] for s in syms.values()) + 2 * STUB + GAP
    row_h = [max(syms[c['ref']][1] for c in r) + 40 + GAP for r in rows]
    row_y = [sum(row_h[:i]) for i in range(len(rows))]
    W, H = ncol * cw + GAP, sum(row_h) + GAP

    pin_pos, pin_cell, out = {}, {}, []
    for ri, r in enumerate(rows):
        for ci, c in enumerate(r):
            w, h, pts = syms[c['ref']]
            ox = GAP + ci * cw + (cw - GAP - w) / 2
            oy = GAP + row_y[ri] + 20
            out.append(f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{w}" height="{h}" fill="#fffef5" stroke="#333" stroke-width="1.4"/>')
            out.append(f'<text x="{ox + w / 2:.1f}" y="{oy - 6:.1f}" text-anchor="middle" font-size="12" font-weight="bold">{escape(c["ref"])}</text>')
            if c.get('value'):
                out.append(f'<text x="{ox + w / 2:.1f}" y="{oy + h + 13:.1f}" text-anchor="middle" font-size="10" fill="#555">{escape(str(c["value"]))}</text>')
            for p, (dx, dy, sd) in pts.items():
                x0 = ox + (0 if sd == 'L' else w)
                x1, y1 = ox + dx, oy + dy
                out.append(f'<line x1="{x0:.1f}" y1="{y1:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="#333"/>')
                num = p.split('.')[-1]
                tx = x0 + (4 if sd == 'L' else -4)
                out.append(f'<text x="{tx:.1f}" y="{y1 + 3.5:.1f}" font-size="9" text-anchor="{"start" if sd == "L" else "end"}" fill="#333">{escape(num)}</text>')
                pin_pos[p] = (x1, y1, sd)
                pin_cell[p] = (ri, ci)

    def vchan(p, lane):
        ri, ci = pin_cell[p]
        sd = pin_pos[p][2]
        base = GAP + ci * cw - GAP / 2 if sd == 'L' else GAP + (ci + 1) * cw - GAP / 2
        return base + lane

    def hchan(ri, below, lane):
        y = GAP + row_y[ri] + (row_h[ri] - GAP / 2 if below else -GAP / 2)
        return y + lane

    wires = []
    for k, n in enumerate(nets):
        pins = [p for p in n['pins'] if p in pin_pos]
        if len(pins) < 2:
            continue
        color = '#000000' if len(pins) > big_net else PALETTE[k % len(PALETTE)]
        lane = ((k % 13) - 6) * 3.2
        G = nx.Graph()
        for i, a in enumerate(pins):
            for b in pins[i + 1:]:
                (xa, ya, _), (xb, yb, _) = pin_pos[a], pin_pos[b]
                G.add_edge(a, b, weight=abs(xa - xb) + abs(ya - yb))
        sw = 1.0 if len(pins) > big_net else 1.6
        for a, b in nx.minimum_spanning_edges(G, data=False):
            (xa, ya, _), (xb, yb, _) = pin_pos[a], pin_pos[b]
            ra, rb = pin_cell[a][0], pin_cell[b][0]
            xs, xt = vchan(a, lane), vchan(b, lane)
            if ra == rb:
                yc = hchan(ra, True, lane)
            else:
                yc = hchan(ra, rb > ra, lane)
            pts = [(xa, ya), (xs, ya), (xs, yc), (xt, yc), (xt, yb), (xb, yb)]
            d = ' '.join(f'{x:.1f},{y:.1f}' for x, y in pts)
            wires.append(f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="{sw}" data-net="{escape(n["name"])}"/>')
        for p in pins:
            x, y, sd = pin_pos[p]
            wires.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.4" fill="{color}" data-net="{escape(n["name"])}"/>')
        first = pins[0]
        x, y, sd = pin_pos[first]
        wires.append(f'<text x="{x + (-3 if sd == "L" else 3):.1f}" y="{y - 4:.1f}" font-size="9" fill="{color}" '
                     f'text-anchor="{"end" if sd == "L" else "start"}" data-net="{escape(n["name"])}">{escape(n["name"])}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H:.0f}" viewBox="0 0 {W:.0f} {H:.0f}" '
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
