@echo off
REM ============================================================
REM  MockTest Tracker - reproducible Windows build script
REM  Produces: dist\MockTestTracker.exe (single file, no console)
REM  Requirements: Windows 10/11 + Python 3.11 64-bit
REM ============================================================
setlocal
cd /d "%~dp0"

echo [1/5] Creating virtual environment...
if not exist ".venv-build" (
    py -3.11 -m venv .venv-build || python -m venv .venv-build
)
call .venv-build\Scripts\activate.bat

echo [2/5] Installing build dependencies...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

echo [3/5] Generating application icon...
python build_tools\make_icon.py

echo [4/5] Running automated tests...
python -m pip install pytest
python -m pytest tests -q
if errorlevel 1 (
    echo Tests failed - aborting build.
    exit /b 1
)

echo [5/5] Building single-file executable with PyInstaller...
rmdir /s /q build 2>nul
rmdir /s /q dist 2>nul
pyinstaller --noconfirm --clean --onefile --windowed ^
    --name MockTestTracker ^
    --icon assets\app_icon.ico ^
    --add-data "assets;assets" ^
    --hidden-import PySide6.QtSvg ^
    --hidden-import PySide6.QtPrintSupport ^
    --hidden-import matplotlib.backends.backend_qtagg ^
    --exclude-module tkinter ^
    run.py

if exist "dist\MockTestTracker.exe" (
    echo.
    echo ============================================================
    echo  BUILD SUCCESSFUL
    echo  Executable: %CD%\dist\MockTestTracker.exe
    echo ============================================================
) else (
    echo BUILD FAILED - dist\MockTestTracker.exe was not created.
    exit /b 1
)
endlocal
