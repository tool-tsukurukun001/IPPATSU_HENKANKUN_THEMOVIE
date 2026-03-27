@echo off
chcp 65001 >nul
set "PY=%~dp0convert_folder_to_avi.py"
if not exist "%PY%" (
  echo convert_folder_to_avi.py が見つかりません。
  pause
  exit /b 1
)
REM フォルダを複数まとめてドロップ可（各フォルダがソース一覧に入ります）。出力先を選んで「変換・コピーを開始」。
REM GUI 上でも複数ドラッグするには: pip install -r "%~dp0requirements.txt"
python "%PY%" %*
if errorlevel 1 pause
