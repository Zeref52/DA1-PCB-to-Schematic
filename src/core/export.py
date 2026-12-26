"""Xuất netlist sang định dạng KiCad (.net, S-expression, phiên bản "E" của KiCad 6 trở lên).

Mở trong KiCad: PCB Editor → File → Import → Netlist, hoặc dùng làm đối chiếu khi vẽ lại schematic.
Cấu trúc:
  (export (version "E")
    (design (source "...") (date "...") (tool "DA1-PCB-to-Schematic"))
    (components (comp (ref "R1") (value "10k") (footprint "...")) ...)
    (nets (net (code "1") (name "N1") (node (ref "R1") (pin "1")) ...) ...))
"""
from datetime import datetime


def _q(s):
    """Chuỗi trong dấu nháy kép, thoát ký tự \\ và \"."""
    return '"' + str(s).replace('\\', '\\\\').replace('"', '\\"') + '"'


def _split_pin(name):
    """'R1.2' -> ('R1', '2'). Tên không có dấu chấm thì không phải chân của linh kiện."""
    if '.' not in name:
        return None
    ref, pin = name.rsplit('.', 1)
    return ref, pin


def kicad_netlist(components, nets, source='', date=None):
    """components: [{'ref', 'value', 'footprint'?}]; nets: [{'name', 'pins': ['R1.2', ...]}].
    Chỉ ghi các chân thuộc linh kiện có trong danh sách (bỏ điểm đo TP…, pad lẻ ?…)."""
    refs = {c['ref'] for c in components}
    date = date or datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    out = ['(export (version "E")',
           f'  (design (source {_q(source)}) (date {_q(date)}) (tool "DA1-PCB-to-Schematic"))',
           '  (components']
    for c in sorted(components, key=lambda c: c['ref']):
        fp = f' (footprint {_q(c["footprint"])})' if c.get('footprint') else ''
        out.append(f'    (comp (ref {_q(c["ref"])}) (value {_q(c.get("value") or "~")}){fp})')
    out.append('  )')
    out.append('  (nets')
    code = 0
    for n in nets:
        nodes = [_split_pin(p) for p in n['pins']]
        nodes = [x for x in nodes if x and x[0] in refs]
        if not nodes:
            continue
        code += 1
        out.append(f'    (net (code {_q(code)}) (name {_q(n["name"])})')
        for ref, pin in nodes:
            out.append(f'      (node (ref {_q(ref)}) (pin {_q(pin)}))')
        out.append('    )')
    out.append('  )')
    out.append(')')
    return '\n'.join(out) + '\n'


def from_gerber_result(r, source=''):
    comps = [{'ref': c['ref'], 'value': c.get('value', ''), 'footprint': c.get('footprint', '')} for c in r['components']]
    return kicad_netlist(comps, [{'name': n['name'], 'pins': n['pads']} for n in r['nets']], source)


def from_image_result(r, source=''):
    comps = [{'ref': c['ref'], 'value': c.get('value', '')} for c in r['components']]
    return kicad_netlist(comps, [{'name': n['name'], 'pins': n['pins']} for n in r['nets']], source)


def parse_sexpr(text):
    """Bộ đọc S-expression tối giản (dùng để kiểm thử): trả về cây list lồng nhau."""
    tokens, i, n = [], 0, len(text)
    while i < n:
        ch = text[i]
        if ch in '()':
            tokens.append(ch); i += 1
        elif ch.isspace():
            i += 1
        elif ch == '"':
            j, buf = i + 1, []
            while text[j] != '"':
                if text[j] == '\\':
                    j += 1
                buf.append(text[j]); j += 1
            tokens.append(('str', ''.join(buf))); i = j + 1
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in '()':
                j += 1
            tokens.append(('sym', text[i:j])); i = j
    stack = [[]]
    for t in tokens:
        if t == '(':
            stack.append([])
        elif t == ')':
            if len(stack) < 2:
                raise ValueError('Thừa dấu ")"')
            x = stack.pop(); stack[-1].append(x)
        else:
            stack[-1].append(t[1])
    if len(stack) != 1:
        raise ValueError('Thiếu dấu ")"')
    return stack[0]
