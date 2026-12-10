"""コマンドライン：
    python -m pii_masker gui
    python -m pii_masker image  入力.png [--template 名前] [--out フォルダ]
    python -m pii_masker folder 入力フォルダ  （中の画像をまとめて処理）
    python -m pii_masker video  入力.mp4
"""
from __future__ import annotations

import argparse
from pathlib import Path

from .detect import Detector, load_rules
from .ocr import create_engine
from .pipeline import IMAGE_EXTS, output_path, process_image_file, summarize
from .templates import load_template


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--ocr", default="auto", choices=["auto", "windows", "tesseract"])
    p.add_argument("--no-ocr", action="store_true", help="OCRを使わずテンプレートだけで塗る")
    p.add_argument("--template", help="templates フォルダ内のテンプレート名")
    p.add_argument("--rules", help="検出ルールJSON（省略時は標準ルール）")
    p.add_argument("--out", help="出力フォルダ（省略時は入力と同じ場所の masked フォルダ）")
    p.add_argument("--style", default="black", choices=["black", "mosaic"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pii_masker", description="個人情報マスキングツール")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("gui", help="確認画面つきで起動")
    for name in ("image", "folder", "video"):
        p = sub.add_parser(name)
        p.add_argument("path")
        _common(p)
    a = ap.parse_args(argv)

    if a.cmd == "gui":
        from .gui import run
        run()
        return 0

    engine = None if a.no_ocr else create_engine(a.ocr)
    detector = Detector(load_rules(a.rules))
    template = load_template(a.template) if a.template else None
    out_dir = Path(a.out) if a.out else None
    src = Path(a.path)
    print(f"OCR: {engine.name if engine else 'なし'}")

    if a.cmd == "video":
        from .video import VideoOptions, process_video
        out = output_path(src, out_dir).with_suffix(".mp4")
        res = process_video(src, out, engine, detector, template, VideoOptions(style=a.style),
                            progress=lambda m, r: print(f"\r{m} ({r:.0%})", end="", flush=True))
        print(f"\n出力: {res['output']}\n確認用一覧: {res['contact_sheet']}")
        print(f"コマ数 {res['frames']} / OCR {res['ocr_count']} 回 / 全面モザイク {res['moving_frames']} コマ")
        print("※ 確認用一覧と動画を必ず目視で確認してから利用してください。")
        return 0

    files = [src] if a.cmd == "image" else sorted(
        p for p in src.iterdir() if p.suffix.lower() in IMAGE_EXTS)
    for f in files:
        out, dets = process_image_file(f, engine, detector, template, out_dir, a.style)
        print(f"{f.name} -> {out.name}  [{summarize(dets)}]")
    print("※ 自動検出には漏れがあり得ます。出力画像を必ず目視で確認してください。")
    return 0
