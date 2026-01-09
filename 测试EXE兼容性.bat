@echo off
echo Testing DataTransferTool.exe compatibility...
echo.
cd /d "K:\合并数据库\领充\老化\1\DATA-UPLOAD\通义2\dist"
dir DataTransferTool.exe
echo.
if not exist "DataTransferTool.exe" (
    echo Error: DataTransferTool.exe not found
    echo Please ensure the packaging script ran successfully
    pause
    exit /b 1
)
echo Starting DataTransferTool.exe...
start "" "DataTransferTool.exe"
echo.
echo If the program starts normally, the EXE file has good compatibility.
echo If the program fails to start, please check:
echo 1. Ensure Python 3.11 is installed on the target computer
echo 2. Ensure the necessary VC++ runtime libraries are installed
echo 3. Check if antivirus software is blocking the program
echo 4. Check if firewall is blocking network access
echo.
pause