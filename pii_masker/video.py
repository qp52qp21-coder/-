"""動画（基幹システム画面の録画）の処理。

考え方：
- 画面録画は大半のコマが静止しているので、一定間隔（step）ごとに前回OCRしたコマと比べ、
  変化があったとき（または max_interval 秒経過したとき）だけOCRする。
- コマ f には、直前と直後の判定点の枠の両方（和集合）を塗る。
- スクロール中など、直前・直後のどちらの判定点とも大きく違うコマは、画面全体をモザイクにする
  （塗り漏れを防ぐ安全側の処理）。
- 音声は出力しない（OpenCVは映像のみ書き出す）。
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import cv2
import numpy as np
from PIL import Image

from .detect import Box, Detection, Detector, merge_boxes
from .masking import apply_mask, mosaic_full
from .ocr import OcrEngine
from .pipeline import detect_image, write_log


@dataclass
class VideoOptions:
    step: int = 5                  # 何コマごとに変化を調べるか
    change_threshold: float = 1.5  # 変化ありとみなす平均輝度差（0〜255）
    unstable_threshold: float = 6.0  # 前後どちらとも違う＝動いているとみなす差
    max_interval_sec: float = 10.0   # 変化がなくても、この秒数ごとにOCRし直す
    style: str = "black"
    full_mosaic_when_moving: bool = True
    contact_sheet_max: int = 48


@dataclass
class _Sample:
    frame: int
    small: np.ndarray
    boxes: list[Box] = field(default_factory=list)
    ocr: bool = False


def _small_gray(frame_bgr: np.ndarray) -> np.ndarray:
    g = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (160, 90), interpolation=cv2.INTER_AREA).astype(np.int16)


def _diff(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.mean(np.abs(a - b)))


def _to_pil(frame_bgr: np.ndarray) -> Image.Image:
    return Image.fromarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))


def process_video(src: Path, out_path: Path, engine: OcrEngine | None, detector: Detector,
                  template: dict | None = None, opts: VideoOptions | None = None,
                  progress: Callable[[str, float], None] | None = None) -> dict:
    opts = opts or VideoOptions()
    progress = progress or (lambda msg, r: None)
    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        raise RuntimeError(f"動画を開けません: {src}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    max_interval = max(opts.step, int(opts.max_interval_sec * fps))

    # ---- 1回目：判定点ごとに検出
    samples: list[_Sample] = []
    all_dets: list[Detection] = []
    last_ocr: _Sample | None = None
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % opts.step == 0:
            small = _small_gray(frame)
            need = (last_ocr is None or _diff(small, last_ocr.small) > opts.change_threshold
                    or idx - last_ocr.frame >= max_interval)
            if need:
                dets = detect_image(_to_pil(frame), engine, detector, template)
                all_dets += dets
                s = _Sample(idx, small, merge_boxes([d.box for d in dets]), True)
                last_ocr = s
            else:
                s = _Sample(idx, small, last_ocr.boxes, False)
            samples.append(s)
            if total:
                progress(f"検出中 {idx}/{total} コマ", 0.7 * idx / total)
        idx += 1
    cap.release()
    n_frames = idx
    if n_frames == 0:
        raise RuntimeError("動画にコマがありません")

    # ---- 2回目：塗って書き出し
    cap = cv2.VideoCapture(str(src))
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(out_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (W, H))
    sample_frames = [s.frame for s in samples]
    sheet_frames: list[Image.Image] = []
    ocr_frames = {s.frame for s in samples if s.ocr}
    sheet_every = max(1, len(ocr_frames) // opts.contact_sheet_max + 1)
    moving = 0
    ocr_seen = 0
    f = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        i = bisect.bisect_right(sample_frames, f) - 1
        prev = samples[i]
        nxt = samples[i + 1] if i + 1 < len(samples) else prev
        boxes = merge_boxes(prev.boxes + nxt.boxes)
        pil = _to_pil(frame)
        if (opts.full_mosaic_when_moving and f != prev.frame
                and min(_diff(_small_gray(frame), prev.small),
                        _diff(_small_gray(frame), nxt.small)) > opts.unstable_threshold):
            masked = mosaic_full(pil)
            moving += 1
        else:
            masked = apply_mask(pil, boxes, opts.style)
        if f in ocr_frames:
            if ocr_seen % sheet_every == 0:
                sheet_frames.append(masked)
            ocr_seen += 1
        writer.write(cv2.cvtColor(np.asarray(masked), cv2.COLOR_RGB2BGR))
        if n_frames:
            progress(f"書き出し中 {f}/{n_frames} コマ", 0.7 + 0.3 * f / n_frames)
        f += 1
    cap.release()
    writer.release()

    sheet_path = out_path.with_name(out_path.stem + "_確認用.png")
    make_contact_sheet(sheet_frames, sheet_path)
    write_log(out_path.parent / "masking_log.csv", src, out_path, all_dets,
              engine.name if engine else "なし")
    progress("完了", 1.0)
    return {
        "frames": n_frames, "ocr_count": len(ocr_frames), "moving_frames": moving,
        "output": out_path, "contact_sheet": sheet_path,
    }


def make_contact_sheet(frames: list[Image.Image], path: Path, cols: int = 4,
                       thumb_w: int = 480) -> None:
    """人が目視確認するための一覧画像（OCRしたコマの処理後の状態）。"""
    if not frames:
        return
    w, h = frames[0].size
    th = int(h * thumb_w / w)
    rows = (len(frames) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * thumb_w, rows * th), (255, 255, 255))
    for k, fr in enumerate(frames):
        sheet.paste(fr.resize((thumb_w, th)), ((k % cols) * thumb_w, (k // cols) * th))
    sheet.save(path)
