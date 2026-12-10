"""静止画の処理（検出 → 塗り → 保存）と、ログ出力。"""
from __future__ import annotations

import csv
import datetime as dt
from collections import Counter
from pathlib import Path

from PIL import Image

from .detect import Detection, Detector, merge_boxes
from .masking import apply_mask
from .ocr import OcrEngine
from .templates import template_detections

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}


def detect_image(image: Image.Image, engine: OcrEngine | None, detector: Detector,
                 template: dict | None = None) -> list[Detection]:
    dets: list[Detection] = []
    if template:
        dets += template_detections(template, image.size)
    if engine is not None:
        dets += detector.detect(engine.recognize(image))
    return dets


def mask_detections(image: Image.Image, dets: list[Detection], style: str = "black") -> Image.Image:
    return apply_mask(image, merge_boxes([d.box for d in dets]), style)


def summarize(dets: list[Detection]) -> str:
    c = Counter(d.kind for d in dets)
    return "、".join(f"{k}:{v}" for k, v in c.most_common()) or "検出なし"


def write_log(log_path: Path, src: Path, out: Path, dets: list[Detection], engine: str) -> None:
    """処理ログ（CSV）。個人情報の文字列は書かない（種類と座標のみ）。"""
    new = not log_path.exists()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["日時", "元ファイル", "出力ファイル", "OCR", "種類", "出所", "x0", "y0", "x1", "y1"])
        now = dt.datetime.now().isoformat(timespec="seconds")
        if not dets:
            w.writerow([now, src.name, out.name, engine, "検出なし", "", "", "", "", ""])
        for d in dets:
            w.writerow([now, src.name, out.name, engine, d.kind, d.source, *d.box])


def output_path(src: Path, out_dir: Path | None = None, suffix: str = "_masked") -> Path:
    out_dir = out_dir or src.parent / "masked"
    ext = ".png" if src.suffix.lower() in IMAGE_EXTS else src.suffix
    return out_dir / f"{src.stem}{suffix}{ext}"


def process_image_file(src: Path, engine: OcrEngine | None, detector: Detector,
                       template: dict | None = None, out_dir: Path | None = None,
                       style: str = "black") -> tuple[Path, list[Detection]]:
    image = Image.open(src)
    image.load()
    dets = detect_image(image, engine, detector, template)
    out = output_path(src, out_dir)
    out.parent.mkdir(parents=True, exist_ok=True)
    # PNGで保存し直すので、元画像のEXIF等のメタデータは残らない
    mask_detections(image, dets, style).save(out, format="PNG")
    write_log(out.parent / "masking_log.csv", src, out, dets, engine.name if engine else "なし")
    return out, dets
