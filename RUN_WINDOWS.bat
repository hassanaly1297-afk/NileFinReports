@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (echo Run INSTALL_WINDOWS.bat first. & exit /b 1)
set "WORKSPACE=%LOCALAPPDATA%\NileFinReports\workspace"
if not "%~1"=="" set "WORKSPACE=%~1"
.venv\Scripts\python.exe -m nilefinreports.cli workspace "%WORKSPACE%"
exit /b %ERRORLEVEL%
