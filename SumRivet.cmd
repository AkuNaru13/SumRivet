@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto setup
if not exist "frontend\dist\index.html" goto setup
if not exist ".cache\parser\python.exe" goto setup
set "PYTHONUTF8=1"
set "TMP=%CD%\.tmp"
set "TEMP=%CD%\.tmp"
".venv\Scripts\python.exe" -m backend.main
if errorlevel 1 pause
exit /b
:setup
echo SumRivet needs local setup. See README.md.
pause
exit /b 1
