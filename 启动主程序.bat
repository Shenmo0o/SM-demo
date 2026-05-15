@echo off
chcp 65001 >nul
cd /d "%~dp0"
python "数据传送软件 (带多选和Cron定时).py"
pause
