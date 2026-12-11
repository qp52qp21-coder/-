# CLAUDE.md（作業の引き継ぎ書）

## このリポジトリは何か
基幹システムの**画面キャプチャ（静止画）と画面録画（動画）から個人情報を黒塗りする** Windows 向けツール（試作版）。
職員が画像を生成AIや自作プログラムに渡す前に、PC内だけで個人情報を消すことが目的。
利用者向けの説明は `README.md`。

## 絶対に守ること
- **処理はすべてローカルで完結させる。** 外部サービスやクラウドAPIに画像・文字を送る機能は追加しない。
- **本物の個人情報（実際の画面キャプチャ・動画・氏名など）をリポジトリに入れない。** このリポジトリは公開設定。テスト用データは `tests/make_dummy.py` の架空データだけを使う。
- 自分の組織の基幹システム用テンプレート（`templates/*.json`）や `rules.json` はコミットしない。
- ログ（`masking_log.csv`）に検出した文字列そのものを書かない（種類と座標のみ）。
- 費用のかかる外部サービス・有償ソフトは使わない（無償のもののみ）。

## 構成
| ファイル | 役割 |
|---|---|
| `pii_masker/ocr.py` | OCR。Windows標準OCR（`winrt`、優先）→ Tesseract（予備）の順に自動選択 |
| `pii_masker/detect.py` | 検出本体。OCRの単語を行→欄（Segment）にまとめ、正規表現と項目名ルールで矩形を出す |
| `pii_masker/default_rules.json` | 検出ルール（正規表現・項目名）。利用者は exe と同じ場所の `rules.json` で上書き可 |
| `pii_masker/templates.py` | 画面の決まった位置を塗るテンプレート（座標は画面に対する割合） |
| `pii_masker/video.py` | 動画。変化があったコマだけOCR、前後の判定点の枠を合成、動いているコマは全面モザイク |
| `pii_masker/gui.py` | 確認画面（tkinter）。左ドラッグで枠追加、右クリックで削除 |
| `pii_masker/cli.py` / `app.py` | コマンド入口 / exe の入口（引数なしでGUI） |
| `pii_masker/paths.py` | exe版は exe と同じフォルダを基準に templates・rules.json を探す |
| `setup.bat` / `run_gui.bat` / `build_exe.bat` | 環境作成 / 起動 / exe作成（PyInstaller、`dist\PiiMasker`） |
| `.github/workflows/windows-build.yml` | push 時に GitHub の Windows でテストと exe 作成。成果物は Actions の Artifacts |

## 検出の考え方（改修時の注意）
- 文字は NFKC 正規化（全角→半角、数字に挟まれた長音記号→`-`）してから照合。元の位置との対応表を保持している。
- 項目名（「氏名」など）は、**語の先頭か区切り記号の直後にあるときだけ**項目名とみなす（「受信メール」の「メール」は対象外）。
- 項目名の右の値を塗る。値が無ければ右隣の欄、見出し行（項目名だけの欄が隣り合う行）なら下の列全体を塗る。
- OCRが項目名を読み違えても、他の行で項目名が縦にそろう位置にある短い欄は項目名と推定する（`infer_label_columns`）。
- 方針は**安全側（塗りすぎは許容、塗り漏れを防ぐ）**。自動検出は補助で、テンプレートと人の目視確認が主役。

## テスト
```
.venv\Scripts\python -m pytest tests
```
- `tests/test_e2e_tesseract.py` と動画テストは Tesseract が必要（無ければスキップ）。
- `tests/test_windows_ocr.py` は Windows のみ。日本語OCRが無い環境ではスキップ。
- 結合テストは「架空データを描いた正解位置が黒く塗られているか（被覆率95%以上）」で判定する。

## これまでの経緯と残課題
- クラウド環境で作成し、GitHub の Windows 環境でテストと exe 作成まで確認済み（Windows標準OCRの呼び出しは英語で動作確認済み）。
- 作業ブランチ: `claude/hopeful-lovelace-wb2blv`（`main` には未統合）。
- 残課題:
  - 日本語版 Windows 実機での Windows標準OCR の精度確認（テスト用素材: test1〜3 の画像、test4 の動画）
  - 項目名の無い場所の氏名（メールの署名など）は検出できない → 手動の枠で対応している
  - 圧縮で荒れた動画ではOCRの読み違いが増える
  - 顔写真・手書きは対象外
