"""Kiểm thử tự tìm góc bo trên ảnh thử 3 kiểu bo: sai số mỗi góc < 2% cạnh dài của ảnh."""
import json, sys
from pathlib import Path
import cv2
import numpy as np
import pytest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tools'))
import make_photos
from src.image.corners import find_corners, order_corners


def test_order_corners():
    pts = order_corners([[10, 90], [90, 10], [10, 10], [90, 90]])
    assert pts.tolist() == [[10, 10], [90, 10], [90, 90], [10, 90]]


@pytest.mark.parametrize('style', ['green', 'bare', 'populated'])
def test_find_corners(tmp_path, style):
    make_photos.main(ROOT / 'data/boards/ecc83/gerber', tmp_path, style=style)
    t = json.load(open(tmp_path / 'truth.json'))
    for side in ('top', 'bottom'):
        img = cv2.imread(str(tmp_path / f'{side}.jpg'))
        c, score = find_corners(img)
        err = np.max(np.linalg.norm(np.array(c) - np.array(t['corners'][side]), axis=1)) / max(img.shape[:2])
        assert err < 0.02 and score > 0.9
