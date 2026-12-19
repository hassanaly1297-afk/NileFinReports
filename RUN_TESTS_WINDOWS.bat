@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "NILEFIN_REQUIRE_OCR=1"
where python >nul 2>nul || (echo Install Python 3.10+ and add it to PATH. & exit /b 1)
python -m venv .venv || exit /b 1
.venv\Scripts\python.exe -m pip install -e ".[dev]" || exit /b 1
.venv\Scripts\python.exe -m pytest -q --cov=nilefinreports --cov-report=term --cov-report=xml --cov-fail-under=78 --junitxml=tests-result.xml
set "RESULT=%ERRORLEVEL%"
echo Test exit code: %RESULT%
pause
exit /b %RESULT%
