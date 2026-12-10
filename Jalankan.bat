@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Menyiapkan lingkungan aplikasi...
    py -m venv .venv
    if errorlevel 1 goto :failed
)

".venv\Scripts\python.exe" -m pip show pynput >nul 2>&1
if errorlevel 1 (
    echo Mengunduh komponen yang dibutuhkan pertama kali...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto :failed
)

".venv\Scripts\python.exe" macro_recorder.py
if errorlevel 1 goto :failed
exit /b 0

:failed
echo.
echo Aplikasi belum bisa dijalankan. Pastikan Python sudah terpasang dan internet tersedia untuk setup pertama.
pause
exit /b 1
