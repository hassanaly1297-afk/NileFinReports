@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
where python >nul 2>nul || (echo Install Python 3.11 or newer from python.org and add it to PATH. & exit /b 1)
if not exist ".venv\Scripts\python.exe" python -m venv .venv || exit /b 1
.venv\Scripts\python.exe -m pip install ".[research,pdf,ocr]" || exit /b 1
.venv\Scripts\python.exe -m nilefinreports.cli --version || exit /b 1
echo Installed application. Run RUN_WINDOWS.bat to open the workspace launcher.
