"""Kiểm tra net trước khi xuất (giống ERC/DRC của KiCad) và đặt tên net theo chân."""
from src.core.check import check_nets, apply_net_labels


def _r(comps, nets, pins=None):
    """Kết quả dạng nhánh ảnh tối giản."""
    if pins is None:
        pins = [{'name': p, 'ref': p.split('.')[0] if '.' in p else None, 'net': n['name']}
                for n in nets for p in n['pins']]
    return {'components': comps, 'nets': nets, 'pins': pins,
            'islands': [{'id': 'T1', 'net': nets[0]['name'] if nets else 'NC'}],
            'vias': [{'id': 'V1', 'net': nets[0]['name'] if nets else 'NC'}]}


def codes(res):
    return sorted(c['code'] for c in check_nets(res))


def test_clean_board_has_no_problems():
    r = _r([{'ref': 'R1', 'pins': ['R1.1', 'R1.2']}, {'ref': 'C1', 'pins': ['C1.1', 'C1.2']}],
           [{'name': 'N1', 'pins': ['R1.1', 'C1.1']}, {'name': 'N2', 'pins': ['R1.2', 'C1.2']}])
    assert check_nets(r) == []


def test_two_pin_part_shorted():
    r = _r([{'ref': 'R1', 'pins': ['R1.1', 'R1.2']}, {'ref': 'C1', 'pins': ['C1.1', 'C1.2']}],
           [{'name': 'N1', 'pins': ['R1.1', 'R1.2', 'C1.1', 'C1.2']}])
    out = check_nets(r)
    short = [c for c in out if c['code'] == 'short2']
    assert {c['refs'][0] for c in short} == {'R1', 'C1'}
    assert all(c['level'] == 'error' and c['net'] == 'N1' for c in short)


def test_single_pin_net_and_open_pin():
    comps = [{'ref': 'U1', 'pins': ['U1.1', 'U1.2', 'U1.3']}, {'ref': 'R1', 'pins': ['R1.1', 'R1.2']}]
    nets = [{'name': 'N1', 'pins': ['U1.1', 'R1.1']}, {'name': 'N2', 'pins': ['U1.2']}, {'name': 'N3', 'pins': ['R1.2', 'U1.1x']}]
    pins = [{'name': 'U1.1', 'ref': 'U1', 'net': 'N1'}, {'name': 'R1.1', 'ref': 'R1', 'net': 'N1'},
            {'name': 'U1.2', 'ref': 'U1', 'net': 'N2'}, {'name': 'U1.3', 'ref': 'U1', 'net': 'NC'},
            {'name': 'R1.2', 'ref': 'R1', 'net': 'N3'}, {'name': 'U1.1x', 'ref': None, 'net': 'N3'}]
    out = check_nets(_r(comps, nets, pins))
    single = [c for c in out if c['code'] == 'single']
    assert [c['net'] for c in single] == ['N2'] and single[0]['pins'] == ['U1.2']
    opn = [c for c in out if c['code'] == 'open']
    assert opn and opn[0]['pins'] == ['U1.3']


def test_component_without_pins_and_all_pins_one_net():
    comps = [{'ref': 'U9', 'pins': []}, {'ref': 'U1', 'pins': ['U1.1', 'U1.2', 'U1.3']}, {'ref': 'R1', 'pins': ['R1.1', 'R1.2']}]
    nets = [{'name': 'N1', 'pins': ['U1.1', 'U1.2', 'U1.3', 'R1.1']}, {'name': 'N2', 'pins': ['R1.2', 'R1.1b']}]
    out = check_nets(_r(comps, nets))
    assert any(c['code'] == 'nopins' and c['refs'] == ['U9'] for c in out)
    assert any(c['code'] == 'allsame' and c['refs'] == ['U1'] for c in out)


