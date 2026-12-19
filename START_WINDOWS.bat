@echo off
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
 echo Install Python 3.11+ from https://www.python.org/downloads/ and add it to PATH.
 pause
 exit /b 1
)
set "PYTHONPATH=%~dp0src;%PYTHONPATH%"
if not exist reports.sqlite if exist data\EGX100.sqlite copy /y data\EGX100.sqlite reports.sqlite >nul
set "GLOBAL_ARG="
if exist data\Global.sqlite set "GLOBAL_ARG=--global-db data\Global.sqlite"
if exist data\SEC_CompanyFacts_2021_2025.sqlite set "GLOBAL_ARG=--global-db data\SEC_CompanyFacts_2021_2025.sqlite"
echo Open http://127.0.0.1:8765 in your browser.
if exist ".venv\Scripts\python.exe" (
 .venv\Scripts\python.exe -m nilefinreports.cli --db reports.sqlite dashboard %GLOBAL_ARG%
) else (
 python -m nilefinreports.cli --db reports.sqlite dashboard %GLOBAL_ARG%
)
pause
