param([string]$PythonExe = 'python')
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
& $PythonExe -m pip install ".[pdf,ocr,research,structured]" pyinstaller
if ($LASTEXITCODE -ne 0) { throw 'Dependency install failed' }
& $PythonExe -m PyInstaller --clean --noconfirm --name NileFinReports --exclude-module PIL --collect-data nilefinreports --collect-all pypdfium2 --collect-all pypdfium2_raw --collect-all openpyxl --hidden-import nilefinreports.xbrl --hidden-import nilefinreports.retrieval --hidden-import nilefinreports.advanced --paths src tools/windows_entry.py
if ($LASTEXITCODE -ne 0) { throw 'Frozen build failed' }
& .\dist\NileFinReports\NileFinReports.exe --verify-pillow-absent
if ($LASTEXITCODE -ne 0) { throw 'Unexpected Pillow package present' }
& .\dist\NileFinReports\NileFinReports.exe --version
if ($LASTEXITCODE -ne 0) { throw 'Frozen executable smoke test failed' }
& .\dist\NileFinReports\NileFinReports.exe --db "$env:TEMP\nilefin-frozen-$PID.sqlite" global-summary
if ($LASTEXITCODE -ne 0) { throw 'Frozen DB smoke test failed' }
Copy-Item RUN_PORTABLE.vbs -Destination dist/NileFinReports/
Write-Host 'Portable folder built; use RUN_PORTABLE.vbs. Tesseract and language packs remain external. Not signed.'
