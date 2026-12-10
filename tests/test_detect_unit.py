from pii_masker.detect import Detector
from pii_masker.ocr import Word
from pii_masker.textnorm import normalize_with_map


def chars(text, x, y, cw=20, h=20):
    """1文字ずつの単語（Windows OCR の日本語出力に近い形）を作る。"""
    return [Word(c, x + i * cw, y, x + (i + 1) * cw, y + h) for i, c in enumerate(text)]


def kinds(dets):
    return {d.kind for d in dets}


def covered(dets, word):
    return any(d.box[0] <= word.x0 and d.box[2] >= word.x1 and d.box[1] <= word.y0
               and d.box[3] >= word.y1 for d in dets)


def test_normalize_fullwidth_and_dash():
    t, idx = normalize_with_map("０３ー１２３４ー５６７８")
    assert t == "03-1234-5678"
    assert len(idx) == len(t)


def test_phone_fullwidth_detected():
    ws = chars("電話０３ー１２３４ー５６７８", 0, 0)
    dets = Detector().detect(ws)
    assert "電話番号" in kinds(dets)
    assert all(covered(dets, w) for w in ws[2:])


def test_label_value_right_same_row():
    ws = chars("氏名", 0, 0) + chars("山田太郎", 200, 0)
    dets = Detector().detect(ws)
    assert all(covered(dets, w) for w in ws[2:])
    assert not covered(dets, ws[0])  # 項目名そのものは塗らない


def test_column_header_masks_rows_below():
    ws = chars("氏名", 0, 0) + chars("処理区分", 400, 0)
    names = chars("山田太郎", 0, 40) + chars("鈴木一郎", 0, 80)
    others = chars("転入", 400, 40)
    dets = Detector().detect(ws + names + others)
    assert all(covered(dets, w) for w in names)
    assert not any(covered(dets, w) for w in others)


def test_email_and_honorific():
    ws = [Word("送付先:", 0, 0, 80, 20), Word("taro@example.jp", 100, 0, 300, 20)]
    ws += chars("佐藤様", 0, 60)
    dets = Detector().detect(ws)
    assert {"メールアドレス", "敬称つき氏名"} <= kinds(dets)


def test_no_detection_on_plain_ui_text():
    ws = chars("検索条件を入力してください", 0, 0)
    assert Detector().detect(ws) == []


def test_label_inside_word_is_not_label():
    """画面タイトル「受信メール」の下の本文を、項目「メール」の列として塗らない。"""
    title = chars("受信メール", 0, 0)
    body = chars("先日の件でご連絡しました", 0, 40)
    dets = Detector().detect(title + body)
    assert not any(covered(dets, w) for w in body)


def test_broken_email_and_named_sender():
    """OCRで項目名やピリオドが崩れても、差出人の名前とアドレスを塗る。"""
    ws = [Word("EWA:", 0, 0, 60, 20)] + chars("見本花子", 70, 0)
    ws += [Word("<hanako.mihon@exampleJD>", 160, 0, 460, 20)]
    dets = Detector().detect(ws)
    assert all(covered(dets, w) for w in ws[1:])
