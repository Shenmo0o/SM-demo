$OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'

function Ensure-Dir([string]$p) {
  if (-not (Test-Path -LiteralPath $p)) { New-Item -ItemType Directory -Path $p | Out-Null }
}

function Clean-Dir([string]$p) {
  if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force -ErrorAction SilentlyContinue }
}

Write-Host '========================================' -ForegroundColor Cyan
Write-Host ' 数据传送软件 - 通用打包（32位 + 64位）' -ForegroundColor Cyan
Write-Host ' 输出：发布包_通用_YYYYMMDD（含 x86/x64 + 自动识别启动脚本）' -ForegroundColor Cyan
Write-Host '========================================' -ForegroundColor Cyan
Write-Host ''

$proj = (Resolve-Path '.').Path
$date = (Get-Date -Format 'yyyyMMdd')

$mainPy = Join-Path $proj '数据传送软件 (带多选和Cron定时).py'
$spec64 = Join-Path $proj 'build_exe.spec'
$spec32 = Join-Path $proj 'build_exe_32_onedir.spec'

foreach ($p in @($mainPy, $spec64, $spec32)) {
  if (-not (Test-Path -LiteralPath $p)) { throw ('缺少必要文件: ' + $p) }
}

# 短路径工作目录（避免中文路径/长路径导致 PyInstaller 不稳定）
$workRoot = 'C:\build_datatransfer_universal'
$work32 = Join-Path $workRoot 'x86'
$work64 = Join-Path $workRoot 'x64'
Clean-Dir $workRoot
Ensure-Dir $work32
Ensure-Dir $work64

Write-Host '[1/4] 复制源文件到短路径工作目录...' -ForegroundColor Yellow
Copy-Item -LiteralPath $mainPy -Destination $work32 -Force
Copy-Item -LiteralPath $spec32 -Destination (Join-Path $work32 'build_exe.spec') -Force
Copy-Item -LiteralPath $mainPy -Destination $work64 -Force
Copy-Item -LiteralPath $spec64 -Destination (Join-Path $work64 'build_exe.spec') -Force
Write-Host 'OK' -ForegroundColor Green
Write-Host ''

Write-Host '[2/4] 打包 32 位（onedir 目录版）...' -ForegroundColor Yellow
Push-Location $work32
$env:PYINSTALLER_BUILD = '1'
py -3.7-32 -m PyInstaller --clean build_exe.spec --noconfirm
if ($LASTEXITCODE -ne 0) { throw ('32位打包失败，exit=' + $LASTEXITCODE) }
Pop-Location
Write-Host 'OK' -ForegroundColor Green
Write-Host ''

Write-Host '[3/4] 打包 64 位（onefile 单文件版）...' -ForegroundColor Yellow
Push-Location $work64
$env:PYINSTALLER_BUILD = '1'
py -3.7-64 -m PyInstaller --clean build_exe.spec --noconfirm
if ($LASTEXITCODE -ne 0) { throw ('64位打包失败，exit=' + $LASTEXITCODE) }
Pop-Location
Write-Host 'OK' -ForegroundColor Green
Write-Host ''

Write-Host '[4/4] 组装通用发布包...' -ForegroundColor Yellow
$release = Join-Path $proj ('发布包_通用_' + $date)
Clean-Dir $release
Ensure-Dir $release
Ensure-Dir (Join-Path $release 'x86')
Ensure-Dir (Join-Path $release 'x64')

# 32 位产物：dist\数据传送软件\*
$src32Dist = Join-Path $work32 'dist\数据传送软件'
if (-not (Test-Path -LiteralPath $src32Dist)) { throw ('32位产物缺失: ' + $src32Dist) }
Copy-Item -LiteralPath (Join-Path $src32Dist '*') -Destination (Join-Path $release 'x86') -Recurse -Force

# 64 位产物：dist\数据传送软件.exe（可能被杀软重命名）
$src64Exe = Join-Path $work64 'dist\数据传送软件.exe'
$src64ExeAlt = Join-Path $work64 'dist\数据传送软件.exe.notanexecutable'
if (Test-Path -LiteralPath $src64ExeAlt) {
  Rename-Item -LiteralPath $src64ExeAlt -NewName '数据传送软件.exe' -Force
}
if (-not (Test-Path -LiteralPath $src64Exe)) { throw ('64位 EXE 缺失: ' + $src64Exe) }
Copy-Item -LiteralPath $src64Exe -Destination (Join-Path $release 'x64') -Force

# 启动器与工具
$launcher = Join-Path $proj '启动程序_自动识别.bat'
if (Test-Path -LiteralPath $launcher) { Copy-Item -LiteralPath $launcher -Destination $release -Force }
$u1 = Join-Path $proj 'updater.py'
if (Test-Path -LiteralPath $u1) { Copy-Item -LiteralPath $u1 -Destination $release -Force }
$u2 = Join-Path $proj 'make_update_manifest.py'
if (Test-Path -LiteralPath $u2) { Copy-Item -LiteralPath $u2 -Destination $release -Force }

$packTime = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
$readme = @'
数据传送软件 - 通用发布包（32位 + 64位）

目录说明：
- x86 : 32 位版本（兼容 32 位系统；也可在 64 位系统运行）
- x64 : 64 位版本（仅 64 位系统可运行）

推荐启动方式：
- 双击 启动程序_自动识别.bat

日志说明：
- watchdog.log：仅在看门狗模式/重启相关时生成
- data_transfer_app.log：默认关闭（需在 设置-其它设置 勾选后才会写入）

打包时间：__PACK_TIME__
'@
$readme = $readme -replace '__PACK_TIME__', $packTime
$readme | Out-File -FilePath (Join-Path $release '使用说明.txt') -Encoding UTF8

Write-Host 'OK' -ForegroundColor Green
Write-Host ''
Write-Host '发布包已生成：' -ForegroundColor Green
Write-Host ('  ' + $release) -ForegroundColor Green
Write-Host ''