def test_big_net_warned_unless_named_power():
    comps = [{'ref': f'R{i}', 'pins': [f'R{i}.1', f'R{i}.2']} for i in range(1, 16)]
    big = {'name': 'N1', 'pins': [f'R{i}.1' for i in range(1, 16)]}
    rest = [{'name': f'N{i + 1}', 'pins': [f'R{i}.2', f'R{i % 15 + 1}.2']} for i in range(1, 16)]
    assert 'big' in codes(_r(comps, [big] + rest))
    big['name'] = 'GND'
    assert 'big' not in codes(_r(comps, [big] + rest))


def test_test_points_reported_once_as_info():
    comps = [{'ref': 'R1', 'pins': ['R1.1', 'R1.2']}]
    nets = [{'name': 'N1', 'pins': ['R1.1', 'TP1']}, {'name': 'N2', 'pins': ['R1.2', 'TP2']}]
    pins = [{'name': 'R1.1', 'ref': 'R1', 'net': 'N1'}, {'name': 'TP1', 'ref': None, 'net': 'N1'},
            {'name': 'R1.2', 'ref': 'R1', 'net': 'N2'}, {'name': 'TP2', 'ref': None, 'net': 'N2'}]
    tp = [c for c in check_nets(_r(comps, nets, pins)) if c['code'] == 'tp']
    assert len(tp) == 1 and tp[0]['level'] == 'info' and tp[0]['pins'] == ['TP1', 'TP2']


def test_checks_sorted_errors_first():
    r = _r([{'ref': 'R1', 'pins': ['R1.1', 'R1.2']}, {'ref': 'U1', 'pins': ['U1.1', 'U1.2']}],
           [{'name': 'N1', 'pins': ['R1.1', 'R1.2']}, {'name': 'N2', 'pins': ['U1.1']}, {'name': 'N3', 'pins': ['U1.2', 'TPx']}])
    lv = [c['level'] for c in check_nets(r)]
    order = {'error': 0, 'warn': 1, 'info': 2}
    assert lv == sorted(lv, key=order.get)


# ---------------------------------------------------------------- đặt tên net
def test_apply_labels_renames_everywhere_and_keeps_original():
    r = _r([{'ref': 'R1', 'pins': ['R1.1', 'R1.2']}],
           [{'name': 'N1', 'pins': ['R1.1']}, {'name': 'N2', 'pins': ['R1.2']}])
    out = apply_net_labels(r, {'R1.1': 'GND'})
    assert [n['name'] for n in out['nets']] == ['GND', 'N2']
    assert out['nets'][0]['orig'] == 'N1'
    assert {p['name']: p['net'] for p in out['pins']}['R1.1'] == 'GND'
    assert out['islands'][0]['net'] == 'GND' and out['vias'][0]['net'] == 'GND'
    assert r['nets'][0]['name'] == 'N1'                  # không sửa kết quả gốc


def test_labels_unknown_pin_ignored_and_duplicate_gets_suffix():
    r = _r([{'ref': 'R1', 'pins': ['R1.1', 'R1.2']}],
           [{'name': 'N1', 'pins': ['R1.1']}, {'name': 'N2', 'pins': ['R1.2']}])
    out = apply_net_labels(r, {'R9.9': 'X', 'R1.1': 'GND', 'R1.2': 'GND'})
    names = [n['name'] for n in out['nets']]
    assert names == ['GND', 'GND_2']
    assert any(c['code'] == 'duplabel' for c in check_nets(out))


def test_label_is_cleaned_and_empty_means_reset():
    r = _r([{'ref': 'R1', 'pins': ['R1.1', 'R1.2']}],
           [{'name': 'N1', 'pins': ['R1.1']}, {'name': 'N2', 'pins': ['R1.2']}])
    out = apply_net_labels(r, {'R1.1': '  +5V  ', 'R1.2': '  '})
    assert [n['name'] for n in out['nets']] == ['+5V', 'N2']


