@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
chcp 65001 >nul

echo ========================================
echo  数据传送软件 - 通用打包（32位 + 64位）
echo  输出：发布包_通用_YYYYMMDD（含 x86/x64 + 自动识别启动脚本）
echo ========================================
echo.

REM 基础检查
if not exist "数据传送软件 (带多选和Cron定时).py" (
  echo [ERROR] 缺少主程序：数据传送软件 (带多选和Cron定时).py
  exit /b 1
)
if not exist "build_exe.spec" (
  echo [ERROR] 缺少 64位 spec：build_exe.spec
  exit /b 1
)
if not exist "build_exe_32_onedir.spec" (
  echo [ERROR] 缺少 32位 spec：build_exe_32_onedir.spec
  exit /b 1
)
if not exist "启动程序_自动识别.bat" (
  echo [WARN] 未找到启动器：启动程序_自动识别.bat（稍后发布包里将缺失该文件）
)

REM 计算日期 YYYYMMDD（避免区域化 %date% 解析失败）
for /f %%i in ('powershell -NoProfile -Command "(Get-Date).ToString(\"yyyyMMdd\")"') do set "DATESTR=%%i"
if "%DATESTR%"=="" set "DATESTR=UNKNOWN"

set "WORKROOT=C:\build_datatransfer_universal_bat"
set "WORK32=%WORKROOT%\x86"
set "WORK64=%WORKROOT%\x64"

REM 清理旧工作目录
if exist "%WORKROOT%" rmdir /s /q "%WORKROOT%" >nul 2>&1
mkdir "%WORK32%" >nul 2>&1
mkdir "%WORK64%" >nul 2>&1

echo [1/4] 复制源文件到短路径工作目录...
copy /y "数据传送软件 (带多选和Cron定时).py" "%WORK32%\" >nul
copy /y "build_exe_32_onedir.spec" "%WORK32%\build_exe.spec" >nul
copy /y "数据传送软件 (带多选和Cron定时).py" "%WORK64%\" >nul
copy /y "build_exe.spec" "%WORK64%\build_exe.spec" >nul
echo OK
echo.

echo [2/4] 打包 32 位（onedir 目录版）...
pushd "%WORK32%"
set PYINSTALLER_BUILD=1
py -3.7-32 -m PyInstaller --clean build_exe.spec --noconfirm
if errorlevel 1 (
  echo.
  echo [ERROR] 32位打包失败，请向上滚动查看 PyInstaller 输出
  popd
  exit /b 1
)
popd
echo OK
echo.

echo [3/4] 打包 64 位（onefile 单文件版）...
pushd "%WORK64%"
set PYINSTALLER_BUILD=1
py -3.7-64 -m PyInstaller --clean build_exe.spec --noconfirm
if errorlevel 1 (
  echo.
  echo [ERROR] 64位打包失败，请向上滚动查看 PyInstaller 输出
  popd
  exit /b 1
)
REM 杀软可能重命名
if exist "dist\数据传送软件.exe.notanexecutable" (
  move /y "dist\数据传送软件.exe.notanexecutable" "dist\数据传送软件.exe" >nul 2>&1
)
popd
echo OK
echo.

echo [4/4] 组装通用发布包...
set "RELEASE=发布包_通用_%DATESTR%"
if exist "%RELEASE%" rmdir /s /q "%RELEASE%" >nul 2>&1
mkdir "%RELEASE%\x86" >nul 2>&1
mkdir "%RELEASE%\x64" >nul 2>&1

REM 复制 32 位目录版产物
if not exist "%WORK32%\dist\数据传送软件\数据传送软件.exe" (
  echo [ERROR] 未找到 32位产物：%WORK32%\dist\数据传送软件\数据传送软件.exe
  exit /b 1
)
xcopy /e /i /y "%WORK32%\dist\数据传送软件\*" "%RELEASE%\x86\" >nul

REM 复制 64 位单文件产物
if not exist "%WORK64%\dist\数据传送软件.exe" (
  echo [ERROR] 未找到 64位产物：%WORK64%\dist\数据传送软件.exe
  exit /b 1
)
copy /y "%WORK64%\dist\数据传送软件.exe" "%RELEASE%\x64\" >nul

REM 复制启动器与工具
if exist "启动程序_自动识别.bat" copy /y "启动程序_自动识别.bat" "%RELEASE%\" >nul
if exist "updater.py" copy /y "updater.py" "%RELEASE%\" >nul
if exist "make_update_manifest.py" copy /y "make_update_manifest.py" "%RELEASE%\" >nul

REM 写入说明
(
echo 数据传送软件 - 通用发布包（32位 + 64位）
echo.
echo 目录说明：
echo - x86\ : 32 位版本（兼容 32 位系统；也可在 64 位系统运行）
echo - x64\ : 64 位版本（仅 64 位系统可运行）
echo.
echo 推荐启动方式：
echo - 双击 启动程序_自动识别.bat
echo.
echo 日志说明：
echo - watchdog.log：仅在看门狗模式/重启相关时生成
echo - data_transfer_app.log：默认关闭（需在 设置-其它设置 勾选后才会写入）
) > "%RELEASE%\使用说明.txt"

echo OK
echo.
echo ========================================
echo  通用打包完成！
echo ========================================
echo 发布包位置：%CD%\%RELEASE%\
echo.
exit /b 0

