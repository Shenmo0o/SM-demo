@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
chcp 65001 >nul
title 数据传送软件打包 - 出错将停留
echo ========================================
echo   数据传送软件 - 完整打包脚本（Win7 适配）
echo   目标部署: Win7 及以上，使用 Python 3.7 打包
echo ========================================
echo.

REM 检查Python是否安装
python --version >nul 2>&1
set "TMP_EXIT=%ERRORLEVEL%"
if %TMP_EXIT% GEQ 1 (
    echo [错误] 未检测到Python，请先安装 Python 3.7.9
    echo 下载: https://www.python.org/downloads/release/python-379/
    pause
    exit /b 1
)

echo [1/7] 检查Python版本（需 3.7 以适配 Win7）...
python --version
python -c "import sys; v=sys.version_info; exit(0 if v.major==3 and v.minor==7 else 1)" >nul 2>&1
if %ERRORLEVEL% GEQ 1 (
    echo [警告] 当前非 Python 3.7，打包的 EXE 可能无法在 Win7 上运行
    echo [建议] 使用 Python 3.7.9 打包以确保 Win7 兼容
    echo.
    pause
)
echo.

REM 检查 pip 版本（pip 24.1+ 不支持 Python 3.7）
echo [2/7] 检查 pip 版本...
python -c "import pip; v=tuple(map(int,pip.__version__.split('.')[:2])); exit(0 if v<=(24,0) else 1)" >nul 2>&1
if %ERRORLEVEL% GEQ 1 (
    echo [警告] pip 版本过高，Python 3.7 下可能异常。请勿执行 pip install --upgrade pip
)
echo.

REM 检查PyInstaller是否安装
echo [3/7] 检查PyInstaller...
python -c "import PyInstaller" >nul 2>&1
set "TMP_EXIT=%ERRORLEVEL%"
if %TMP_EXIT% GEQ 1 (
    echo PyInstaller未安装，正在安装...
    pip install pyinstaller
    if !ERRORLEVEL! GEQ 1 (
        echo [错误] PyInstaller安装失败
        pause
        exit /b 1
    )
    echo PyInstaller安装成功
) else (
    echo PyInstaller已安装
)
echo.

REM 检查依赖是否安装（Win7 兼容版本）
echo [4/7]
echo 检查依赖包（Win7 兼容）...
python -c "import PyQt5; import pandas; import apscheduler; import watchdog; import dateutil; import numpy" >nul 2>&1
set "TMP_EXIT=%ERRORLEVEL%"
if %TMP_EXIT% GEQ 1 (
    echo 正在安装依赖包（requirements.txt 已含 Win7 版本约束）...
    pip install -r requirements.txt
    if !ERRORLEVEL! GEQ 1 (
        echo.
        echo [错误] 依赖安装失败，请检查上方错误信息
        echo [提示] 可尝试: pip install -r requirements-pinned.txt
        echo.
        pause
        exit /b 1
    )
) else (
    echo 依赖包检查通过
)
echo.

REM 清理旧的构建文件
echo [5/7] 清理旧的构建文件...
if exist "build" (
    echo 删除build目录...
    rmdir /s /q "build"
)
if exist "dist" (
    echo 删除dist目录...
    rmdir /s /q "dist"
)
if exist "__pycache__" (
    echo 删除__pycache__目录...
    rmdir /s /q "__pycache__"
)
echo 清理完成
echo.

REM 检查spec文件是否存在
if not exist "build_exe.spec" (
    echo [错误] 未找到build_exe.spec文件
    echo 请确保build_exe.spec文件存在
    pause
    exit /b 1
)

REM 执行打包（设置环境变量防止打包分析阶段启动主窗口）
echo [6/7] 开始打包，这可能需要几分钟
echo.
set "PACK_START=%date% %time%"
set PYINSTALLER_BUILD=1
pyinstaller --clean build_exe.spec
set "PYINST_EXIT=%ERRORLEVEL%"
if %PYINST_EXIT% GEQ 1 (
    echo.
    echo ========================================
    echo [错误] 打包失败，请向上滚动查看错误信息
    echo ========================================
    echo.
    pause
    exit /b 1
)
echo.

