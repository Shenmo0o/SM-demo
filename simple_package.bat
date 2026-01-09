@echo off
echo Creating package for data transfer software...

REM Create temp directory
if exist "pkg_temp" rmdir /s /q "pkg_temp"
mkdir "pkg_temp"

REM Copy required files
copy "数据传送软件 (带多选和Cron定时).py" "pkg_temp\"
copy "requirements.txt" "pkg_temp\"
copy "启动程序.bat" "pkg_temp\"
copy "data_transfer.db" "pkg_temp\"

REM Create zip file
powershell -Command "Compress-Archive -Path 'pkg_temp\*' -DestinationPath 'data_transfer_package.zip' -Force"

REM Clean up
rmdir /s /q "pkg_temp"

echo Package created successfully!
echo Zip file: data_transfer_package.zip
echo.
echo Please copy this zip file to other PCs and run 启动程序.bat to use.
pause