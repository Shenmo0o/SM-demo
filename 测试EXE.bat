@echo off
chcp 65001 >nul
echo 正在启动数据传送工具...
cd /d "%~dp0dist"
start "" "DataTransferTool.exe"
echo 程序已启动，请检查任务管理器确认程序是否运行
echo.
echo 如果程序未能正常启动，请检查：
echo 1. 确保已安装Python 3.8或更高版本
echo 2. 确保系统已安装Visual C++运行库
echo 3. 检查杀毒软件是否阻止程序运行
pause