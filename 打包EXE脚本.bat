@echo off
chcp 65001 >nul
echo 正在使用PyInstaller打包数据传送软件为EXE文件...

REM 设置默认EXE名称
set EXE_NAME=DataTransferTool

REM 如果提供了自定义名称，则使用它
if not "%1"=="" set EXE_NAME=%1

REM 使用PyInstaller打包，使用英文名称避免编码问题
echo 开始打包，EXE名称: %EXE_NAME%
python -m PyInstaller ^
    --name="%EXE_NAME%" ^
    --onefile ^
    --windowed ^
    --icon=NONE ^
    --add-data="data_transfer.db;." ^
    --hidden-import=PyQt5.QtWidgets ^
    --hidden-import=PyQt5.QtCore ^
    --hidden-import=PyQt5.QtGui ^
    --hidden-import=apscheduler.schedulers.background ^
    --hidden-import=apscheduler.triggers.cron ^
    --hidden-import=apscheduler.triggers.interval ^
    --hidden-import=pandas ^
    --hidden-import=openpyxl ^
    --hidden-import=xlrd ^
    --hidden-import=xlwt ^
    "数据传送软件 (带多选和Cron定时).py"

if %errorlevel% equ 0 (
    echo.
    echo 打包成功！
    echo EXE文件位置：dist\%EXE_NAME%.exe
    echo.
    echo 请将以下文件一起复制到其他电脑：
    echo 1. dist\%EXE_NAME%.exe
    echo 2. data_transfer.db（数据库文件）
    echo.
    echo 在其他电脑上直接双击运行"%EXE_NAME%.exe"即可！
) else (
    echo.
    echo 打包失败，请检查错误信息。
)

pause