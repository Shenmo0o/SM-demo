# 设置UTF-8编码
$OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "   数据传送软件 - 完整打包脚本（Win7 适配）" -ForegroundColor Cyan
Write-Host "   目标部署: Win7 及以上，使用 Python 3.7 打包" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# 检查Python是否安装
Write-Host "[1/7] 检查Python版本（需 3.7 以适配 Win7）..." -ForegroundColor Yellow
try {
    $pythonVersion = python --version 2>&1
    Write-Host $pythonVersion -ForegroundColor Green
    python -c "import sys; exit(0 if sys.version_info[:2]==(3,7) else 1)" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[警告] 当前非 Python 3.7，打包的 EXE 可能无法在 Win7 上运行" -ForegroundColor Yellow
        Write-Host "[建议] 使用 Python 3.7.9 打包以确保 Win7 兼容" -ForegroundColor Yellow
    }
} catch {
    Write-Host "[错误] 未检测到Python，请先安装 Python 3.7.9" -ForegroundColor Red
    Write-Host "下载: https://www.python.org/downloads/release/python-379/" -ForegroundColor Gray
    Read-Host "按Enter键退出"
    exit 1
}
Write-Host ""

# 检查 pip 版本
Write-Host "[2/7] 检查 pip 版本..." -ForegroundColor Yellow
python -c "import pip; v=tuple(map(int,pip.__version__.split('.')[:2])); exit(0 if v<=(24,0) else 1)" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[警告] pip 版本过高，Python 3.7 下可能异常。请勿执行 pip install --upgrade pip" -ForegroundColor Yellow
}
Write-Host ""

# 检查PyInstaller是否安装
Write-Host "[3/7] 检查PyInstaller..." -ForegroundColor Yellow
try {
    python -c "import PyInstaller" 2>&1 | Out-Null
    Write-Host "PyInstaller已安装" -ForegroundColor Green
} catch {
    Write-Host "PyInstaller未安装，正在安装..." -ForegroundColor Yellow
    pip install pyinstaller
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[错误] PyInstaller安装失败" -ForegroundColor Red
        Read-Host "按Enter键退出"
        exit 1
    }
    Write-Host "PyInstaller安装成功" -ForegroundColor Green
}
Write-Host ""

# 检查依赖是否安装（Win7 兼容版本）
Write-Host "[4/7] 检查依赖包（Win7 兼容）..." -ForegroundColor Yellow
try {
    python -c "import PyQt5; import pandas; import apscheduler; import watchdog; import dateutil; import numpy" 2>&1 | Out-Null
    Write-Host "依赖包检查通过" -ForegroundColor Green
} catch {
    Write-Host "正在安装依赖包（requirements.txt 已含 Win7 版本约束）..." -ForegroundColor Yellow
    pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[错误] 依赖安装失败，请检查上方错误信息" -ForegroundColor Red
        Write-Host "[提示] 可尝试: pip install -r requirements-pinned.txt" -ForegroundColor Yellow
        Read-Host "按Enter键退出"
        exit 1
    }
    Write-Host "依赖包安装完成" -ForegroundColor Green
}
Write-Host ""

