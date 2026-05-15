@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
chcp 65001 >nul
title 32-bit build - pause on error
echo ========================================
echo   Data Transfer - 32-bit build, Win7 compatible
echo   Use Python 3.7 for Win7
echo ========================================
echo.

REM 尝试使用 32 位 Python（优先 3.7 以适配 Win7）
set "PY32="
for %%v in (7 8 9 10 11 12) do (
    py -3.%%v-32 -c "import sys" >nul 2>&1
    if !ERRORLEVEL! EQU 0 (
        set "PY32=py -3.%%v-32"
        goto :found32
    )
)
echo [错误] 未找到 32 位 Python
echo.
echo 请先安装 32 位 Python：
echo 1. 从 https://www.python.org/downloads/ 下载 32 位安装包
echo 2. 安装时勾选 "Add Python to PATH"
echo 3. 若已安装 64 位，可同时安装 32 位（选择不同目录）
echo.
pause
exit /b 1

:found32
echo Using 32-bit Python: %PY32%
%PY32% --version
echo.

REM 检查 PyInstaller
echo 检查 PyInstaller...
%PY32% -c "import PyInstaller" >nul 2>&1
if %ERRORLEVEL% GEQ 1 (
    echo 正在安装 PyInstaller...
    %PY32% -m pip install pyinstaller
)

REM Check deps (Win7 compatible)
echo Checking dependencies...
%PY32% -c "import PyQt5; import pandas; import apscheduler; import watchdog; import dateutil; import numpy" >nul 2>&1
if %ERRORLEVEL% GEQ 1 (
    echo Installing dependencies...
    %PY32% -m pip install -r requirements.txt
    REM Verify by import; use !ERRORLEVEL! so we read import result, not pip (pip can set 1 on warning)
    %PY32% -c "import PyQt5; import pandas; import apscheduler; import watchdog; import dateutil; import numpy" >nul 2>&1
    if !ERRORLEVEL! GEQ 1 (
        echo.
        echo [ERROR] Import check failed. Running import again to show error:
        %PY32% -c "import PyQt5; import pandas; import apscheduler; import watchdog; import dateutil; import numpy"
        echo.
        pause
        exit /b 1
    )
)
echo.

REM 清理
echo 清理旧构建...
if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"
if exist "__pycache__" rmdir /s /q "__pycache__"
echo.

REM 打包
echo 开始 32 位打包...
set PYINSTALLER_BUILD=1
%PY32% -m PyInstaller --clean build_exe.spec
if %ERRORLEVEL% GEQ 1 (
    echo.
    echo [错误] 打包失败，请向上滚动查看错误信息
    pause
    exit /b 1
)

REM 处理杀毒软件重命名
if exist "dist\数据传送软件.exe.notanexecutable" (
    move /y "dist\数据传送软件.exe.notanexecutable" "dist\数据传送软件.exe" >nul 2>&1
)

if not exist "dist\数据传送软件.exe" (
    echo [错误] 未找到生成的 EXE
    pause
    exit /b 1
)

REM 创建发布目录（32位版本单独目录）
set "release_dir=发布包_32位_%date:~0,4%%date:~5,2%%date:~8,2%"
if exist "%release_dir%" rmdir /s /q "%release_dir%"
mkdir "%release_dir%"

copy "dist\数据传送软件.exe" "%release_dir%\"
echo 已复制: 数据传送软件.exe (32位)

REM 复制/下载 vc_redist.x86.exe
set "vcredist_name=vc_redist.x86.exe"
set "vcredist_src=redist\%vcredist_name%"
if exist "%vcredist_src%" (
    copy "%vcredist_src%" "%release_dir%\%vcredist_name%" >nul
    echo 已复制: %vcredist_name%
) else (
    echo 正在下载 VC++ 2015-2022 运行库 (x86)...
    cd /d "%release_dir%"
    powershell -NoProfile -Command "Invoke-WebRequest -Uri 'https://aka.ms/vs/17/release/vc_redist.x86.exe' -OutFile 'vc_redist.x86.exe' -UseBasicParsing"
    cd /d "%~dp0"
    if exist "%release_dir%\%vcredist_name%" echo 已下载: %vcredist_name%
)

REM 创建说明
(
echo 数据传送软件 - 32位版本（兼容 32/64 位 Windows）
echo.
echo 使用说明：
echo 1. 首次运行前，如提示缺少 VC++ 运行库，请先运行 vc_redist.x86.exe
echo 2. 双击"数据传送软件.exe"即可运行
echo 3. 本 32 位版本可在 32 位和 64 位 Windows 上运行
echo.
echo 注意事项：
echo - 请将程序放在有写权限的目录
echo - 首次运行需解压，系统盘建议至少保留 200MB 可用空间
echo - 如被杀毒软件拦截，请添加到白名单
) > "%release_dir%\使用说明.txt"

echo.
echo ========================================
echo   32 位打包完成！
echo ========================================
echo 发布包位置: %release_dir%\
echo.
pause
