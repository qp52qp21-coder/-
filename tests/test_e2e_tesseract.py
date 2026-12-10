"""実OCR（Tesseract）での結合テスト：ダミー画面の個人情報の位置（正解）が黒く塗られているか。"""
import shutil

import numpy as np
import pytest

from make_dummy import make_screen
from pii_masker.detect import Detector
from pii_masker.pipeline import detect_image, mask_detections

pytestmark = pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract未インストール")


@pytest.fixture(scope="module")
def engine():
    from pii_masker.ocr import TesseractOcr
    return TesseractOcr()


def coverage(img, box):
    a = np.asarray(img.convert("RGB"))[box[1]:box[3], box[0]:box[2]]
    return float(np.mean(np.all(a == 0, axis=2)))


@pytest.mark.parametrize("offset", [0, 37])
def test_all_pii_regions_blacked_out(engine, offset):
    truth: dict = {}
    img = make_screen(offset, boxes=truth)
    masked = mask_detections(img, detect_image(img, engine, Detector()))
    low = {k: round(coverage(masked, b), 2) for k, b in truth.items() if coverage(masked, b) < 0.95}
    assert len(truth) >= 10
    assert not low, f"塗り不足（被覆率）: {low}"
    # 個人情報でない画面タイトルは残る（塗りすぎていない）
    assert coverage(masked, (20, 10, 260, 40)) < 0.05
