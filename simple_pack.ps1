# Simple packaging script for data transfer software
# This script creates a ZIP file with essential files only

Write-Host "Creating data transfer software package..." -ForegroundColor Green

# Create temporary directory
$tempDir = "temp_pack"
if (Test-Path $tempDir) {
    Remove-Item -Path $tempDir -Recurse -Force
}
New-Item -Path $tempDir -ItemType Directory | Out-Null

# Copy essential files
$filesToCopy = @(
    "数据传送软件 (带多选和Cron定时).py",
    "启动程序.bat",
    "data_transfer.db"
)

foreach ($file in $filesToCopy) {
    if (Test-Path $file) {
        Copy-Item -Path $file -Destination $tempDir -Force
        Write-Host "Copied: $file" -ForegroundColor Cyan
    } else {
        Write-Host "File not found: $file" -ForegroundColor Yellow
    }
}

# Create ZIP file
$zipName = "DataTransferSoftware.zip"
if (Test-Path $zipName) {
    Remove-Item -Path $zipName -Force
}
Compress-Archive -Path "$tempDir\*" -DestinationPath $zipName -Force

# Clean up
Remove-Item -Path $tempDir -Recurse -Force

Write-Host ""
Write-Host "Packaging completed!" -ForegroundColor Green
Write-Host "Generated ZIP: $zipName" -ForegroundColor Green
Write-Host ""
Write-Host "Copy this ZIP to other PCs and run 启动程序.bat to use." -ForegroundColor Yellow
