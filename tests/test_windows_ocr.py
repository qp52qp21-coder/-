"""Windows標準OCRの動作確認（Windowsでのみ実行）。"""
import sys

import pytest

from make_dummy import make_screen
from pii_masker.detect import Detector
from pii_masker.pipeline import detect_image, mask_detections

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows専用")


def _engine(lang):
    from pii_masker.ocr import WindowsOcr
    try:
        return WindowsOcr(lang=lang)
    except RuntimeError as e:
        pytest.skip(str(e))


def test_windows_ocr_binding_english():
    """OCR呼び出し部分（winrt）の動作確認。英語エンジンはどのWindowsにもある。"""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (900, 120), "white")
    ImageDraw.Draw(img).text((20, 30), "TEL 03-1234-5678  mail taro@example.jp",
                             font=ImageFont.truetype("arial.ttf", 32), fill="black")
    words = _engine("en-US").recognize(img)
    text = " ".join(w.text for w in words)
    assert "taro@example.jp" in text.replace(" ", "")
    kinds = {d.kind for d in Detector().detect(words)}
    assert {"電話番号", "メールアドレス"} <= kinds


def test_windows_ocr_japanese_screen():
    import numpy as np
    engine = _engine("ja")
    truth: dict = {}
    try:
        img = make_screen(boxes=truth)
    except RuntimeError as e:  # 日本語フォントなし
        pytest.skip(str(e))
    masked = np.asarray(mask_detections(img, detect_image(img, engine, Detector())))
    low = {}
    for k, b in truth.items():
        cov = float(np.mean(np.all(masked[b[1]:b[3], b[0]:b[2]] == 0, axis=2)))
        if cov < 0.95:
            low[k] = round(cov, 2)
    assert not low, f"塗り不足: {low}"
