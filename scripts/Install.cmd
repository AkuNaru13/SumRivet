@echo off
setlocal
cd /d "%~dp0"
python -I -B offline_setup.py
if errorlevel 1 (
  echo Setup did not finish. Read README.md before retrying.
  pause
  exit /b 1
)
pause
