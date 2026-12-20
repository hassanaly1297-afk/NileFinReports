@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (echo Run INSTALL_WINDOWS.bat first. & exit /b 1)
start "" ".venv\Scripts\pythonw.exe" -m nilefinreports.launcher "%~1"
exit /b 0
