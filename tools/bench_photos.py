"""So sánh độ chính xác trên mọi bộ ảnh thử: góc đúng / góc tự tìm, có / không căn hai mặt theo lỗ khoan.
Chạy: python tools/bench_photos.py /tmp/img"""
import sys
from pathlib import Path
from multiprocessing import Pool
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.path.insert(0, str(Path(__file__).parent))
import eval_photos, eval_suggest


def run(job):
    folder, corners, align = job
    _, res, _, _ = eval_photos.evaluate(folder, {'align': align}, verbose=False, corners=corners)
    sug, _, _ = eval_suggest.evaluate(folder, verbose=False, corners=corners, params={'align': align})
    a = res['align']
    return (Path(folder).name, corners, align, res['f1'], res['pins_found'], res['pins_truth'],
            sug['found'], sug['truth'], sug['extra'], a.get('shift_mm', '-') if a.get('applied') else a.get('reason', '-'))


if __name__ == '__main__':
    root = Path(sys.argv[1])
    folders = sorted(p for p in root.iterdir() if (p / 'truth.json').exists())
    jobs = [(str(f), c, al) for f in folders for c in ('truth', 'auto') for al in (False, True)]
    with Pool(2) as pool:
        rows = pool.map(run, jobs)
    print(f"{'bộ ảnh':28s} {'góc':5s} {'căn':4s} {'F1':>6s} {'chân':>8s} {'gợi ý':>7s} {'thừa':>4s}  căn(mm)")
    for n, c, al, f1, pf, pt, sf, st, se, a in rows:
        print(f"{n:28s} {c:5s} {'có' if al else '-':4s} {f1:6.3f} {pf:3d}/{pt:<4d} {sf:3d}/{st:<3d} {se:4d}  {a}")
