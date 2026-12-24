@echo off
REM Rebuild "Majestic Kassa.exe" from source. Needs Python 3.10+.
cd /d "%~dp0"
del /q "Majestic Kassa.exe" 2>nul
rmdir /s /q build dist __pycache__ 2>nul
del /q *.spec 2>nul
set "SEED_ARG="
if exist "clothes_seed.json.gz" set "SEED_ARG=--add-data clothes_seed.json.gz;."
set "SERVERS_SEED_ARG="
if exist "servers_seed.json.gz" set "SERVERS_SEED_ARG=--add-data servers_seed.json.gz;."
python -m pip install --quiet --upgrade pyinstaller -r requirements.txt || goto :fail
python -m PyInstaller --noconfirm --clean --onefile --noconsole --icon "icon.ico" --add-data "icon.ico;." --add-data "icon.png;." --add-data "fonts;fonts" --add-data "config.example.json;." %SEED_ARG% %SERVERS_SEED_ARG% --exclude-module matplotlib --exclude-module numpy --exclude-module scipy --exclude-module pandas --exclude-module torch --exclude-module torchvision --exclude-module easyocr --exclude-module rapidocr_onnxruntime --exclude-module onnxruntime --exclude-module cv2 --exclude-module IPython --exclude-module pytest --exclude-module tkinter.test --name "Majestic Kassa" majestic_kassa.py || goto :fail
copy /y "dist\Majestic Kassa.exe" "Majestic Kassa.exe" >nul
if errorlevel 1 (
  echo.
  echo Copy failed: close running "Majestic Kassa.exe" and run build_exe.bat again.
  pause
  exit /b 1
)
rmdir /s /q build dist 2>nul
del /q *.spec 2>nul
echo.
echo Done: Majestic Kassa.exe
pause
exit /b 0
:fail
echo.
echo Build failed. Python 3.10+ with pip is required.
pause
exit /b 1
