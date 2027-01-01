"""Kiểm thử schematic có dây: ký hiệu theo loại, bố cục rút ngắn dây, SVG hợp lệ, đủ dây cho mọi net."""
import math, sys
import xml.etree.ElementTree as ET
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.core.loader import load_board
from src.core.netlist import extract_netlist
from src.schematic.wired import render_wired_svg, from_gerber_result, _place, _symbol, _kind, net_role


def test_kind_rules():
    assert _kind('R1', '10k') == 'R'
    assert _kind('C1', '100nF') == 'C'
    assert _kind('C2', '47uF') == 'CP'
    assert _kind('C3', '1uF', 'CP_Radial_D5') == 'CP'
    assert _kind('D1', 'BAT46') == 'D'
    assert _kind('D2', 'LED red') == 'LED'
    assert _kind('L1', '10uH') == 'L'
    assert _kind('J1', 'DB25') == 'CONN'
    assert _kind('U1', '74LS125') == 'IC'


@pytest.mark.parametrize('board', ['ecc83', 'sonde_xilinx'])
def test_wired_schematic(board):
    r = extract_netlist(load_board(ROOT / 'data/boards' / board / 'gerber'))
    comps, nets = from_gerber_result(r)
    svg = render_wired_svg(comps, nets)
    root = ET.fromstring(svg)                                   # SVG hợp lệ
    ns = '{http://www.w3.org/2000/svg}'
    kinds = {g.get('data-kind') for g in root.iter(ns + 'g')}
    assert {'R', 'IC'} <= kinds or {'R', 'CONN'} <= kinds
    wired = {pl.get('data-net') for pl in root.iter(ns + 'polyline')}
    marked = {g.get('data-net') for g in root.iter(ns + 'g') if g.get('data-role')}
    for n in nets:                  # net tín hiệu ≥ 2 chân có dây; net nguồn/mass/net lớn có ký hiệu ở chân
        if len(n['pins']) >= 2:
            if net_role(n['name'], len(n['pins'])) == 'wire':
                assert n['name'] in wired
            else:
                assert n['name'] in marked and n['name'] not in wired
    # bố cục tối ưu không làm dây dài hơn bố cục theo vị trí trên bo
    cs = [c for c in comps if c['pins']]
    syms = {c['ref']: _symbol(c['ref'], c['pins']) for c in cs}
    ncol = max(1, math.ceil(math.sqrt(len(cs) * 1.4)))
    _, before = _place(cs, syms, nets, ncol, 12, iters=0)
    _, after = _place(cs, syms, nets, ncol, 12)
    assert after <= before


def test_net_role():
    assert net_role('GND', 3) == 'ground'
    assert net_role('/VCC', 4) == 'power'
    assert net_role('+5V', 2) == 'power'
    assert net_role('/PWR_3,3-5V', 2) == 'power'
    assert net_role('3V3', 2) == 'power'
    assert net_role('N1', 20) == 'flag'
    assert net_role('N7', 3) == 'wire'
    assert net_role('/TDI-DIN', 2) == 'wire'
    assert net_role('Net-(U1A-O)', 4) == 'wire'


def _sonde():
    r = extract_netlist(load_board(ROOT / 'data/boards/sonde_xilinx/gerber'))
    return from_gerber_result(r)


def test_big_net_drawn_as_flags():
    # nhánh Gerber đặt tên net N1, N2… (tên gốc chỉ dùng chấm điểm) → net 23 chân N1 của sonde thành nhãn cờ
    comps, nets = _sonde()
    root = ET.fromstring(render_wired_svg(comps, nets))
    ns = '{http://www.w3.org/2000/svg}'
    big = max(nets, key=lambda n: len(n['pins']))
    assert len(big['pins']) > 12
    assert big['name'] not in {pl.get('data-net') for pl in root.iter(ns + 'polyline')}
    present = {p for c in comps for p in c['pins']}
    flags = [g for g in root.iter(ns + 'g') if g.get('data-role') == 'flag' and g.get('data-net') == big['name']]
    assert len(flags) == len([p for p in big['pins'] if p in present])


def test_power_symbols_off_keeps_wires():
    comps, nets = _sonde()
    root = ET.fromstring(render_wired_svg(comps, nets, power_symbols=False))
    ns = '{http://www.w3.org/2000/svg}'
    big = max(nets, key=lambda n: len(n['pins']))
    assert big['name'] in {pl.get('data-net') for pl in root.iter(ns + 'polyline')}


def test_special_chars_and_single_pin_ground():
    comps = [{'ref': 'R1', 'value': '10k', 'x': 0, 'y': 0, 'pins': ['R1.1', 'R1.2']},
             {'ref': 'R2', 'value': '1k', 'x': 1, 'y': 0, 'pins': ['R2.1', 'R2.2']}]
    nets = [{'name': 'GND', 'pins': ['R1.1']}, {'name': '/A&B*', 'pins': ['R1.2', 'R2.1']},
            {'name': '+5V', 'pins': ['R2.2']}]
    root = ET.fromstring(render_wired_svg(comps, nets))      # parse được: tên net đã escape
    ns = '{http://www.w3.org/2000/svg}'
    roles = {(g.get('data-net'), g.get('data-role')) for g in root.iter(ns + 'g') if g.get('data-role')}
    assert ('GND', 'ground') in roles and ('+5V', 'power') in roles


def test_ground_names_strict_and_labelled():
    assert net_role('GND_SENSE', 2) == 'wire'
    assert net_role('0V8', 2) == 'power'          # ray 0,8 V, không phải mass
    assert net_role('0V', 3) == 'ground'
    assert net_role('AGND', 3) == 'ground'
    comps = [{'ref': 'R1', 'value': '', 'x': 0, 'y': 0, 'pins': ['R1.1', 'R1.2']}]
    root = ET.fromstring(render_wired_svg(comps, [{'name': 'AGND', 'pins': ['R1.1']}, {'name': 'GND', 'pins': ['R1.2']}]))
    ns = '{http://www.w3.org/2000/svg}'
    texts = {g.get('data-net'): [t.text for t in g.iter(ns + 'text')] for g in root.iter(ns + 'g') if g.get('data-role')}
    assert texts['AGND'] == ['AGND'] and texts['GND'] == []    # mass khác GND phải ghi tên để không lẫn


def test_flags_do_not_cover_wires():
    comps, nets = _sonde()
    root = ET.fromstring(render_wired_svg(comps, nets))
    ns = '{http://www.w3.org/2000/svg}'
    boxes = []
    for g in root.iter(ns + 'g'):
        if g.get('data-role') == 'flag':
            pts = [tuple(map(float, p.split(','))) for p in g.find(ns + 'polygon').get('points').split()]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            boxes.append((min(xs), min(ys), max(xs), max(ys)))
    for pl in root.iter(ns + 'polyline'):
        pts = [tuple(map(float, p.split(','))) for p in pl.get('points').split()]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            for bx0, by0, bx1, by1 in boxes:
                hit = (min(x1, x2) < bx1 and max(x1, x2) > bx0 and min(y1, y2) < by1 and max(y1, y2) > by0)
                assert not hit, (pl.get('data-net'), (x1, y1, x2, y2), (bx0, by0, bx1, by1))
