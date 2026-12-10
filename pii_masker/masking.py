"""矩形の塗りつぶし処理。"""
from __future__ import annotations

from PIL import Image, ImageDraw

from .detect import Box


def apply_mask(image: Image.Image, boxes: list[Box], style: str = "black",
               block: int = 12) -> Image.Image:
    """boxes を塗った新しい画像を返す（メタデータは引き継がない）。

    style:
      black  … 黒塗り（推奨。復元できない）
      mosaic … モザイク（見た目は柔らかいが、文字の場合は黒塗りを推奨）
    """
    img = image.convert("RGB").copy()
    W, H = img.size
    draw = ImageDraw.Draw(img)
    for x0, y0, x1, y1 in boxes:
        x0, y0 = max(0, int(x0)), max(0, int(y0))
        x1, y1 = min(W, int(x1)), min(H, int(y1))
        if x1 <= x0 or y1 <= y0:
            continue
        if style == "mosaic":
            region = img.crop((x0, y0, x1, y1))
            small = region.resize((max(1, (x1 - x0) // block), max(1, (y1 - y0) // block)),
                                  Image.BILINEAR)
            img.paste(small.resize(region.size, Image.NEAREST), (x0, y0))
        else:
            draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=(0, 0, 0))
    return img


def mosaic_full(image: Image.Image, block: int = 24) -> Image.Image:
    w, h = image.size
    small = image.convert("RGB").resize((max(1, w // block), max(1, h // block)), Image.BILINEAR)
    return small.resize((w, h), Image.NEAREST)
