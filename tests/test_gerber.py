"""Kiểm thử nhánh Gerber trên các bo mẫu."""
import sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.core.loader import load_board
from src.core.netlist import extract_netlist
from src.core.evaluate import ground_truth, score


@pytest.mark.parametrize('board', ['ecc83', 'sonde_xilinx'])
def test_gerber_f1(board):
    b = load_board(ROOT / 'data/boards' / board / 'gerber')
    r = extract_netlist(b)
    s = score(r, ground_truth({'top': b['top'], 'bottom': b['bottom']}))
    assert s['f1'] == 1.0