# 清理旧的构建文件
Write-Host "[5/7] 清理旧的构建文件..." -ForegroundColor Yellow
$dirsToClean = @("build", "dist", "__pycache__")
foreach ($dir in $dirsToClean) {
    if (Test-Path $dir) {
        Write-Host "删除 $dir 目录..." -ForegroundColor Gray
        Remove-Item -Path $dir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
Write-Host "清理完成" -ForegroundColor Green
Write-Host ""

# 检查spec文件是否存在
if (-not (Test-Path "build_exe.spec")) {
    Write-Host "[错误] 未找到build_exe.spec文件" -ForegroundColor Red
    Write-Host "请确保build_exe.spec文件存在" -ForegroundColor Red
    Read-Host "按Enter键退出"
    exit 1
}

# 执行打包（设置环境变量防止打包分析阶段启动主窗口）
Write-Host "[6/7] 开始打包（这可能需要几分钟）..." -ForegroundColor Yellow
Write-Host ""
$env:PYINSTALLER_BUILD = "1"
pyinstaller --clean build_exe.spec
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "[错误] 打包失败，请向上滚动查看错误信息" -ForegroundColor Red
    Read-Host "按Enter键退出"
    exit 1
}
Write-Host ""

# 检查打包结果（杀毒软件可能将exe重命名为.exe.notanexecutable）
if (Test-Path "dist\数据传送软件.exe.notanexecutable") {
    Write-Host "[提示] 检测到杀毒软件将EXE重命名为 .notanexecutable，正在恢复..." -ForegroundColor Yellow
    try {
        Rename-Item "dist\数据传送软件.exe.notanexecutable" "数据传送软件.exe"
        Write-Host "[提示] 已恢复EXE文件。建议将项目目录添加到杀毒软件白名单，避免下次打包被拦截。" -ForegroundColor Yellow
    } catch {
        Write-Host "[错误] 重命名失败，请手动将 dist\数据传送软件.exe.notanexecutable 改名为 数据传送软件.exe" -ForegroundColor Red
        Read-Host "按Enter键退出"
        exit 1
    }
}
if (-not (Test-Path "dist\数据传送软件.exe")) {
    Write-Host "[错误] 打包失败，未找到生成的EXE文件" -ForegroundColor Red
    Write-Host "[提示] 若杀毒软件拦截，请将项目目录添加到白名单后重新打包" -ForegroundColor Yellow
    Read-Host "按Enter键退出"
    exit 1
}

Write-Host "[7/7] 打包完成！" -ForegroundColor Green
Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "   打包结果" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "EXE文件位置: dist\数据传送软件.exe" -ForegroundColor Green
Write-Host ""

# 显示文件大小
$exeFile = Get-Item "dist\数据传送软件.exe" -ErrorAction SilentlyContinue
if ($exeFile) {
    $fileSizeMB = [math]::Round($exeFile.Length / 1MB, 2)
    Write-Host "文件大小: $($exeFile.Length) 字节 (约 $fileSizeMB MB)" -ForegroundColor Green
}
Write-Host ""

# 创建发布目录
Write-Host "创建发布包..." -ForegroundColor Yellow
$dateString = Get-Date -Format "yyyyMMdd"
$releaseDir = "发布包_$dateString"
if (Test-Path $releaseDir) {
    Remove-Item -Path $releaseDir -Recurse -Force
}
New-Item -Path $releaseDir -ItemType Directory | Out-Null

# 复制EXE文件
Copy-Item "dist\数据传送软件.exe" "$releaseDir\" -Force
Write-Host "已复制: 数据传送软件.exe" -ForegroundColor Green

# 创建说明文件
$readmeContent = @"
数据传送软件 - 独立运行版本

使用说明：
1. 双击"数据传送软件.exe"即可运行
2. 首次运行会在程序目录创建data_transfer.db数据库文件
3. 无需安装Python或其他依赖，所有组件已打包在EXE中

注意事项：
- 如果程序无法运行，请检查是否被杀毒软件拦截
- 建议将程序添加到杀毒软件白名单
- 程序会在运行目录创建日志文件：data_transfer_app.log

打包时间: $(Get-Date -Format "yyyy-MM-dd HH:mm:ss")
"@
$readmeContent | Out-File -FilePath "$releaseDir\使用说明.txt" -Encoding UTF8
Write-Host "已创建: 使用说明.txt" -ForegroundColor Green

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "   打包完成！" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "发布包位置: $releaseDir\" -ForegroundColor Green
Write-Host ""
Write-Host "请将整个"$releaseDir"文件夹复制到目标电脑即可使用" -ForegroundColor Yellow
Write-Host "无需安装任何其他软件或依赖" -ForegroundColor Yellow
Write-Host ""
Read-Host "按Enter键退出"
