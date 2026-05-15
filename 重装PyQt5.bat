@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist "venv\Scripts\pip.exe" (
    echo [ERROR] Not found: venv\Scripts\pip.exe
    echo Please create venv first or run this .bat from project root.
    pause
    exit /b 1
)

echo Reinstalling PyQt5 (Win7 compatible range) ...
"venv\Scripts\pip.exe" install --force-reinstall "PyQt5>=5.15.0,<=5.15.9" PyQt5-Qt5 PyQt5-sip
if errorlevel 1 (
    echo.
    echo [ERROR] pip failed.
    pause
    exit /b 1
)

echo.
echo Done. Check platforms folder:
dir /b "venv\Lib\site-packages\PyQt5\Qt5\plugins\platforms\qwindows.dll" 2>nul
if errorlevel 1 (
    echo WARNING: qwindows.dll not found - try: pip install --upgrade pip
) else (
    echo OK: qwindows.dll exists.
)
echo.
pause