REM 检查打包结果（杀毒软件可能将exe重命名为.exe.notanexecutable）
set "exe_src=dist\数据传送软件.exe.notanexecutable"
set "exe_dst=dist\数据传送软件.exe"
if exist "%exe_src%" (
    echo [提示] 检测到杀毒软件将EXE重命名为 .notanexecutable，正在恢复...
    move /y "%exe_src%" "%exe_dst%" >nul 2>&1
    if not exist "%exe_dst%" (
        echo [错误] 重命名失败，杀毒软件可能已锁定或隔离文件
        echo [建议] 1. 将项目目录添加到杀毒软件白名单/排除项
        echo [建议] 2. 从杀毒软件隔离区恢复文件后，手动改名为 数据传送软件.exe
        echo [建议] 3. 临时关闭杀毒软件后重新运行本脚本
        echo.
        echo 当前目录: %cd%
        echo 目标路径: %cd%\%exe_src%
        pause
        exit /b 1
    )
    echo [提示] 已恢复EXE文件。建议将项目目录添加到杀毒软件白名单，避免下次打包被拦截。
    echo.
)
if not exist "dist\数据传送软件.exe" (
    echo [错误] 打包失败，未找到生成的EXE文件
    echo [提示] 若杀毒软件拦截，请将项目目录添加到白名单后重新打包
    pause
    exit /b 1
)

echo [7/7] 打包完成！
echo.
echo ========================================
echo   打包结果
echo ========================================
echo EXE文件位置: dist\数据传送软件.exe
echo.

REM 显示文件大小
for %%F in ("dist\数据传送软件.exe") do (
    echo 文件大小: %%~zF 字节 (约 %%~zF/1048576 MB)
)
echo.

REM 创建发布目录
echo 创建发布包...
set "release_dir=发布包_%date:~0,4%%date:~5,2%%date:~8,2%"
if exist "%release_dir%" rmdir /s /q "%release_dir%"
mkdir "%release_dir%"

REM 复制EXE文件
copy "dist\数据传送软件.exe" "%release_dir%\"
echo 已复制: 数据传送软件.exe

REM 检测当前 Python 架构，包含对应的 VC++ 运行库
python -c "import sys; exit(0 if sys.maxsize > 2**32 else 1)" >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    set "arch=x64"
) else (
    set "arch=x86"
)
echo 当前打包架构: %arch%
set "vcredist_name=vc_redist.%arch%.exe"
set "vcredist_src=redist\%vcredist_name%"
if exist "%vcredist_src%" (
    copy "%vcredist_src%" "%release_dir%\%vcredist_name%" >nul
    echo 已复制: %vcredist_name%
) else (
    echo 正在下载 VC++ 2015-2022 运行库 (%arch%)...
    cd /d "%release_dir%"
    powershell -NoProfile -Command "Invoke-WebRequest -Uri 'https://aka.ms/vs/17/release/%vcredist_name%' -OutFile '%vcredist_name%' -UseBasicParsing"
    cd /d "%~dp0"
    if exist "%release_dir%\%vcredist_name%" (
        echo 已下载: %vcredist_name%
    ) else (
        echo [提示] 未能下载 vc_redist，请手动将 %vcredist_name% 放入发布包
    )
)

REM 创建说明文件
(
echo 数据传送软件 - 独立运行版本
echo.
echo 使用说明：
echo 1. 首次运行前，如提示缺少 VC++ 运行库，请先运行 vc_redist.x64.exe 或 vc_redist.x86.exe 安装
echo 2. 双击"数据传送软件.exe"即可运行
echo 3. 首次运行会在程序目录创建 data_transfer.db 数据库文件
echo 4. 无需安装 Python，所有组件已打包在 EXE 中
echo.
echo 注意事项：
echo - 本包使用 Python 3.7 打包，兼容 Win7 及以上系统
echo - 64位版本需64位Windows；32位版本兼容32/64位Windows
echo - 如程序无法启动，请先安装同目录下的 vc_redist 运行库
echo - 请将程序放在有写权限的目录（勿放 Program Files 等受保护目录）
echo - 首次运行需解压，系统盘（C:）建议至少保留 200MB 可用空间
echo - 如被杀毒软件拦截，请将程序添加到白名单
echo - 程序会在运行目录创建日志文件：data_transfer_app.log
echo.
echo 打包时间: %date% %time%
) > "%release_dir%\使用说明.txt"
echo 已创建: 使用说明.txt

set "PACK_END=%date% %time%"
echo.
echo ========================================
echo   打包完成！
echo ========================================
echo 打包开始时间: %PACK_START%
echo 打包结束时间: %PACK_END%
echo.
echo 发布包位置: %release_dir%\
echo.
echo 请将整个"%release_dir%"文件夹复制到目标电脑即可使用
echo 无需安装任何其他软件或依赖
echo.
echo ========================================
echo   按任意键关闭窗口...
echo ========================================
pause
