@echo off
setlocal
cd /d "%~dp0"

if not exist ".build-venv\Scripts\python.exe" (
    echo Menyiapkan lingkungan build...
    py -m venv .build-venv
    if errorlevel 1 goto :failed
)

".build-venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :failed
".build-venv\Scripts\python.exe" -m pip install -r requirements-build.txt
if errorlevel 1 goto :failed
".build-venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed --name MacroStudio-2.0.16 --workpath build-2.0.16 --icon assets\macro-studio.ico --add-data "assets\macro-studio.png;assets" --collect-submodules pynput macro_recorder.py
if errorlevel 1 goto :failed

echo.
echo Selesai: dist\MacroStudio-2.0.16.exe
pause
exit /b 0

:failed
echo.
echo Build gagal. Pesan di atas menunjukkan bagian yang perlu diperiksa.
pause
exit /b 1
