@echo off
chcp 65001 >nul
title Win7 兼容打包（不切换Python版本）
color 0B

echo.
echo ╔══════════════════════════════════════════════════════╗
echo ║      Win7 兼容打包工具（使用当前 Python 版本）       ║
echo ║      使用文件夹模式提高 Win7 兼容性                 ║
echo ╚══════════════════════════════════════════════════════╝
echo.

REM 检查 Python
echo [步骤 1/4] 检查 Python 环境...
python --version >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到 Python！
    pause
    exit /b 1
)
python --version
echo [√] Python 环境正常
echo.

REM 检查 PyInstaller
echo [步骤 2/4] 检查 PyInstaller...
python -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo [提示] PyInstaller 未安装，正在安装...
    pip install pyinstaller
    if errorlevel 1 (
        echo [错误] PyInstaller 安装失败
        pause
        exit /b 1
    )
)
echo [√] PyInstaller 已就绪
echo.

REM 检查依赖库
echo [步骤 3/4] 检查依赖库...
python -c "import PyQt5; import apscheduler; import pandas; import numpy" >nul 2>&1
if errorlevel 1 (
    echo [提示] 部分依赖库未安装，正在安装...
    pip install -r requirements.txt
    if errorlevel 1 (
        echo [警告] 部分依赖库安装失败，但将继续打包
    )
)
echo [√] 依赖库检查完成
echo.

REM 清理旧的打包文件
echo [步骤 4/4] 清理旧的打包文件...
if exist "dist" rmdir /s /q "dist"
if exist "build" rmdir /s /q "build"
if exist "数据传送软件.spec" del /q "数据传送软件.spec"
echo [√] 清理完成
echo.

REM 开始打包（使用 Win7 兼容配置）
echo 开始打包（使用文件夹模式，提高 Win7 兼容性）...
echo [提示] 这可能需要 3-10 分钟，请耐心等待...
echo [提示] 打包过程中请不要关闭此窗口
echo.

python -m PyInstaller build_exe_win7.spec

if errorlevel 1 (
    echo.
    echo ╔══════════════════════════════════════════════════════╗
    echo ║                   打包失败！                        ║
    echo ╚══════════════════════════════════════════════════════╝
    echo.
    pause
    exit /b 1
) else (
    echo.
    echo ╔══════════════════════════════════════════════════════╗
    echo ║                   打包成功！                        ║
    echo ╚══════════════════════════════════════════════════════╝
    echo.
    echo [√] 打包结果位置: dist\数据传送软件\
    echo [√] 主程序: dist\数据传送软件\数据传送软件.exe
    echo.
    echo Win7 兼容性说明：
    echo - 使用文件夹模式打包，兼容性更好
    echo - 如果使用 Python 3.8+，Win7 需要安装 KB2999226
    echo - 建议在 Win7 上测试后再部署
    echo.
    echo 部署说明：
    echo 1. 将整个 dist\数据传送软件\ 文件夹复制到目标电脑
    echo 2. 运行 数据传送软件.exe 即可
    echo 3. 如果 Win7 报错缺少 DLL，需要安装 KB2999226
    echo    下载地址: https://www.microsoft.com/zh-cn/download/details.aspx?id=48234
    echo.
    
    REM 询问是否打开文件夹
    set /p open="是否打开 dist 文件夹？(Y/N): "
    if /i "%open%"=="Y" (
        explorer dist
    )
)

echo.
pause






