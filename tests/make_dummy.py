"""テスト用のダミー基幹システム画面（架空のデータ）を作る。"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    r"C:\Windows\Fonts\meiryo.ttc",
    r"C:\Windows\Fonts\msgothic.ttc",
    r"C:\Windows\Fonts\YuGothM.ttc",
    r"C:\Windows\Fonts\BIZ-UDGothicR.ttc",
]

PII = {
    "name": "架空 花子",
    "kana": "カクウ ハナコ",
    "birth": "昭和55年4月1日",
    "addr": "東京都架空区見本町1丁目2番3号",
    "tel": "03-1234-5678",
    "mail": "hanako@example.jp",
    "zip": "〒123-4567",
    "num": "1234 5678 9012",
    "row_name": "見本 太郎",
    "row_tel": "090-9876-5432",
}


def font(size):
    for p in FONT_CANDIDATES:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    raise RuntimeError("日本語フォントがありません")


def make_screen(offset_y: int = 0, size=(1280, 720), boxes: dict | None = None) -> Image.Image:
    """boxes に dict を渡すと、個人情報を描いた位置（正解の矩形）を記録する。"""
    img = Image.new("RGB", size, (240, 240, 240))
    d = ImageDraw.Draw(img)
    f, fb = font(22), font(26)
    pii_values = set(PII.values())

    def put(xy, text, key=None):
        d.text(xy, text, font=f, fill="black")
        if boxes is not None and (key or text in pii_values):
            boxes[key or text] = d.textbbox(xy, text, font=f)
    d.rectangle((0, 0, size[0], 50), fill=(30, 70, 140))
    d.text((20, 10), "住民情報照会システム", font=fb, fill="white")
    y = 80 + offset_y
    rows = [
        ("氏名", PII["name"], "フリガナ", PII["kana"]),
        ("生年月日", PII["birth"], "電話番号", PII["tel"]),
        ("住所", PII["zip"] + " " + PII["addr"], None, None),
        ("メール", PII["mail"], "個人番号", PII["num"]),
    ]
    for l1, v1, l2, v2 in rows:
        d.text((40, y), l1, font=f, fill="black")
        put((200, y), v1, "住所欄" if l1 == "住所" else None)
        if l2:
            d.text((680, y), l2, font=f, fill="black")
            put((840, y), v2)
        y += 50
    # 一覧表（項目名が見出し行、値が下に並ぶ）
    y += 20
    d.text((40, y), "氏名", font=f, fill="black")
    d.text((360, y), "電話", font=f, fill="black")
    d.text((700, y), "処理区分", font=f, fill="black")
    for nm, tel in [(PII["row_name"], PII["row_tel"]), ("例示 次郎", "080-1111-2222")]:
        y += 45
        put((40, y), nm, nm)
        put((360, y), tel, tel)
        d.text((700, y), "転入", font=f, fill="black")
    return img


if __name__ == "__main__":
    make_screen().save("dummy_screen.png")
