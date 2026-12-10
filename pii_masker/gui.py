"""確認画面（tkinter：Python標準で追加インストール不要）。

操作：
  ・「画像を開く」「フォルダを開く」で読み込み → 自動検出された枠が赤で表示される
  ・左ドラッグ … 塗る枠を追加
  ・右クリック … 枠を削除（誤検出の取り消し）
  ・「保存して次へ」… masked フォルダへ黒塗り画像を保存
  ・「枠をテンプレート保存」… 今の枠の位置を、同じ画面用のテンプレートとして保存
"""
from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageTk

from .detect import Detection, Detector, load_rules
from .masking import apply_mask
from .ocr import create_engine
from .pipeline import IMAGE_EXTS, detect_image, mask_detections, output_path, summarize, write_log
from .templates import list_templates, load_template, save_template

VIDEO_EXTS = {".mp4", ".avi", ".mov", ".wmv", ".mkv"}
COLORS = {"auto": "red", "template": "blue", "manual": "orange"}


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("個人情報マスキング（ローカル処理）")
        root.geometry("1280x860")
        self.detector = Detector(load_rules())
        self.engine = None
        self.engine_error = ""
        self.files: list[Path] = []
        self.index = 0
        self.image: Image.Image | None = None
        self.dets: list[Detection] = []
        self.scale = 1.0
        self.drag_start = None
        self.drag_rect = None
        self.preview = tk.BooleanVar(value=False)
        self._build()
        threading.Thread(target=self._init_engine, daemon=True).start()

    # ------------------------------------------------------------ 画面構成
    def _build(self):
        bar = ttk.Frame(self.root, padding=4)
        bar.pack(fill="x")
        ttk.Button(bar, text="画像を開く", command=self.open_images).pack(side="left")
        ttk.Button(bar, text="フォルダを開く", command=self.open_folder).pack(side="left")
        ttk.Button(bar, text="動画を処理", command=self.open_video).pack(side="left", padx=(12, 0))
        ttk.Label(bar, text="  テンプレート:").pack(side="left")
        self.tpl = ttk.Combobox(bar, width=18, state="readonly",
                                values=["（なし）"] + list_templates())
        self.tpl.current(0)
        self.tpl.pack(side="left")
        ttk.Button(bar, text="再検出", command=self.redetect).pack(side="left", padx=4)
        ttk.Button(bar, text="枠をテンプレート保存", command=self.save_tpl).pack(side="left")
        ttk.Checkbutton(bar, text="塗り後プレビュー", variable=self.preview,
                        command=self.redraw).pack(side="left", padx=8)
        ttk.Button(bar, text="保存して次へ ▶", command=self.save_next).pack(side="right")
        ttk.Button(bar, text="◀ 前へ", command=lambda: self.go(-1)).pack(side="right")

        self.canvas = tk.Canvas(self.root, bg="#888")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.canvas.bind("<Button-3>", self.on_right)
        self.canvas.bind("<Configure>", lambda e: self.redraw())

        self.status = tk.StringVar(value="OCRエンジンを準備中…")
        ttk.Label(self.root, textvariable=self.status, anchor="w", padding=4).pack(fill="x")
        self.progress = ttk.Progressbar(self.root, mode="determinate", maximum=1.0)
        self.progress.pack(fill="x")

    def _init_engine(self):
        try:
            self.engine = create_engine("auto")
            msg = f"OCR: {self.engine.name}　画像を開いてください。赤=自動検出 / 青=テンプレート / 橙=手動"
        except Exception as e:  # noqa: BLE001
            self.engine_error = str(e)
            msg = "OCRが使えません（テンプレートと手動の枠のみ使用できます）"
        self.root.after(0, lambda: self.status.set(msg))

    # ------------------------------------------------------------ ファイル操作
    def open_images(self):
        paths = filedialog.askopenfilenames(
            filetypes=[("画像", " ".join(f"*{e}" for e in IMAGE_EXTS))])
        if paths:
            self.files, self.index = [Path(p) for p in paths], 0
            self.load_current()

    def open_folder(self):
        d = filedialog.askdirectory()
        if d:
            self.files = sorted(p for p in Path(d).iterdir() if p.suffix.lower() in IMAGE_EXTS)
            self.index = 0
            if self.files:
                self.load_current()
            else:
                messagebox.showinfo("情報", "画像がありません")

    def _template(self):
        name = self.tpl.get()
        return None if name in ("", "（なし）") else load_template(name)

    def load_current(self):
        src = self.files[self.index]
        self.image = Image.open(src)
        self.image.load()
        self.dets = []
        self.redraw()
        self.redetect()

    def redetect(self):
        if self.image is None:
            return
        self.status.set("検出中…")
        img, tpl = self.image, self._template()

        def work():
            dets = detect_image(img, self.engine, self.detector, tpl)
            self.root.after(0, lambda: self._set_dets(dets))
        threading.Thread(target=work, daemon=True).start()

    def _set_dets(self, dets):
        manual = [d for d in self.dets if d.source == "manual"]
        self.dets = dets + manual
        src = self.files[self.index]
        self.status.set(f"[{self.index + 1}/{len(self.files)}] {src.name}　{summarize(self.dets)}"
                        "　※漏れがないか目視で確認してください")
        self.redraw()

    def go(self, delta):
        if self.files and 0 <= self.index + delta < len(self.files):
            self.index += delta
            self.load_current()

    def save_next(self):
        if self.image is None:
            return
        src = self.files[self.index]
        out = output_path(src)
        out.parent.mkdir(parents=True, exist_ok=True)
        mask_detections(self.image, self.dets).save(out, format="PNG")
        write_log(out.parent / "masking_log.csv", src, out, self.dets,
                  self.engine.name if self.engine else "なし")
        self.status.set(f"保存しました: {out}")
        if self.index + 1 < len(self.files):
            self.go(1)
        else:
            messagebox.showinfo("完了", f"すべて保存しました。\n{out.parent}")

    def save_tpl(self):
        if self.image is None or not self.dets:
            return
        name = simpledialog.askstring("テンプレート保存", "テンプレート名（例: 住民情報照会画面）")
        if not name:
            return
        boxes = [d.box for d in self.dets if d.source in ("manual", "template")] or \
                [d.box for d in self.dets]
        save_template(name, boxes, self.image.size)
        self.tpl["values"] = ["（なし）"] + list_templates()
        self.tpl.set(name)
        messagebox.showinfo("保存", "手動・テンプレートの枠を保存しました。\n"
                                  "（手動の枠が無い場合は全ての枠を保存）")

    def open_video(self):
        path = filedialog.askopenfilename(
            filetypes=[("動画", " ".join(f"*{e}" for e in VIDEO_EXTS))])
        if not path:
            return
        from .video import process_video
        src = Path(path)
        out = output_path(src).with_suffix(".mp4")
        tpl = self._template()

        def prog(msg, r):
            self.root.after(0, lambda: (self.status.set(msg), self.progress.configure(value=r)))

        def work():
            try:
                res = process_video(src, out, self.engine, self.detector, tpl, progress=prog)
                self.root.after(0, lambda: messagebox.showinfo(
                    "完了", f"出力: {res['output']}\n確認用一覧: {res['contact_sheet']}\n\n"
                            "確認用一覧と動画を必ず目視で確認してください。"))
            except Exception as e:  # noqa: BLE001
                self.root.after(0, lambda: messagebox.showerror("エラー", str(e)))
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ 描画・マウス
    def redraw(self):
        c = self.canvas
        c.delete("all")
        if self.image is None:
            return
        cw, ch = max(1, c.winfo_width()), max(1, c.winfo_height())
        W, H = self.image.size
        self.scale = min(cw / W, ch / H, 1.0)
        shown = (apply_mask(self.image, [d.box for d in self.dets])
                 if self.preview.get() else self.image)
        disp = shown.convert("RGB").resize((max(1, int(W * self.scale)), max(1, int(H * self.scale))))
        self._tk = ImageTk.PhotoImage(disp)
        c.create_image(0, 0, anchor="nw", image=self._tk)
        if not self.preview.get():
            s = self.scale
            for d in self.dets:
                x0, y0, x1, y1 = d.box
                c.create_rectangle(x0 * s, y0 * s, x1 * s, y1 * s,
                                   outline=COLORS.get(d.source, "red"), width=2)

    def on_press(self, e):
        self.drag_start = (e.x, e.y)
        self.drag_rect = self.canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="orange", width=2)

    def on_drag(self, e):
        if self.drag_rect:
            x, y = self.drag_start
            self.canvas.coords(self.drag_rect, x, y, e.x, e.y)

    def on_release(self, e):
        if not self.drag_start or self.image is None:
            return
        x, y = self.drag_start
        self.drag_start = None
        if abs(e.x - x) > 3 and abs(e.y - y) > 3:
            s = self.scale
            box = (int(min(x, e.x) / s), int(min(y, e.y) / s),
                   int(max(x, e.x) / s), int(max(y, e.y) / s))
            self.dets.append(Detection(box, "手動", "manual"))
        self.redraw()

    def on_right(self, e):
        s = self.scale
        px, py = e.x / s, e.y / s
        hits = [d for d in self.dets if d.box[0] <= px <= d.box[2] and d.box[1] <= py <= d.box[3]]
        if hits:
            smallest = min(hits, key=lambda d: (d.box[2] - d.box[0]) * (d.box[3] - d.box[1]))
            self.dets.remove(smallest)
            self.redraw()


def run():
    root = tk.Tk()
    App(root)
    root.mainloop()
