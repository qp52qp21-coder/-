"""OCRエンジン（すべてローカル実行）。

- WindowsOcr  : Windows 10/11 標準のOCR（追加の費用・インストール不要。日本語の言語パックが必要）
- TesseractOcr: 無償のOCRソフト Tesseract（Windows版は UB Mannheim 配布のインストーラ）

どちらも単語（または文字）単位の文字列と位置を返す。
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass

import numpy as np
from PIL import Image


@dataclass
class Word:
    text: str
    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def h(self) -> int:
        return max(1, self.y1 - self.y0)

    @property
    def w(self) -> int:
        return max(1, self.x1 - self.x0)

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


class OcrEngine:
    name = "base"

    def recognize(self, image: Image.Image) -> list[Word]:  # pragma: no cover
        raise NotImplementedError


def _upscale(image: Image.Image, scale: float) -> Image.Image:
    if scale == 1:
        return image
    w, h = image.size
    return image.resize((int(w * scale), int(h * scale)), Image.LANCZOS)


def _rescale_words(words: list[Word], scale: float) -> list[Word]:
    if scale == 1:
        return words
    return [
        Word(w.text, int(w.x0 / scale), int(w.y0 / scale),
             int(round(w.x1 / scale)), int(round(w.y1 / scale)))
        for w in words
    ]


class TesseractOcr(OcrEngine):
    name = "tesseract"

    _WIN_DEFAULTS = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
    ]

    def __init__(self, lang: str = "jpn+eng", scale: float = 3.0, psm: int = 6):
        import pytesseract

        self._pt = pytesseract
        if not shutil.which("tesseract"):
            for p in self._WIN_DEFAULTS:
                if os.path.exists(p):
                    pytesseract.pytesseract.tesseract_cmd = p
                    break
        self.lang = lang
        self.scale = scale
        self.psm = psm
        # 起動確認（未インストールならここで例外）
        self._pt.get_tesseract_version()

    def recognize(self, image: Image.Image) -> list[Word]:
        img = _upscale(image.convert("RGB"), self.scale)
        data = self._pt.image_to_data(
            img, lang=self.lang, config=f"--psm {self.psm}",
            output_type=self._pt.Output.DICT,
        )
        words: list[Word] = []
        for i, text in enumerate(data["text"]):
            text = (text or "").strip()
            if not text:
                continue
            x, y, w, h = (data[k][i] for k in ("left", "top", "width", "height"))
            words.append(Word(text, x, y, x + w, y + h))
        return _rescale_words(words, self.scale)


class WindowsOcr(OcrEngine):
    """Windows.Media.Ocr を使う（pip の winrt-* パッケージ経由）。"""

    name = "windows"

    def __init__(self, lang: str = "ja", scale: float = 1.5):
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine as _Engine

        self._engine = _Engine.try_create_from_language(Language(lang))
        if self._engine is None:
            raise RuntimeError(
                "Windows OCR の日本語エンジンを作成できません。"
                "設定 > 時刻と言語 > 言語 で日本語の言語パックを確認してください。"
            )
        self.scale = scale
        self._max_dim = int(_Engine.max_image_dimension)

    def recognize(self, image: Image.Image) -> list[Word]:
        import asyncio

        scale = self.scale
        w, h = image.size
        if max(w, h) * scale > self._max_dim:
            scale = self._max_dim / max(w, h)
        img = _upscale(image.convert("RGBA"), scale)
        words = asyncio.run(self._recognize_async(img))
        return _rescale_words(words, scale)

    async def _recognize_async(self, img: Image.Image) -> list[Word]:
        from winrt.windows.graphics.imaging import (
            BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap)
        from winrt.windows.storage.streams import DataWriter

        arr = np.asarray(img)[:, :, [2, 1, 0, 3]]  # RGBA -> BGRA
        writer = DataWriter()
        writer.write_bytes(arr.tobytes())
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            writer.detach_buffer(), BitmapPixelFormat.BGRA8,
            img.width, img.height, BitmapAlphaMode.PREMULTIPLIED,
        )
        result = await self._engine.recognize_async(bitmap)
        words: list[Word] = []
        for line in result.lines:
            for wd in line.words:
                r = wd.bounding_rect
                words.append(Word(wd.text, int(r.x), int(r.y),
                                  int(round(r.x + r.width)), int(round(r.y + r.height))))
        return words


def create_engine(preferred: str = "auto") -> OcrEngine:
    """利用可能なOCRエンジンを返す。auto は Windows OCR → Tesseract の順に試す。"""
    errors: list[str] = []
    order = {"auto": ["windows", "tesseract"], "windows": ["windows"],
             "tesseract": ["tesseract"]}[preferred]
    for name in order:
        try:
            return WindowsOcr() if name == "windows" else TesseractOcr()
        except Exception as e:  # noqa: BLE001 - 次の候補を試す
            errors.append(f"{name}: {e}")
    raise RuntimeError("使用できるOCRエンジンがありません。\n" + "\n".join(errors))
