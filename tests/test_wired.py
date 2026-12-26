"""Kiểm thử schematic có dây: ký hiệu theo loại, bố cục rút ngắn dây, SVG hợp lệ, đủ dây cho mọi net."""
import math, sys
import xml.etree.ElementTree as ET
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.core.loader import load_board
from src.core.netlist import extract_netlist
from src.schematic.wired import render_wired_svg, from_gerber_result, _place, _symbol, _kind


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
    for n in nets:                                              # mọi net ≥ 2 chân đều có dây
        if len(n['pins']) >= 2:
            assert n['name'] in wired
    # bố cục tối ưu không làm dây dài hơn bố cục theo vị trí trên bo
    cs = [c for c in comps if c['pins']]
    syms = {c['ref']: _symbol(c['ref'], c['pins']) for c in cs}
    ncol = max(1, math.ceil(math.sqrt(len(cs) * 1.4)))
    _, before = _place(cs, syms, nets, ncol, 12, iters=0)
    _, after = _place(cs, syms, nets, ncol, 12)
    assert after <= before
