@echo off
REM Build "MajesticHelper.exe" (PySide6 version) from source. Needs Python 3.10+.
cd /d "%~dp0"
del /q "MajesticHelper.exe" 2>nul
rmdir /s /q build dist 2>nul
del /q "MajesticHelper.spec" 2>nul
set "FONTS_ARG="
if exist "fonts\Inter.ttf" set "FONTS_ARG=--add-data fonts;fonts"
set "SEED_ARG="
for %%F in (clothes_seed.json.gz servers_seed.json.gz bp_seed.json.gz bp_images.json.gz fletcher_seed.json.gz wiki_data_seed.json.gz) do (
  if exist "%%F" call set "SEED_ARG=%%SEED_ARG%% --add-data %%F;."
)
python -c "import PyInstaller" >nul 2>nul || python -m pip install --quiet pyinstaller || goto :fail
python -m PyInstaller --noconfirm --clean --onefile --noconsole --icon "icon.ico" ^
  --paths . --name "MajesticHelper" ^
  --add-data "icon.ico;." --add-data "icon.png;." --add-data "config.example.json;." ^
  --add-data "pyside_app/ui/theme.qss;pyside_app/ui" ^
  --add-data "pyside_app/ui/check_dark.svg;pyside_app/ui" ^
  --add-data "pyside_app/ui/check_light.svg;pyside_app/ui" ^
  --add-data "pyside_app/ui/chevron_down_dark.svg;pyside_app/ui" ^
  --add-data "pyside_app/ui/chevron_down_light.svg;pyside_app/ui" ^
  --add-data "pyside_app/ui/chevron_up_dark.svg;pyside_app/ui" ^
  --add-data "pyside_app/ui/chevron_up_light.svg;pyside_app/ui" ^
  %FONTS_ARG% %SEED_ARG% ^
  --hidden-import majestic_kassa --hidden-import helper_tools --hidden-import wiki_helper ^
  --hidden-import bp_helper --hidden-import fletcher_helper --hidden-import image_cache ^
  --exclude-module matplotlib --exclude-module numpy --exclude-module scipy --exclude-module pandas ^
  --exclude-module torch --exclude-module torchvision --exclude-module easyocr ^
  --exclude-module rapidocr_onnxruntime --exclude-module onnxruntime --exclude-module cv2 ^
  --exclude-module IPython --exclude-module pytest --exclude-module tkinter ^
  --exclude-module _tkinter --exclude-module customtkinter ^
  pyside_app/main.py || goto :fail
copy /y "dist\MajesticHelper.exe" "MajesticHelper.exe" >nul
if errorlevel 1 (
  echo.
  echo Copy failed: close running "MajesticHelper.exe" and run build_pyside.bat again.
  exit /b 1
)
rmdir /s /q build dist 2>nul
del /q "MajesticHelper.spec" 2>nul
echo.
echo Done: MajesticHelper.exe
exit /b 0
:fail
echo.
echo Build failed. Python 3.10+ with pip is required.
exit /b 1
