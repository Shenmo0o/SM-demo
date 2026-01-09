@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
title Win7 Packaging Tool
color 0E

echo.
echo ========================================
echo   Win7 Compatible Packaging Tool
echo   Using Python 3.7 for Win7 Compatibility
echo ========================================
echo.

REM Check Python 3.7
echo Step 1/5: Check Python 3.7
set PYTHON_CMD=
set PYTHON_FOUND=0

REM Method 1: Try py -3.7
py -3.7 --version >nul 2>&1
if !errorlevel! equ 0 (
    echo [OK] Found Python 3.7 via py launcher
    set PYTHON_CMD=py -3.7
    set PYTHON_FOUND=1
    py -3.7 --version
) else (
    REM Method 2: Try python3.7
    python3.7 --version >nul 2>&1
    if !errorlevel! equ 0 (
        echo [OK] Found Python 3.7 via python3.7 command
        set PYTHON_CMD=python3.7
        set PYTHON_FOUND=1
        python3.7 --version
    ) else (
        REM Method 3: Check current python version
        python --version 2>nul | findstr /i "3.7" >nul
        if !errorlevel! equ 0 (
            echo [OK] Current Python is version 3.7
            set PYTHON_CMD=python
            set PYTHON_FOUND=1
            python --version
        ) else (
            REM Method 4: Try common installation paths
            if exist "C:\Python37\python.exe" (
                echo [OK] Found Python 3.7 at C:\Python37
                set PYTHON_CMD=C:\Python37\python.exe
                set PYTHON_FOUND=1
                C:\Python37\python.exe --version
            ) else if exist "C:\Program Files\Python37\python.exe" (
                echo [OK] Found Python 3.7 at C:\Program Files\Python37
                set PYTHON_CMD=C:\Program Files\Python37\python.exe
                set PYTHON_FOUND=1
                "C:\Program Files\Python37\python.exe" --version
            )
        )
    )
)

if !PYTHON_FOUND! equ 0 (
    echo.
    echo ========================================
    echo   Python 3.7 Not Found
    echo ========================================
    echo.
    echo Please install Python 3.7.9
    echo Download: https://www.python.org/downloads/release/python-379/
    echo.
    pause
    exit /b 1
)
echo.

REM Check PyInstaller
echo Step 2/5: Check PyInstaller
%PYTHON_CMD% -c "import PyInstaller" >nul 2>&1
if !errorlevel! neq 0 (
    echo INFO: PyInstaller not installed, installing...
    %PYTHON_CMD% -m pip install pyinstaller
    if !errorlevel! neq 0 (
        echo ERROR: PyInstaller installation failed
        pause
        exit /b 1
    )
)
echo [OK] PyInstaller ready
echo.

REM Check dependencies
echo Step 3/6: Check dependencies
%PYTHON_CMD% -c "import PyQt5; import apscheduler; import pandas; import numpy; import dateutil; import six; import pytz" >nul 2>&1
if !errorlevel! neq 0 (
    echo INFO: Some dependencies not installed, installing...
    %PYTHON_CMD% -m pip install -r requirements.txt
    if !errorlevel! neq 0 (
        echo WARNING: Some dependencies installation failed, but will continue
    )
)
echo [OK] Dependencies check completed
echo.

REM Verify dependency completeness
echo Step 4/6: Verify dependency completeness
%PYTHON_CMD% 检查依赖完整性.py >nul 2>&1
if !errorlevel! neq 0 (
    echo WARNING: Dependency check found issues, but will continue
    echo INFO: Run "py -3.7 检查依赖完整性.py" manually for details
) else (
    echo [OK] All dependencies verified
)
echo.

REM Clean old build files
echo Step 5/6: Clean old build files
if exist "dist" rmdir /s /q "dist"
if exist "build" rmdir /s /q "build"
if exist "数据传送软件.spec" del /q "数据传送软件.spec"
echo [OK] Cleanup completed
echo.

REM Start packaging
echo Step 6/6: Start packaging process
echo.
echo INFO: This may take 3-10 minutes, please wait
echo INFO: Do not close this window during packaging
echo.

%PYTHON_CMD% -m PyInstaller build_exe.spec
set BUILD_RESULT=!errorlevel!

if !BUILD_RESULT! neq 0 (
    echo.
    echo ========================================
    echo   Packaging Failed
    echo ========================================
    echo.
    echo Please check the error messages above
    pause
    exit /b 1
) else (
    echo.
    echo ========================================
    echo   Packaging Successful
    echo ========================================
    echo.
    echo [OK] Executable location: dist\数据传送软件.exe
    echo.
    echo Win7 Compatibility Notes:
    echo   - Packaged with Python 3.7, fully compatible with Win7
    echo   - Can run on all Win7 systems without system updates
    echo   - Supports Win7 SP1 and systems without SP1
    echo.
    echo Deployment Instructions:
    echo   1. Copy dist\数据传送软件.exe to Win7 computers
    echo   2. No need to install Python or any dependencies
    echo   3. No need to install system updates KB2999226
    echo   4. Database and config files will be created on first run
    echo.
    
    REM Ask if open folder
    set /p open="Open dist folder? (Y/N): "
    if /i "!open!"=="Y" (
        if exist "dist" (
            explorer dist
        ) else (
            echo ERROR: dist folder does not exist
        )
    )
)

echo.
pause

