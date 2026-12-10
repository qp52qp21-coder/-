"""保存場所の決定。

exe版（PyInstaller）のときは exe と同じフォルダ、通常は このリポジトリのフォルダを基準にする。
"""
from __future__ import annotations

import sys
from pathlib import Path


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def template_dir() -> Path:
    return app_dir() / "templates"


def rules_path() -> Path:
    """app_dir に rules.json があればそれを、無ければ標準ルールを使う。"""
    user = app_dir() / "rules.json"
    return user if user.exists() else Path(__file__).with_name("default_rules.json")
