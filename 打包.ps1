# 设置UTF-8编码
$OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Write-Host "正在创建数据传送软件打包文件..."

# 创建临时打包目录
$tempDir = "打包临时目录"
if (Test-Path $tempDir) {
    Remove-Item -Path $tempDir -Recurse -Force
}
New-Item -Path $tempDir -ItemType Directory | Out-Null

# 复制必需文件
$requiredFiles = @(
    "数据传送软件 (带多选和Cron定时).py",
    "requirements.txt",
    "启动程序.bat",
    "安装说明.md",
    "data_transfer.db"
)

foreach ($file in $requiredFiles) {
    if (Test-Path $file) {
        Copy-Item -Path $file -Destination $tempDir -Force
        Write-Host "已复制: $file"
    } else {
        Write-Host "文件不存在: $file"
    }
}

# 复制可选文件
if (Test-Path "config_templates") {
    Copy-Item -Path "config_templates" -Destination "$tempDir\config_templates" -Recurse -Force
    Write-Host "已复制: config_templates"
}

if (Test-Path "智充自动copy任务.json") {
    Copy-Item -Path "智充自动copy任务.json" -Destination $tempDir -Force
    Write-Host "已复制: 智充自动copy任务.json"
}

if (Test-Path "领充自动copy.json") {
    Copy-Item -Path "领充自动copy.json" -Destination $tempDir -Force
    Write-Host "已复制: 领充自动copy.json"
}

# 创建ZIP压缩包
$dateString = Get-Date -Format "yyyyMMdd"
$zipFileName = "数据传送软件_打包_$dateString.zip"
Compress-Archive -Path "$tempDir\*" -DestinationPath $zipFileName -Force
Write-Host "已创建压缩包: $zipFileName"

# 清理临时文件
Remove-Item -Path $tempDir -Recurse -Force
Write-Host "已清理临时目录"

Write-Host ""
Write-Host "打包完成！"
Write-Host "生成的压缩包：$zipFileName"
Write-Host ""
Write-Host "请将此压缩包复制到其他PC，然后按照安装说明.md进行操作。"