@echo off
REM Data Transfer Software Startup Script
REM Version: 2025-12-26
REM Encoding: ANSI (for best Windows compatibility)

cls
echo Starting Data Transfer Software...
echo.

REM Try to run with pythonw.exe first (no console window)
pythonw.exe "数据传送软件 (带多选和Cron定时).py"

REM If pythonw.exe fails, try with python.exe (with console)
if errorlevel 1 (
    echo pythonw.exe not found, trying with python.exe...
    python.exe "数据传送软件 (带多选和Cron定时).py"
)

REM Final error check
if errorlevel 1 (
    echo.
    echo ERROR: Failed to start the application!
    echo Please check if Python 3.8-3.12 is properly installed.
    echo Press any key to exit...
    pause >nul
    exit /b 1
)

exit /b 0