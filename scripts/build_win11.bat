@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0\.."

echo === Building CopyRemember for Windows 11 ===

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3 not found in PATH. Please install Python 3.10+ from python.org.
    exit /b 1
)

if not exist ".venv-win" (
    echo Creating virtual environment .venv-win ...
    python -m venv .venv-win
)

call ".venv-win\Scripts\activate.bat"
python -m pip install --upgrade pip
pip install -r requirements.txt Pillow pyinstaller

if not exist "assets\icon.ico" (
    echo Generating Windows icon ...
    python scripts\generate_icons.py
)

echo Running PyInstaller ...
pyinstaller --clean --noconfirm copy_remember.spec

if exist "dist\CopyRemember.exe" (
    echo.
    echo [SUCCESS] Build finished: dist\CopyRemember.exe
) else (
    echo [ERROR] Build failed.
    exit /b 1
)
endlocal
