@echo off
chcp 65001 >nul
cd /d %~dp0
rem exe版（Pythonが入っていないPCでも使える）を dist\PiiMasker に作る
if not exist .venv call setup.bat
.venv\Scripts\python -m pip install pyinstaller || exit /b 1
.venv\Scripts\python -m PyInstaller --noconfirm --clean --windowed --name PiiMasker ^
  --add-data "pii_masker\default_rules.json;pii_masker" ^
  --collect-submodules winrt app.py || exit /b 1
if not exist dist\PiiMasker\templates mkdir dist\PiiMasker\templates
copy /y README.md dist\PiiMasker\ >nul
copy /y pii_masker\default_rules.json dist\PiiMasker\rules.json >nul
echo.
echo 完成: dist\PiiMasker\PiiMasker.exe （フォルダごと配布してください）
