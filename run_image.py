"""Chạy phần xử lý ảnh bằng dòng lệnh.

    python run_image.py <thư mục chứa top.jpg, bottom.jpg, meta.json> [thư mục kết quả]

meta.json: {"corners": {"top": [[x,y]x4], "bottom": [[x,y]x4]},   # góc bo TL, TR, BR, BL trên ảnh
            "board_mm": [rộng, cao],                                 # không bắt buộc
            "components": [{"ref": "R1", "value": "10k", "box": [x0,y0,x1,y1]}]}  # 0..1, nhìn từ mặt top
(truth.json do tools/make_photos.py tạo cũng dùng được làm meta.json.)
Kết quả: overlay_top.png, overlay_bottom.png, schematic.svg, result.json, và in danh sách net + đường đi.
"""
import json, sys
from pathlib import Path
import cv2
from src.image.analyze import analyze, route_text
from src.image.render import overlay
from src.schematic.wired import render_wired_svg, from_image_result

src = Path(sys.argv[1])
out = Path(sys.argv[2]) if len(sys.argv) > 2 else src / 'out'
out.mkdir(parents=True, exist_ok=True)
meta_file = src / 'meta.json' if (src / 'meta.json').exists() else src / 'truth.json'
meta = json.load(open(meta_file, encoding='utf-8'))
read = lambda n: cv2.imread(str(src / n)) if (src / n).exists() else None
r = analyze(read('top.jpg'), read('bottom.jpg'), meta['corners'], meta['components'], meta.get('board_mm'), meta.get('params'))
for side in r['_sides']:
    cv2.imwrite(str(out / f'overlay_{side}.png'), overlay(r, side))
(out / 'schematic.svg').write_text(render_wired_svg(*from_image_result(r)), encoding='utf-8')
json.dump({k: v for k, v in r.items() if not k.startswith('_')}, open(out / 'result.json', 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1, default=float)
print(f"{len(r['components'])} linh kiện, {len(r['pins'])} chân, {len(r['islands'])} đảo đồng, "
      f"{len(r['vias'])} via, {len(r['nets'])} net")
for n in r['nets']:
    print(f"{n['name']:>4}: {', '.join(n['pins'])}\n      đường đi: {route_text(n)}")
print('Đã lưu kết quả vào', out)
