@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
where python >nul 2>nul || (echo Install Python 3.11+ and add it to PATH. & exit /b 1)
python -m venv .venv || exit /b 1
.venv\Scripts\python.exe -m pip install -e ".[pdf,ocr,research]" || exit /b 1
echo Install Tesseract with eng, ara and fas language data separately.
.venv\Scripts\python.exe -m nilefinreports.cli --version
pause
