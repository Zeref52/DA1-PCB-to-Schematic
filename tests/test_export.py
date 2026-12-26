"""Kiểm thử xuất netlist KiCad: cú pháp S-expression đúng, đủ linh kiện, đủ net và chân."""
import json, sys
from pathlib import Path
import cv2
import pytest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tools'))
from src.core.loader import load_board
from src.core.netlist import extract_netlist
from src.core.export import kicad_netlist, from_gerber_result, from_image_result, parse_sexpr


def _section(tree, name):
    return next(x for x in tree[0] if isinstance(x, list) and x and x[0] == name)


def test_escape_and_skip():
    text = kicad_netlist([{'ref': 'R1', 'value': '1k "x"'}], [{'name': 'N1', 'pins': ['R1.1', 'TP3', 'U9.2']}])
    tree = parse_sexpr(text)
    comps = _section(tree, 'components')[1:]
    assert comps[0][2] == ['value', '1k "x"']
    nets = _section(tree, 'nets')[1:]
    assert len(nets) == 1 and len([x for x in nets[0] if x[0] == 'node']) == 1   # bỏ TP3 và U9 (không có)


@pytest.mark.parametrize('board', ['ecc83', 'sonde_xilinx'])
def test_gerber_export(board):
    r = extract_netlist(load_board(ROOT / 'data/boards' / board / 'gerber'))
    tree = parse_sexpr(from_gerber_result(r, board))
    comps = _section(tree, 'components')[1:]
    assert {c[1][1] for c in comps} == {c['ref'] for c in r['components']}
    nodes = {(nd[1][1], nd[2][1]) for net in _section(tree, 'nets')[1:] for nd in net if isinstance(nd, list) and nd[0] == 'node'}
    want = {tuple(p.rsplit('.', 1)) for n in r['nets'] for p in n['pads'] if p.split('.')[0] in {c['ref'] for c in r['components']}}
    assert nodes == want


def test_image_export(tmp_path):
    import make_photos
    from src.image.analyze import analyze
    make_photos.main(ROOT / 'data/boards/ecc83/gerber', tmp_path)
    t = json.load(open(tmp_path / 'truth.json'))
    r = analyze(cv2.imread(str(tmp_path / 'top.jpg')), cv2.imread(str(tmp_path / 'bottom.jpg')),
                t['corners'], t['components'], t['board_mm'])
    tree = parse_sexpr(from_image_result(r))
    assert len(_section(tree, 'nets')) - 1 == len([n for n in r['nets'] if any('.' in p for p in n['pins'])])
