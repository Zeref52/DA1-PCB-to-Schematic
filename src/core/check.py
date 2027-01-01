"""Kiểm tra netlist trước khi xuất (tương tự ERC/DRC của KiCad, Altium) và đặt tên net theo chân.

check_nets(result)  -> danh sách cảnh báo, lỗi nặng trước:
    {'level': 'error'|'warn'|'info', 'code': ..., 'msg': ..., 'net': tên net hoặc None,
     'pins': [tên chân], 'refs': [tên linh kiện]}
apply_net_labels(result, labels) -> bản sao kết quả với net được đặt tên theo chân, ví dụ {'U1.7': 'GND'}.
    Gắn tên vào chân (không gắn vào số N1, N2…) nên phân tích lại vẫn giữ đúng tên dù thứ tự net thay đổi.

Dùng chung cho nhánh ảnh (result['pins'] có 'ref', 'net') và nhánh Gerber (xem from_gerber()).
"""
import re
from collections import defaultdict

from src.schematic.wired import net_role

LEVEL = {'error': 0, 'warn': 1, 'info': 2}


def natural(name):
    """Khoá sắp xếp tự nhiên: J1.2 < J1.10, TP2 < TP10."""
    return [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', str(name))]


def _short(lst, k=10):
    return ', '.join(lst[:k]) + (' …' if len(lst) > k else '')


def _is_supply(name):
    return net_role(name, 0) in ('ground', 'power')


def _item(level, code, msg, net=None, pins=(), refs=()):
    return {'level': level, 'code': code, 'msg': msg, 'net': net, 'pins': list(pins), 'refs': list(refs)}


def check_nets(result, big_min=12, big_frac=0.3):
    comps = result.get('components', [])
    nets = [n for n in result.get('nets', []) if n['name'] != 'NC']
    pin_net = {p: n['name'] for n in nets for p in n['pins']}
    comp_pins = {p for c in comps for p in c.get('pins', [])}
    out = []

    for c in comps:
        ps = c.get('pins', [])
        if not ps:
            out.append(_item('error', 'nopins', f"{c['ref']}: không tìm thấy chân nào trong hộp – hộp khoanh lệch "
                             'hoặc pad bị che; kiểm tra lại hộp.', refs=[c['ref']]))
            continue
        on = {pin_net.get(p) for p in ps}
        if len(on) == 1 and None not in on:
            n = on.pop()
            if len(ps) == 2:
                out.append(_item('error', 'short2', f"{c['ref']}: hai chân cùng net {n} – linh kiện bị chập; thường do "
                                 'đường đồng dính nhau (vệt in lụa, vệt chói). Dùng cọ Xoá đồng để tách.', n, ps, [c['ref']]))
            elif not _is_supply(n):
                out.append(_item('error', 'allsame', f"{c['ref']}: cả {len(ps)} chân cùng net {n} – gần như chắc chắn "
                                 'đồng bị dính; kiểm tra mặt nạ đồng quanh linh kiện.', n, ps, [c['ref']]))

    n_comp_pins = max(1, len(comp_pins))
    bridged, pairs = set(), set()
    for b in result.get('bridges') or []:           # gợi ý nối chỗ vệt in lụa cắt đường đồng (nhánh ảnh)
        if b['pin'] not in pin_net or b['to_pin'] not in pin_net or pin_net[b['pin']] == pin_net[b['to_pin']] \
                or (b['to_pin'], b['pin']) in pairs:       # cặp hai chiều A→B, B→A chỉ báo một lần
            continue
        pairs.add((b['pin'], b['to_pin']))
        bridged.update((b['pin'], b['to_pin']))
        side = 'trên' if b['side'] == 'top' else 'dưới'
        out.append(dict(_item('warn', 'bridge', f"{b['pin']} đang nằm một mình, có thể bị vệt in lụa cắt khỏi net "
                              f"{pin_net[b['to_pin']]} (có {b['to_pin']}) – khe {b['gap_mm']} mm ở mặt {side}. Xem đường nét đứt "
                              'trên ảnh; nếu đúng, bấm Nối thử để tô đồng và phân tích lại.',
                              pin_net[b['pin']], [b['pin'], b['to_pin']], [b['pin'].split('.')[0]]),
                        fix={'side': b['side'], 'mode': 'add', 'r': b['r'], 'points': b['points']}))
    lone = defaultdict(list)                       # net 1 chân, gom theo linh kiện cho đỡ rối
    for n in nets:
        real = [p for p in n['pins'] if p in comp_pins]
        if len(real) == 1 and len(n['pins']) == 1 and real[0] not in bridged:
            lone[real[0].split('.')[0]].append((real[0], n['name']))
        if len(n['pins']) > max(big_min, big_frac * n_comp_pins) and not _is_supply(n['name']):
            out.append(_item('warn', 'big', f"Net {n['name']} nối {len(n['pins'])} chân – nếu không phải GND/nguồn thì có thể "
                             'nhiều net bị chập làm một. Nếu đúng là mass/nguồn, đặt tên GND/VCC cho net này.',
                             n['name'], n['pins'], sorted({p.split('.')[0] for p in real})))
        if n.get('dup_of'):
            out.append(_item('warn', 'duplabel', f"Tên {n['dup_of']} được đặt cho nhiều net khác nhau (net này đổi thành "
                             f"{n['name']}) – có thể đường đồng giữa chúng bị đứt; dùng cọ Tô đồng để nối rồi phân tích lại.",
                             n['name'], n['pins']))

    for ref, lst in lone.items():
        lst.sort(key=lambda t: natural(t[0]))
        ps = [p for p, _ in lst]
        if len(lst) == 1:
            msg = f"Net {lst[0][1]} chỉ nối 1 chân ({ps[0]}) – đường đồng có thể bị đứt, hoặc chân để trống thật."
        else:
            msg = (f"{ref}: {len(ps)} chân không nối tới chân nào khác ({_short(ps)}) – chân để trống thật "
                   '(thường gặp ở connector, IC thừa cổng) hoặc đường đồng bị đứt.')
        out.append(_item('warn', 'single', msg, lst[0][1] if len(lst) == 1 else None, ps, [ref]))

    pins = result.get('pins')
    if pins is not None:
        opn = sorted((p['name'] for p in pins if p.get('ref') and p.get('net') == 'NC'), key=natural)
        tps = sorted((p['name'] for p in pins if not p.get('ref')), key=natural)
    else:
        nc = next((n for n in result.get('nets', []) if n['name'] == 'NC'), None)
        opn = sorted((p for p in (nc['pins'] if nc else []) if p in comp_pins), key=natural)
        tps = sorted({p for n in nets for p in n['pins'] if p not in comp_pins}, key=natural)
    for p in opn:
        out.append(_item('warn', 'open', f'Chân {p} không chạm đường đồng nào – pad bị mất trên mặt nạ hoặc chân để trống.',
                         None, [p], [p.split('.')[0]]))
    if tps:
        out.append(_item('info', 'tp', f'{len(tps)} chân/pad không thuộc linh kiện nào (điểm đo, lỗ bắt vít…): '
                         f"{_short(tps, 12)}. Nếu là chân linh kiện thì khoanh thêm hộp.", None, tps))
    return sorted(out, key=lambda c: LEVEL[c['level']])


def apply_net_labels(result, labels):
    """Trả bản sao (nông) của result, đổi tên net theo nhãn gắn trên chân. Nhãn rỗng/chân không có thì bỏ qua;
    hai nhãn trên cùng một net thì nhãn đầu thắng; tên trùng net khác thì thêm hậu tố _2, _3… và đánh dấu dup_of."""
    back = {n['name']: n['orig'] for n in result.get('nets', []) if 'orig' in n}   # tên đang dùng -> tên gốc N#
    nets = [dict(n, orig=n.get('orig', n['name'])) for n in result.get('nets', [])]
    pin_net = {p: n['orig'] for n in nets for p in n['pins']}
    want = {}
    for pin, lab in (labels or {}).items():
        lab = str(lab or '').strip()
        net = pin_net.get(pin)
        if lab and net and net not in want:
            want[net] = lab
    taken = {n['orig'] for n in nets if n['orig'] not in want}
    rename, dup = {}, {}
    for n in nets:
        if n['orig'] not in want:
            continue
        base = name = want[n['orig']]
        k = 1
        while name in taken:
            k += 1
            name = f'{base}_{k}'
        if name != base:
            dup[n['orig']] = base
        taken.add(name)
        rename[n['orig']] = name
    for n in nets:
        n['name'] = rename.get(n['orig'], n['orig'])
        if n['orig'] in dup:
            n['dup_of'] = dup[n['orig']]
        else:
            n.pop('dup_of', None)
    out = dict(result, nets=nets)
    for key in ('pins', 'islands', 'vias'):
        if key in result:
            out[key] = []
            for x in result[key]:
                o = back.get(x.get('net'), x.get('net'))
                out[key].append(dict(x, net=rename.get(o, o)))
    return out


def from_gerber(result):
    """Kết quả nhánh Gerber -> dạng chung cho check_nets (linh kiện kèm chân, net kèm chân)."""
    by = defaultdict(list)
    for p in result.get('pads', []):
        if p.get('ref'):
            by[p['ref']].append(p['name'])
    comps = [{'ref': c['ref'], 'pins': sorted(by.get(c['ref'], []))} for c in result.get('components', [])]
    return {'components': comps, 'nets': [{'name': n['name'], 'pins': n['pads']} for n in result.get('nets', [])]}
