"""OCR結果から個人情報の位置（矩形）を検出する。

検出結果には「種類」と「位置」だけを持たせ、読み取った文字列そのものは保持・出力しない。
"""
from __future__ import annotations

import json
import re
import statistics
from dataclasses import dataclass
from pathlib import Path

from .ocr import Word
from .textnorm import fix_dashes, normalize_with_map

DEFAULT_RULES_PATH = Path(__file__).with_name("default_rules.json")

Box = tuple[int, int, int, int]  # x0, y0, x1, y1


@dataclass
class Detection:
    box: Box
    kind: str      # 例: "電話番号", "項目:氏名", "テンプレート", "手動"
    source: str    # "auto" / "template" / "manual"


def load_rules(path: str | Path | None = None) -> dict:
    """path 省略時は、アプリのフォルダの rules.json（あれば）→ 標準ルール の順で読む。"""
    from .paths import rules_path

    with open(path or rules_path(), encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- 行・区切りの構築

@dataclass
class Segment:
    """同じ高さに並び、間隔が詰まっている単語のまとまり（≒画面上の1つの欄）。"""
    words: list[Word]
    text: str                       # 正規化後の文字列
    char_ref: list[tuple[int, int] | None]  # text各文字 → (単語番号, 単語内の文字番号)

    @property
    def h(self) -> float:
        return statistics.median(w.h for w in self.words)

    @property
    def x0(self) -> int:
        return min(w.x0 for w in self.words)

    @property
    def x1(self) -> int:
        return max(w.x1 for w in self.words)

    @property
    def y0(self) -> int:
        return min(w.y0 for w in self.words)

    @property
    def y1(self) -> int:
        return max(w.y1 for w in self.words)


def group_rows(words: list[Word]) -> list[list[Word]]:
    rows: list[list[Word]] = []
    for w in sorted(words, key=lambda w: w.cy):
        for row in rows:
            ry0 = statistics.median(r.y0 for r in row)
            ry1 = statistics.median(r.y1 for r in row)
            overlap = min(ry1, w.y1) - max(ry0, w.y0)
            if overlap >= 0.5 * min(w.h, ry1 - ry0):
                row.append(w)
                break
        else:
            rows.append([w])
    for row in rows:
        row.sort(key=lambda w: w.x0)
    rows.sort(key=lambda r: statistics.median(w.cy for w in r))
    return rows


def _is_ascii_alnum(c: str) -> bool:
    return c.isascii() and c.isalnum()


def build_segment(words: list[Word]) -> Segment:
    text_parts: list[str] = []
    refs: list[tuple[int, int] | None] = []
    for wi, w in enumerate(words):
        norm, idx = normalize_with_map(w.text)
        gap = w.x0 - words[wi - 1].x1 if wi else 0
        both_alnum = (bool(text_parts) and bool(norm) and _is_ascii_alnum(text_parts[-1][-1:])
                      and _is_ascii_alnum(norm[0]))
        if text_parts and (gap > 0.6 * w.h or (both_alnum and gap > 0.3 * w.h)):
            # 見た目上の空白（例:「山田 太郎」）
            text_parts.append(" ")
            refs.append(None)
        text_parts.append(norm)
        refs.extend((wi, i) for i in idx)
    return Segment(words, fix_dashes("".join(text_parts)), refs)


def split_segments(row: list[Word], max_gap_chars: float) -> list[Segment]:
    if not row:
        return []
    med_h = statistics.median(w.h for w in row)
    groups: list[list[Word]] = [[row[0]]]
    for prev, cur in zip(row, row[1:]):
        if cur.x0 - prev.x1 > max_gap_chars * med_h:
            groups.append([cur])
        else:
            groups[-1].append(cur)
    return [build_segment(g) for g in groups]


# ---------------------------------------------------------------- 文字範囲 → 矩形

def span_boxes(seg: Segment, start: int, end: int) -> list[Box]:
    """正規化文字列の [start, end) を覆う矩形（単語ごと）を返す。"""
    per_word: dict[int, list[int]] = {}
    for ref in seg.char_ref[start:end]:
        if ref is not None:
            per_word.setdefault(ref[0], []).append(ref[1])
    boxes: list[Box] = []
    for wi, chars in per_word.items():
        w = seg.words[wi]
        n = max(1, len(w.text))
        lo, hi = min(chars), max(chars) + 1
        if lo == 0 and hi >= n:
            boxes.append((w.x0, w.y0, w.x1, w.y1))
        else:
            cw = w.w / n  # 等幅とみなして按分し、前後に1文字分の余裕をとる
            boxes.append((int(w.x0 + cw * (lo - 1)), w.y0,
                          int(w.x0 + cw * (hi + 1)), w.y1))
    return boxes


def span_union(seg: Segment, start: int, end: int) -> list[Box]:
    """span_boxes を1つの矩形にまとめる（単語間のすき間も塗る）。"""
    bs = span_boxes(seg, start, end)
    if not bs:
        return []
    return [(min(b[0] for b in bs), min(b[1] for b in bs),
             max(b[2] for b in bs), max(b[3] for b in bs))]


# ---------------------------------------------------------------- 検出本体

_SEPARATORS = " :：・|｜]）)】>＞=＝"


def _compile_labels(words: list[str]) -> list[tuple[str, re.Pattern]]:
    out = []
    for lw in sorted(words, key=len, reverse=True):
        norm, _ = normalize_with_map(lw)
        if norm.isascii():
            pat = re.compile(rf"(?<![A-Za-z]){re.escape(norm)}(?![A-Za-z])", re.IGNORECASE)
        else:
            pat = re.compile(re.escape(norm))
        out.append((lw, pat))
    return out


def _find_labels(text: str, compiled) -> list[tuple[int, int, str]]:
    taken = [False] * len(text)
    found = []
    for name, pat in compiled:
        for m in pat.finditer(text):
            if any(taken[m.start():m.end()]):
                continue
            # 「受信メール」の「メール」のような語の一部は項目名とみなさない
            if m.start() > 0 and text[m.start() - 1] not in _SEPARATORS + "　[［【(（<＜":
                continue
            for i in range(m.start(), m.end()):
                taken[i] = True
            found.append((m.start(), m.end(), name))
    return sorted(found)


class Detector:
    def __init__(self, rules: dict | None = None):
        self.rules = rules or load_rules()
        self.patterns = [
            (p["name"], re.compile(p["regex"]))
            for p in self.rules.get("patterns", []) if p.get("enabled", True)
        ]
        lab = self.rules.get("labels", {})
        self.labels_enabled = lab.get("enabled", True)
        self.labels = _compile_labels(lab.get("words", []))
        self.max_gap = float(lab.get("max_gap_chars", 3.0))
        self.col_gap = float(lab.get("column_max_gap_rows", 3.0))
        self.infer_columns = bool(lab.get("infer_label_columns", True))
        self.padding = int(self.rules.get("padding_px", 3))

    def detect(self, words: list[Word]) -> list[Detection]:
        rows = [split_segments(r, self.max_gap) for r in group_rows(words)]
        dets: list[Detection] = []
        label_cols = self._label_columns(rows) if self.labels_enabled and self.infer_columns else []
        for ri, segs in enumerate(rows):
            header = self._header_labels(segs) if self.labels_enabled else {}
            if not header and label_cols:
                dets += self._inferred_labels(segs, label_cols)
            for si, seg in enumerate(segs):
                for name, pat in self.patterns:
                    for m in pat.finditer(seg.text):
                        dets += [Detection(b, name, "auto")
                                 for b in span_union(seg, m.start(), m.end())]
                if si in header:
                    # 一覧表の見出し行：その列の下に並ぶ値を塗る
                    col_x1 = segs[si + 1].x0 if si + 1 < len(segs) else int(seg.x1 + 12 * seg.h)
                    dets += [Detection(b, f"項目:{header[si]}", "auto")
                             for b in self._column_below(rows, ri, seg.x0, col_x1, seg.h)]
                elif self.labels_enabled:
                    dets += self._label_values(rows, ri, seg)
        return [Detection(self._pad(d.box), d.kind, d.source) for d in dets]

    def _label_columns(self, rows) -> list[tuple[float, float]]:
        """項目名で始まる欄の左端x座標を集め、2つ以上そろっている位置を「項目名の列」とする。"""
        xs = sorted((seg.x0, seg.h) for segs in rows for seg in segs
                    if (f := _find_labels(seg.text, self.labels)) and f[0][0] == 0)
        cols: list[list[tuple[int, float]]] = []
        for x, h in xs:
            if cols and x - cols[-1][-1][0] <= 0.6 * h:
                cols[-1].append((x, h))
            else:
                cols.append([(x, h)])
        return [(statistics.mean(x for x, _ in c), statistics.median(h for _, h in c))
                for c in cols if len(c) >= 2]

    def _inferred_labels(self, segs: list[Segment], cols) -> list[Detection]:
        """OCRで項目名が読めなくても、項目名の列にある短い欄は項目名とみなし右隣を塗る。"""
        out: list[Detection] = []
        for seg in segs:
            if _find_labels(seg.text, self.labels) or len(seg.text.strip()) > 8:
                continue
            if not any(abs(seg.x0 - cx) <= 0.6 * ch for cx, ch in cols):
                continue
            right = self._right_segment(segs, seg, seg.x1)
            if right is not None and not _find_labels(right.text, self.labels):
                out += [Detection(b, "項目(位置から推定)", "auto")
                        for b in span_union(right, 0, len(right.text))]
        return out

    def _label_only(self, seg: Segment) -> str | None:
        t = seg.text.strip(_SEPARATORS)
        found = _find_labels(t, self.labels)
        return found[0][2] if len(found) == 1 and found[0][0] == 0 and found[0][1] == len(t) else None

    def _header_labels(self, segs: list[Segment]) -> dict[int, str]:
        """項目名だけの欄が隣り合って並ぶ行を一覧表の見出し行とみなす。

        「氏名 | 値 | フリガナ | 値」のような入力フォームの行は見出し行ではない。
        """
        found = {i: n for i, s in enumerate(segs) if (n := self._label_only(s))}
        adjacent = any(i + 1 in found for i in found)
        return found if adjacent else {}

    def _pad(self, b: Box) -> Box:
        p = self.padding
        return (max(0, b[0] - p), max(0, b[1] - p), b[2] + p, b[3] + p)

    def _label_values(self, rows, ri, seg: Segment) -> list[Detection]:
        out: list[Detection] = []
        found = _find_labels(seg.text, self.labels)
        for k, (s, e, name) in enumerate(found):
            nxt = found[k + 1][0] if k + 1 < len(found) else len(seg.text)
            v0 = e
            while v0 < nxt and seg.text[v0] in _SEPARATORS:
                v0 += 1
            kind = f"項目:{name}"
            if v0 < nxt:  # 同じ欄の右側に値がある
                out += [Detection(b, kind, "auto") for b in span_union(seg, v0, nxt)]
                continue
            # 値が無い → 右隣の欄、さらに無ければ下方向（一覧表の列）を塗る
            lab_boxes = span_boxes(seg, s, e)
            lx0 = min(b[0] for b in lab_boxes)
            lx1 = max(b[2] for b in lab_boxes)
            right = self._right_segment(rows[ri], seg, lx1)
            if right is not None and k + 1 >= len(found):
                stop = _find_labels(right.text, self.labels)
                end = stop[0][0] if stop else len(right.text)
                if end > 0:
                    out += [Detection(b, kind, "auto") for b in span_union(right, 0, end)]
                    continue
            col_x1 = (min(b[0] for b in span_boxes(seg, found[k + 1][0], found[k + 1][1]))
                      if k + 1 < len(found) else self._next_label_x(rows[ri], seg, lx1))
            out += [Detection(b, kind, "auto")
                    for b in self._column_below(rows, ri, lx0, col_x1, seg.h)]
        return out

    def _right_segment(self, row: list[Segment], seg: Segment, lx1: int) -> Segment | None:
        cands = [s for s in row if s is not seg and s.x0 >= lx1]
        if not cands:
            return None
        r = min(cands, key=lambda s: s.x0)
        # 離れすぎた欄（別の列）は対象外
        return r if r.x0 - lx1 <= 15 * seg.h else None

    def _next_label_x(self, row: list[Segment], seg: Segment, lx1: int) -> int:
        xs = [s.x0 for s in row if s is not seg and s.x0 > lx1 and _find_labels(s.text, self.labels)]
        return min(xs) if xs else int(lx1 + 12 * seg.h)

    def _column_below(self, rows, ri, x0: int, x1: int, h: float) -> list[Box]:
        boxes: list[Box] = []
        last_y = None
        left = x0 - 0.5 * h
        right = x1 - 0.3 * h
        for segs in rows[ri + 1:]:
            hit = [w for s in segs for w in s.words if left <= w.cx < right]
            if not hit:
                continue
            top = min(w.y0 for w in hit)
            if last_y is not None and top - last_y > self.col_gap * 2 * h:
                break
            if last_y is None and top - (rows[ri][0].words[0].y1) > self.col_gap * 2 * h:
                break
            # 列内に別の項目名が現れたら、そこで列の終わりとみなす
            seg_text = build_segment(hit).text
            if _find_labels(seg_text, self.labels) and len(seg_text) <= 8:
                break
            boxes.append((min(w.x0 for w in hit), min(w.y0 for w in hit),
                          max(w.x1 for w in hit), max(w.y1 for w in hit)))
            last_y = max(w.y1 for w in hit)
        return boxes


def merge_boxes(boxes: list[Box], gap: int = 2) -> list[Box]:
    """重なる・接する矩形をまとめる。"""
    bs = sorted(boxes)
    merged = True
    while merged:
        merged = False
        out: list[Box] = []
        for b in bs:
            for i, o in enumerate(out):
                if not (b[0] > o[2] + gap or b[2] < o[0] - gap or b[1] > o[3] + gap or b[3] < o[1] - gap):
                    out[i] = (min(o[0], b[0]), min(o[1], b[1]), max(o[2], b[2]), max(o[3], b[3]))
                    merged = True
                    break
            else:
                out.append(b)
        bs = out
    return bs
