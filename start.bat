@echo off
chcp 65001 >nul
setlocal

echo ============================================
echo   TikTok Creator Analyzer
echo ============================================
echo.

:: 1. Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [LOI] Chua cai Python. Tai tai: https://www.python.org/downloads/
    echo Nho tick "Add Python to PATH" khi cai!
    pause
    exit /b 1
)

:: 2. Check Python packages — install if missing
python -c "import flask, playwright" >nul 2>&1
if errorlevel 1 (
    echo [Setup] Cai thu vien Python lan dau...
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [LOI] Cai thu vien that bai. Kiem tra ket noi mang.
        pause
        exit /b 1
    )
)

:: 3. Check Playwright Chromium browser — install if missing
:: ms-playwright cache lives in %LOCALAPPDATA%\ms-playwright
if not exist "%LOCALAPPDATA%\ms-playwright\chromium-*" (
    echo [Setup] Cai Playwright Chromium browser lan dau...
    python -m playwright install chromium
    if errorlevel 1 (
        echo [LOI] Cai Playwright browser that bai.
        pause
        exit /b 1
    )
)

:: 4. Launch
echo.
echo ============================================
echo   Dang khoi dong... Mo trinh duyet: http://localhost:5500
echo   Nhan Ctrl+C de dung.
echo ============================================
echo.

:: Auto-open browser sau 2 giay
start "" /b cmd /c "timeout /t 3 >nul & start http://localhost:5500"

python app.py
pause
