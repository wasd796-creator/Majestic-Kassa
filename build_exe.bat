@echo off
REM Rebuild "Majestic Helper.exe" from source. Needs Python 3.10+.
cd /d "%~dp0"
del /q "Majestic Helper.exe" 2>nul
rmdir /s /q build dist __pycache__ 2>nul
del /q *.spec 2>nul
set "FONTS_ARG="
if exist "fonts\Inter.ttf" set "FONTS_ARG=--add-data fonts;fonts"
set "SEED_ARG="
if exist "clothes_seed.json.gz" set "SEED_ARG=--add-data clothes_seed.json.gz;."
set "SERVERS_SEED_ARG="
if exist "servers_seed.json.gz" set "SERVERS_SEED_ARG=--add-data servers_seed.json.gz;."
set "BP_SEED_ARG="
if exist "bp_seed.json.gz" set "BP_SEED_ARG=--add-data bp_seed.json.gz;."
set "BP_IMAGES_ARG="
if exist "bp_images.json.gz" set "BP_IMAGES_ARG=--add-data bp_images.json.gz;."
set "FLETCHER_SEED_ARG="
if exist "fletcher_seed.json.gz" set "FLETCHER_SEED_ARG=--add-data fletcher_seed.json.gz;."
set "WIKI_SEED_ARG="
if exist "wiki_data_seed.json.gz" set "WIKI_SEED_ARG=--add-data wiki_data_seed.json.gz;."
python -m pip install --quiet --upgrade pyinstaller -r requirements.txt || goto :fail
python -m PyInstaller --noconfirm --clean --onefile --noconsole --icon "icon.ico" --add-data "icon.ico;." --add-data "icon.png;." --add-data "config.example.json;." %FONTS_ARG% %SEED_ARG% %SERVERS_SEED_ARG% %BP_SEED_ARG% %BP_IMAGES_ARG% %FLETCHER_SEED_ARG% %WIKI_SEED_ARG% --exclude-module matplotlib --exclude-module numpy --exclude-module scipy --exclude-module pandas --exclude-module torch --exclude-module torchvision --exclude-module easyocr --exclude-module rapidocr_onnxruntime --exclude-module onnxruntime --exclude-module cv2 --exclude-module IPython --exclude-module pytest --exclude-module tkinter.test --name "Majestic Helper" majestic_kassa.py || goto :fail
copy /y "dist\Majestic Helper.exe" "Majestic Helper.exe" >nul
if errorlevel 1 (
  echo.
  echo Copy failed: close running "Majestic Helper.exe" and run build_exe.bat again.
  pause
  exit /b 1
)
rmdir /s /q build dist 2>nul
del /q *.spec 2>nul
echo.
echo Done: Majestic Helper.exe
pause
exit /b 0
:fail
echo.
echo Build failed. Python 3.10+ with pip is required.
pause
exit /b 1