def test_label_cannot_steal_existing_auto_name():
    r = _r([{'ref': 'R1', 'pins': ['R1.1', 'R1.2']}],
           [{'name': 'N1', 'pins': ['R1.1']}, {'name': 'N2', 'pins': ['R1.2']}])
    out = apply_net_labels(r, {'R1.1': 'N2'})
    names = [n['name'] for n in out['nets']]
    assert len(set(names)) == 2 and 'N2' in names


def test_single_pin_nets_grouped_per_component():
    comps = [{'ref': 'J1', 'pins': ['J1.1', 'J1.2', 'J1.3', 'J1.4']}, {'ref': 'R1', 'pins': ['R1.1', 'R1.2']}]
    nets = [{'name': 'N1', 'pins': ['J1.1', 'R1.1']}, {'name': 'N2', 'pins': ['J1.2', 'R1.2']},
            {'name': 'N3', 'pins': ['J1.3']}, {'name': 'N4', 'pins': ['J1.4']}]
    single = [c for c in check_nets(_r(comps, nets)) if c['code'] == 'single']
    assert len(single) == 1 and single[0]['refs'] == ['J1'] and single[0]['pins'] == ['J1.3', 'J1.4']


def test_relabel_twice_starts_from_original_names():
    r = _r([{'ref': 'R1', 'pins': ['R1.1', 'R1.2']}],
           [{'name': 'N1', 'pins': ['R1.1']}, {'name': 'N2', 'pins': ['R1.2']}])
    a = apply_net_labels(r, {'R1.1': 'GND'})
    b = apply_net_labels(a, {'R1.1': 'VCC'})
    assert [n['name'] for n in b['nets']] == ['VCC', 'N2']
    assert {p['name']: p['net'] for p in b['pins']}['R1.1'] == 'VCC' and b['islands'][0]['net'] == 'VCC'
    c = apply_net_labels(b, {})
    assert [n['name'] for n in c['nets']] == ['N1', 'N2'] and c['vias'][0]['net'] == 'N1'


def test_bridge_suggestion_becomes_fixable_item_and_replaces_single():
    comps = [{'ref': 'R1', 'pins': ['R1.1', 'R1.2']}, {'ref': 'R2', 'pins': ['R2.1', 'R2.2']}, {'ref': 'R3', 'pins': ['R3.1', 'R3.2']}]
    nets = [{'name': 'N1', 'pins': ['R1.1']}, {'name': 'N2', 'pins': ['R2.1', 'R3.1']},
            {'name': 'N3', 'pins': ['R1.2', 'R2.2', 'R3.2']}]
    r = _r(comps, nets)
    r['bridges'] = [{'side': 'top', 'pin': 'R1.1', 'to_pin': 'R2.1', 'gap_mm': 0.4, 'r': 4, 'cover': 0.9,
                     'points': [[10, 10], [20, 10]]}]
    out = check_nets(r)
    br = [c for c in out if c['code'] == 'bridge']
    assert len(br) == 1 and br[0]['pins'] == ['R1.1', 'R2.1'] and 'N2' in br[0]['msg']
    assert br[0]['fix'] == {'side': 'top', 'mode': 'add', 'r': 4, 'points': [[10, 10], [20, 10]]}
    assert not [c for c in out if c['code'] == 'single']


def test_mutual_bridge_reported_once():
    comps = [{'ref': 'R1', 'pins': ['R1.1', 'R1.2']}, {'ref': 'R2', 'pins': ['R2.1', 'R2.2']}]
    nets = [{'name': 'N1', 'pins': ['R1.1']}, {'name': 'N2', 'pins': ['R2.1']}, {'name': 'N3', 'pins': ['R1.2', 'R2.2']}]
    r = _r(comps, nets)
    mk = lambda a, b: {'side': 'top', 'pin': a, 'to_pin': b, 'gap_mm': 0.3, 'r': 3, 'points': [[0, 0], [5, 0]]}
    r['bridges'] = [mk('R1.1', 'R2.1'), mk('R2.1', 'R1.1')]
    codes_ = [c['code'] for c in check_nets(r)]
    assert codes_.count('bridge') == 1 and 'single' not in codes_
