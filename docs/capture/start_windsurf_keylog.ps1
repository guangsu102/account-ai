# Windsurf TLS Keylog 启动脚本
# 必须在 Windsurf 启动前设置好 Wireshark 的 keylog 路径！
#
# 使用方法：
# 1. 先在 Wireshark 里设置好 (Pre)-Master-Secret log filename:
#    Edit → Preferences → Protocols → TLS → (Pre)-Master-Secret log filename:
#    C:\Users\中科\AppData\Local\Temp\windsurf_tls_keys.log
# 2. 保存 Wireshark 配置
# 3. 运行本脚本

$KEYLOG = "C:\Users\中科\AppData\Local\Temp\windsurf_tls_keys.log"
$WINDSURF_PATH = "$env:LOCALAPPDATA\Programs\Windsurf\Windsurf.exe"

Write-Host "=== Windsurf TLS Keylog Launcher ===" -ForegroundColor Cyan
Write-Host ""
Write-Host "[1] 检查 Wireshark keylog 配置..."

if (-not (Test-Path $KEYLOG)) {
    Write-Host "  [ERROR] keylog 文件不存在，请先在 Wireshark 里配置" -ForegroundColor Red
    Write-Host "  路径: $KEYLOG" -ForegroundColor Yellow
    exit 1
}

$keylogSize = (Get-Item $KEYLOG).Length
Write-Host "  keylog 当前大小: $keylogSize bytes"

Write-Host ""
Write-Host "[2] 检查 Windsurf 是否正在运行..."
$windsurf = Get-Process -Name "Windsurf" -ErrorAction SilentlyContinue
if ($windsurf) {
    Write-Host "  Windsurf 正在运行，先关闭它..." -ForegroundColor Yellow
    Stop-Process -Name "Windsurf" -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
}

Write-Host ""
Write-Host "[3] 清空 keylog 文件..."
Set-Content -Path $KEYLOG -Value "" -NoNewline
Write-Host "  keylog 已清空"

Write-Host ""
Write-Host "[4] 设置环境变量并启动 Windsurf..."
Write-Host "  SSLKEYLOGFILE = $KEYLOG" -ForegroundColor Gray
Write-Host "  NODE_OPTIONS  = --tls-keylog=$KEYLOG" -ForegroundColor Gray

# 方式1: 通过 PowerShell 启动，子进程继承环境变量
$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = $WINDSURF_PATH
$psi.UseShellExecute = $false
$psi.EnvironmentVariables["SSLKEYLOGFILE"] = $KEYLOG
$psi.EnvironmentVariables["NODE_OPTIONS"] = "--tls-keylog=$KEYLOG --tls-min-v1.3 --tls-max-v1.3"
$psi.EnvironmentVariables["ELECTRON_OZONE_PLATFORM_HINT"] = "auto"

$process = [System.Diagnostics.Process]::Start($psi)

Write-Host ""
Write-Host "[5] 等待 Windsurf 启动..." -ForegroundColor Cyan
Start-Sleep -Seconds 3

# 检查 keylog 是否有数据写入
Write-Host ""
Write-Host "[6] 检查 keylog 是否写入..."
Start-Sleep -Seconds 2
if ((Test-Path $KEYLOG) -and (Get-Item $KEYLOG).Length -gt 0) {
    $newSize = (Get-Item $KEYLOG).Length
    Write-Host "  [SUCCESS] keylog 已写入 $newSize bytes" -ForegroundColor Green
    Write-Host "  keylog 有数据后，保持 Windsurf 运行，打开 Wireshark 开始抓包！" -ForegroundColor Green
    Write-Host ""
    Write-Host "  执行顺序：" -ForegroundColor White
    Write-Host "    [OK] 步骤1: Wireshark keylog 路径已配置" -ForegroundColor Gray
    Write-Host "    [OK] 步骤2: Windsurf 已启动，keylog 已写入" -ForegroundColor Gray
    Write-Host "    [>>>] 步骤3: 现在打开 Wireshark 开始抓包 <<<<" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "    过滤器: ip.addr == 34.49.14.144" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "Windsurf PID: $($process.Id)" -ForegroundColor Gray
} else {
    Write-Host "  [WARNING] keylog 仍然为空，TLS keylog 可能未被 Windsurf 支持" -ForegroundColor Yellow
    Write-Host "  尝试备用方案..." -ForegroundColor Cyan

    # 备用：尝试 --enable-features=SSLKeyLogging
    Stop-Process -Name "Windsurf" -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1

    $psi2 = New-Object System.Diagnostics.ProcessStartInfo
    $psi2.FileName = $WINDSURF_PATH
    $psi2.UseShellExecute = $false
    $psi2.EnvironmentVariables["SSLKEYLOGFILE"] = $KEYLOG
    $psi2.Arguments = @(
        "--ssl-version-min=tls1.3",
        "--ssl-version-max=tls1.3",
        "--ignore-certificate-errors",
        "--ignore-ssl-errors"
    ) -join " "

    $process2 = [System.Diagnostics.Process]::Start($psi2)
    Start-Sleep -Seconds 3

    if ((Get-Item $KEYLOG).Length -gt 0) {
        Write-Host "  [SUCCESS] 备用方案生效！" -ForegroundColor Green
    } else {
        Write-Host "  [ERROR] SSLKEYLOGFILE 方案在 Windsurf 上不生效" -ForegroundColor Red
        Write-Host "  可能原因: Windsurf 使用了自定义 TLS 库或证书固定" -ForegroundColor Red
    }
}
