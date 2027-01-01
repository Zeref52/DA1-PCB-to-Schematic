"""Kiểm thử API web: phân tích ảnh kèm tên net, đổi tên nhanh (/api/relabel), cảnh báo kiểm tra."""
import io
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tools'))
import make_photos
from src.web.app import app


@pytest.fixture(scope='module')
def analyzed(tmp_path_factory):
    d = tmp_path_factory.mktemp('ecc83')
    make_photos.main(ROOT / 'data/boards/ecc83/gerber', d)
    t = json.load(open(d / 'truth.json'))
    client = app.test_client()
    pin = 'U1.1'
    meta = {'corners': t['corners'], 'components': t['components'], 'board_mm': t['board_mm'],
            'net_labels': {pin: 'GND'}}
    data = {'meta': json.dumps(meta),
            'top': (io.BytesIO((d / 'top.jpg').read_bytes()), 'top.jpg'),
            'bottom': (io.BytesIO((d / 'bottom.jpg').read_bytes()), 'bottom.jpg')}
    res = client.post('/api/analyze-images', data=data, content_type='multipart/form-data')
    assert res.status_code == 200, res.data[:300]
    return client, res.get_json(), pin


def test_analyze_applies_labels_and_returns_checks(analyzed):
    _, r, pin = analyzed
    net = next(n for n in r['nets'] if pin in n['pins'])
    assert net['name'] == 'GND' and net['orig'].startswith('N')
    assert 'data-role="ground"' in r['schematic_wired_svg']
    assert '"GND"' in r['kicad_netlist'] or 'GND' in r['kicad_netlist']
    assert isinstance(r['checks'], list) and all({'level', 'code', 'msg'} <= set(c) for c in r['checks'])


def test_relabel_endpoint_renames_without_images(analyzed):
    client, r, pin = analyzed
    light = {k: r[k] for k in ('components', 'pins', 'islands', 'vias', 'nets')}
    res = client.post('/api/relabel', json={'result': light, 'net_labels': {pin: '+5V'}})
    assert res.status_code == 200
    j = res.get_json()
    assert next(n for n in j['nets'] if pin in n['pins'])['name'] == '+5V'
    assert 'data-role="power"' in j['schematic_wired_svg'] and 'data-role="ground"' not in j['schematic_wired_svg']
    assert next(p for p in j['pins'] if p['name'] == pin)['net'] == '+5V'
    res = client.post('/api/relabel', json={'result': light, 'net_labels': {}})
    assert next(n for n in res.get_json()['nets'] if pin in n['pins'])['name'].startswith('N')




def test_relabel_rejects_missing_result(analyzed):
    client = analyzed[0]
    assert client.post('/api/relabel', json={}).status_code == 400
    assert client.post('/api/relabel', data='x', content_type='text/plain').status_code == 400


def test_gerber_endpoint_returns_checks():
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for f in (ROOT / 'data/boards/sonde_xilinx/gerber').iterdir():
            z.write(f, f.name)
    buf.seek(0)
    res = app.test_client().post('/api/analyze', data={'file': (buf, 'sonde.zip')}, content_type='multipart/form-data')
    assert res.status_code == 200
    codes = {c['code'] for c in res.get_json()['checks']}
    assert 'single' in codes and 'short2' not in codes          # J1 có chân bỏ trống thật, không có chập
