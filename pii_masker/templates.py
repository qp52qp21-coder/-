"""画面テンプレート：基幹システムの決まった位置の欄を、OCRに頼らず必ず塗る。

座標は画像サイズに対する割合（0〜1）で保存するので、解像度が多少違っても使える。
（ウィンドウの位置や大きさが変わる場合は、全画面表示でキャプチャすること）
"""
from __future__ import annotations

import json
from pathlib import Path

from .detect import Box, Detection

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"


def list_templates(folder: Path = TEMPLATE_DIR) -> list[str]:
    return sorted(p.stem for p in folder.glob("*.json")) if folder.exists() else []


def load_template(name: str, folder: Path = TEMPLATE_DIR) -> dict:
    with open(folder / f"{name}.json", encoding="utf-8") as f:
        return json.load(f)


def save_template(name: str, boxes: list[Box], size: tuple[int, int],
                  folder: Path = TEMPLATE_DIR) -> Path:
    W, H = size
    data = {
        "name": name,
        "regions": [
            {"x": round(b[0] / W, 5), "y": round(b[1] / H, 5),
             "w": round((b[2] - b[0]) / W, 5), "h": round((b[3] - b[1]) / H, 5)}
            for b in boxes
        ],
    }
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


def template_detections(tpl: dict, size: tuple[int, int]) -> list[Detection]:
    W, H = size
    out = []
    for r in tpl.get("regions", []):
        x0, y0 = int(r["x"] * W), int(r["y"] * H)
        out.append(Detection((x0, y0, x0 + int(round(r["w"] * W)), y0 + int(round(r["h"] * H))),
                             r.get("label", "テンプレート"), "template"))
    return out
