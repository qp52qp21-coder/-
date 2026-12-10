"""exe版の入口。引数なしで起動したら確認画面（GUI）を開く。"""
import os
import sys

# ウィンドウ版exeでは標準出力が無いので、print でエラーにならないようにする
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from pii_masker.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:] or ["gui"]))
