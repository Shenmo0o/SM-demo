@echo off
chcp 65001 >nul
echo 正在创建数据传送软件打包文件...

REM 创建临时打包目录
if exist "打包临时目录" rmdir /s /q "打包临时目录"
mkdir "打包临时目录"

REM 复制必需文件
copy "数据传送软件 (带多选和Cron定时).py" "打包临时目录\"
copy "requirements.txt" "打包临时目录\"
copy "启动程序.bat" "打包临时目录\"
copy "安装说明.md" "打包临时目录\"
copy "data_transfer.db" "打包临时目录\"

REM 复制可选文件
if exist "config_templates" xcopy "config_templates" "打包临时目录\config_templates" /s /i
if exist "智充自动copy任务.json" copy "智充自动copy任务.json" "打包临时目录\"
if exist "领充自动copy.json" copy "领充自动copy.json" "打包临时目录\"

REM 创建ZIP压缩包
powershell -Command "Compress-Archive -Path '打包临时目录\*' -DestinationPath '数据传送软件_打包_%date:~0,4%%date:~5,2%%date:~8,2%.zip' -Force"

REM 清理临时文件
rmdir /s /q "打包临时目录"

echo.
echo 打包完成！
echo 生成的压缩包：数据传送软件_打包_%date:~0,4%%date:~5,2%%date:~8,2%.zip
echo.
echo 请将此压缩包复制到其他PC，然后按照安装说明.md进行操作。
pause