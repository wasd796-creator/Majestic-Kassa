@echo off
cd /d "%~dp0"
where pythonw >nul 2>&1
if errorlevel 1 (
  echo Python ne naiden. Ustanovi Python 3.10+ s python.org i galochku "Add to PATH".
  pause
  exit /b 1
)
start "" pythonw "%~dp0majestic_kassa.py"
