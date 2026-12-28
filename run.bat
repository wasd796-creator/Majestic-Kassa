@echo off
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel%==0 (
  python pyside_app\main.py
) else (
  py -3 pyside_app\main.py
)
if errorlevel 1 pause
