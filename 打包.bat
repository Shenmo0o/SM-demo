@echo off
chcp 65001 >nul
echo ========================================
echo 数据传送软件 - 打包脚本
echo ========================================
echo.

echo [1/3] 检查 Python 环境...
python --version
if errorlevel 1 (
    echo 错误: 未找到 Python，请先安装 Python 3.6 或更高版本
    pause
    exit /b 1
)
echo Python 环境检查通过
echo.

echo [2/3] 检查依赖库...
python -c "import PyQt5; import apscheduler; import pandas; print('依赖库检查通过')" 2>nul
if errorlevel 1 (
    echo 警告: 部分依赖库可能未安装
    echo 正在安装依赖库...
    pip install -r requirements.txt
    if errorlevel 1 (
        echo 错误: 依赖库安装失败
        pause
        exit /b 1
    )
)
echo.

echo [3/3] 开始打包...
echo 这可能需要几分钟时间，请耐心等待...
echo.

REM 使用 python -m PyInstaller 确保能找到 PyInstaller
python -m PyInstaller build_exe.spec

if errorlevel 1 (
    echo.
    echo ========================================
    echo 打包失败！
    echo ========================================
    echo 请检查错误信息并重试
    pause
    exit /b 1
) else (
    echo.
    echo ========================================
    echo 打包成功！
    echo ========================================
    echo.
    echo 可执行文件位置: dist\数据传送软件.exe
    echo.
    echo 可以将此文件复制到其他 Windows 电脑运行
    echo 无需安装 Python 或任何依赖库
    echo.
)

pause

