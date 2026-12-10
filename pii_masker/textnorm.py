"""OCR結果の文字列を照合用に正規化する（元の文字位置との対応表つき）。"""
from __future__ import annotations

import re
import unicodedata

_DASH_BETWEEN_DIGITS = re.compile(r"(?<=\d)[ー‐−–—―~〜](?=\d)")


def normalize_with_map(text: str) -> tuple[str, list[int]]:
    """NFKC正規化した文字列と、各文字が元の何文字目に由来するかの対応表を返す。

    全角数字・全角英字は半角に、数字に挟まれた長音記号などは '-' にそろえる。
    """
    out: list[str] = []
    idx: list[int] = []
    for i, ch in enumerate(text):
        for c in unicodedata.normalize("NFKC", ch):
            out.append(c)
            idx.append(i)
    return fix_dashes("".join(out)), idx


def fix_dashes(text: str) -> str:
    """数字に挟まれた長音記号・ダッシュ類を '-' にする（1文字→1文字なので位置は変わらない）。"""
    return _DASH_BETWEEN_DIGITS.sub("-", text)
