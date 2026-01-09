@echo off
chcp 65001 >nul
title 检查打包环境
color 0B

echo.
echo ╔══════════════════════════════════════════════════════╗
echo ║           检查打包环境                               ║
echo ╚══════════════════════════════════════════════════════╝
echo.

echo [1] 检查 Python 版本...
python --version
if errorlevel 1 (
    echo [×] Python 未安装
    echo 请安装 Python 3.6-3.9
) else (
    echo [√] Python 已安装
)
echo.

echo [2] 检查 PyInstaller...
python -c "import PyInstaller; print('版本:', PyInstaller.__version__)" 2>nul
if errorlevel 1 (
    echo [×] PyInstaller 未安装
    echo 运行: pip install pyinstaller
) else (
    echo [√] PyInstaller 已安装
)
echo.

echo [3] 检查依赖库...
echo.
python -c "import PyQt5; print('[√] PyQt5')" 2>nul || echo [×] PyQt5 未安装
python -c "import apscheduler; print('[√] APScheduler')" 2>nul || echo [×] APScheduler 未安装
python -c "import pandas; print('[√] Pandas')" 2>nul || echo [×] Pandas 未安装
python -c "import openpyxl; print('[√] OpenPyXL')" 2>nul || echo [×] OpenPyXL 未安装
python -c "import watchdog; print('[√] Watchdog')" 2>nul || echo [×] Watchdog 未安装（可选）
echo.

echo [4] 检查源文件...
if exist "数据传送软件 (带多选和Cron定时).py" (
    echo [√] 源文件存在
) else (
    echo [×] 源文件不存在
)
echo.

echo [5] 检查打包配置...
if exist "build_exe.spec" (
    echo [√] 打包配置文件存在
) else (
    echo [×] 打包配置文件不存在
)
echo.

echo ═══════════════════════════════════════════════════════
echo 检查完成！
echo.
echo 如果所有项目都显示 [√]，可以开始打包
echo 如果有 [×]，请先安装缺失的组件
echo ═══════════════════════════════════════════════════════
echo.

pause






