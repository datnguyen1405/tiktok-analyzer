@echo off
chcp 65001 >nul
echo ============================================
echo   TikTok Analyzer - Cai dat lan dau
echo ============================================
echo.

:: Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [LOI] Chua cai Python. Tai tai: https://www.python.org/downloads/
    echo Nho tick "Add Python to PATH" khi cai!
    pause
    exit /b 1
)

echo [1/3] Cai thu vien Python...
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [LOI] Cai thu vien that bai. Kiem tra ket noi mang.
    pause
    exit /b 1
)

echo.
echo [2/3] Cai Playwright Chromium browser...
python -m playwright install chromium
if errorlevel 1 (
    echo [LOI] Cai Playwright browser that bai.
    pause
    exit /b 1
)

echo.
echo [3/3] Hoan tat!
echo ============================================
echo   Setup xong! Gio mo start.bat de chay.
echo ============================================
pause
