import shutil

import cv2
import numpy as np
import pytest

from make_dummy import make_screen
from pii_masker.detect import Detector
from pii_masker.pipeline import detect_image, mask_detections
from pii_masker.templates import load_template, save_template, template_detections
from pii_masker.video import VideoOptions, process_video


def test_template_roundtrip_scales_with_resolution(tmp_path):
    save_template("照会画面", [(100, 50, 300, 80)], (1000, 500), folder=tmp_path)
    tpl = load_template("照会画面", folder=tmp_path)
    (d,) = template_detections(tpl, (2000, 1000))
    assert d.box == (200, 100, 600, 160)


def test_template_only_without_ocr():
    truth: dict = {}
    img = make_screen(boxes=truth)
    b = truth["架空 花子"]
    tpl = {"regions": [{"x": b[0] / 1280, "y": b[1] / 720,
                        "w": (b[2] - b[0]) / 1280, "h": (b[3] - b[1]) / 720}]}
    masked = mask_detections(img, detect_image(img, None, Detector(), tpl))
    a = np.asarray(masked)[b[1]:b[3], b[0]:b[2]]
    assert np.all(a == 0)


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract未インストール")
def test_video_static_then_scroll(tmp_path):
    from pii_masker.ocr import TesseractOcr

    # 実際の画面録画（H.264など）に近い画質にするため、高画質MJPEGで作る
    src = tmp_path / "rec.avi"
    w = cv2.VideoWriter(str(src), cv2.VideoWriter_fourcc(*"MJPG"), 10, (1280, 720))
    w.set(cv2.VIDEOWRITER_PROP_QUALITY, 100)
    frames = [0] * 20 + list(range(0, 120, 6)) + [120] * 20  # 静止→スクロール→静止
    for off in frames:
        w.write(cv2.cvtColor(np.asarray(make_screen(off)), cv2.COLOR_RGB2BGR))
    w.release()

    out = tmp_path / "out.mp4"
    res = process_video(src, out, TesseractOcr(), Detector(), opts=VideoOptions(step=5))
    assert res["frames"] == len(frames)
    assert res["ocr_count"] < len(frames) / 2  # 静止区間はOCRを省略できている
    assert res["contact_sheet"].exists()

    # 静止区間の最初と最後のコマで、正解位置が塗られている（動画圧縮のため黒≒暗いで判定）
    cap = cv2.VideoCapture(str(out))
    got = []
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        got.append(fr)
    for k in (0, len(frames) - 1):
        truth: dict = {}
        make_screen(frames[k], boxes=truth)
        gray = cv2.cvtColor(got[k], cv2.COLOR_BGR2GRAY)
        for name, b in truth.items():
            region = gray[b[1]:b[3], b[0]:b[2]]
            assert np.mean(region < 40) > 0.9, f"コマ{k} {name} が塗られていない"
