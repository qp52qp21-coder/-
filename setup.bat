@echo off
chcp 65001 >nul
cd /d %~dp0
echo === 個人情報マスキングツール セットアップ ===
where py >nul 2>nul
if errorlevel 1 (
  echo Python が見つかりません。python.org から Python 3.12 以降（無償）をインストールしてください。
  echo インストール時に「Add python.exe to PATH」にチェックを入れてください。
  pause
  exit /b 1
)
if not exist .venv (
  py -3 -m venv .venv || (echo 仮想環境の作成に失敗しました & pause & exit /b 1)
)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt || (echo ライブラリのインストールに失敗しました & pause & exit /b 1)
echo.
echo セットアップ完了。run_gui.bat をダブルクリックで起動できます。
pause
