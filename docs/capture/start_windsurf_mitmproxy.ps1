# Windsurf mitmproxy 抓包脚本
#
# 使用方法：
# 1. 第一次运行时，脚本会自动安装 mitmproxy CA 证书到系统信任存储
# 2. 脚本会自动启动 mitmproxy 代理
# 3. 然后启动 Windsurf，所有 HTTPS 流量都会被解密
#
# 注意：需要管理员权限运行

param(
    [int]$ProxyPort = 8080,
    [switch]$ReinstallCert  # 重新安装证书
)

$MITM_CERT = "$env:USERPROFILE\.mitmproxy\mitmproxy-ca-cert.cer"
$MITM_PEM = "$env:USERPROFILE\.mitmproxy\mitmproxy-ca-cert.pem"
$MITM_CERTS_DIR = "$env:USERPROFILE\.mitmproxy"
$WINDSURF_PATH = "$env:LOCALAPPDATA\Programs\Windsurf\Windsurf.exe"

Write-Host "=== Windsurf mitmproxy 抓包脚本 ===" -ForegroundColor Cyan
Write-Host ""

# 清理之前的 mitmproxy 进程
Write-Host "[0] 清理旧进程..." -ForegroundColor Gray
Get-Process mitmdump -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Get-Process mitmweb -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Stop-Process -Name "Windsurf" -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1

# 1. 检查并安装 mitmproxy CA 证书
Write-Host ""
Write-Host "[1] 检查 mitmproxy CA 证书..." -ForegroundColor Cyan

$certInstalled = $false
try {
    $cert = Get-ChildItem -Path Cert:\CurrentUser\Root | Where-Object { $_.Subject -like "*mitmproxy*" }
    if ($cert) {
        Write-Host "  [OK] CA 证书已安装" -ForegroundColor Green
        $certInstalled = $true
    }
} catch {}

if (-not $certInstalled -or $ReinstallCert) {
    Write-Host "  启动 mitmproxy 生成证书..." -ForegroundColor Gray

    # 启动 mitmproxy 生成证书（短暂运行）
    $mitmProc = Start-Process -FilePath "mitmdump" -ArgumentList "-p", $ProxyPort -WindowStyle Hidden -PassThru
    Start-Sleep -Seconds 3

    if (-not $mitmProc.HasExited) {
        Stop-Process -Id $mitmProc.Id -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 1

    # 检查证书是否生成
    if (-not (Test-Path $MITM_CERT)) {
        Write-Host "  [ERROR] mitmproxy 证书生成失败" -ForegroundColor Red
        Write-Host "  请确保已安装 mitmproxy: pip install mitmproxy" -ForegroundColor Yellow
        exit 1
    }

    Write-Host "  安装 CA 证书到系统信任存储..." -ForegroundColor Yellow

    try {
        # 安装证书到 CurrentUser Root
        $certBytes = [System.IO.File]::ReadAllBytes($MITM_CERT)
        $cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2(,$certBytes)
        $store = New-Object System.Security.Cryptography.X509Certificates.X509Store([System.Security.Cryptography.X509Certificates.StoreName]::Root, [System.Security.Cryptography.X509Certificates.StoreLocation]::CurrentUser)
        $store.Open([System.Security.Cryptography.X509Certificates.OpenFlags]::ReadWrite)
        $store.Add($cert)
        $store.Close()
        Write-Host "  [OK] CA 证书已安装到 CurrentUser\Root" -ForegroundColor Green
    } catch {
        Write-Host "  [WARN] 自动安装失败，请手动运行（管理员权限）:" -ForegroundColor Yellow
        Write-Host "  certutil -addstore root `"$MITM_CERT`"" -ForegroundColor White
    }
}

# 2. 启动 mitmproxy（带 SSL 不安全模式）
Write-Host ""
Write-Host "[2] 启动 mitmproxy 代理 (端口 $ProxyPort)..." -ForegroundColor Cyan

# 先检查端口是否被占用
$portInUse = Get-NetTCPConnection -LocalPort $ProxyPort -ErrorAction SilentlyContinue
if ($portInUse) {
    Write-Host "  [WARN] 端口 $ProxyPort 已被占用，尝试关闭..." -ForegroundColor Yellow
    $portInUse.OwningProcess | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 1
}

# 启动 mitmproxy
$mitmProcess = Start-Process -FilePath "mitmdump" -ArgumentList "-p", $ProxyPort, "--ssl-insecure" -WindowStyle Hidden -PassThru

Start-Sleep -Seconds 3

if ($mitmProcess.HasExited) {
    Write-Host "  [ERROR] mitmproxy 启动失败" -ForegroundColor Red
    exit 1
}

Write-Host "  [OK] mitmproxy 已启动 (PID: $($mitmProcess.Id))" -ForegroundColor Green

# 3. 修改 Windsurf 配置：禁用 SSL 严格验证
Write-Host ""
Write-Host "[3] 配置 Windsurf (禁用 SSL 严格验证)..." -ForegroundColor Cyan

$preferencesPath = "$env:APPDATA\Windsurf\User\settings.json"
$preferencesDir = Split-Path $preferencesPath -Parent

if (-not (Test-Path $preferencesDir)) {
    New-Item -ItemType Directory -Path $preferencesDir -Force | Out-Null
}

# 读取现有配置
$preferences = @{}
if (Test-Path $preferencesPath) {
    try {
        $preferences = Get-Content $preferencesPath -Raw | ConvertFrom-Json -AsHashtable
    } catch {}
}

# 添加代理配置
$preferences["http.proxy"] = "http://127.0.0.1:$ProxyPort"
$preferences["http.proxyStrictSSL"] = $false
$preferences["http.systemCertificates"] = $false

# 保存配置
$preferences | ConvertTo-Json -Depth 10 | Set-Content $preferencesPath -Encoding UTF8
Write-Host "  [OK] 已配置代理和禁用 SSL 验证" -ForegroundColor Green

# 4. 启动 Windsurf
Write-Host ""
Write-Host "[4] 启动 Windsurf..." -ForegroundColor Cyan

$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = $WINDSURF_PATH
$psi.UseShellExecute = $false
$psi.EnvironmentVariables["HTTP_PROXY"] = "http://127.0.0.1:$ProxyPort"
$psi.EnvironmentVariables["HTTPS_PROXY"] = "http://127.0.0.1:$ProxyPort"
$psi.EnvironmentVariables["http_proxy"] = "http://127.0.0.1:$ProxyPort"
$psi.EnvironmentVariables["https_proxy"] = "http://127.0.0.1:$ProxyPort"

$windsurfProcess = [System.Diagnostics.Process]::Start($psi)
Write-Host "  [OK] Windsurf 已启动 (PID: $($windsurfProcess.Id))" -ForegroundColor Green

# 5. 提示信息
Write-Host ""
Write-Host "=== 抓包进行中 ===" -ForegroundColor Green
Write-Host "  代理: http://127.0.0.1:$ProxyPort" -ForegroundColor White
Write-Host "  mitmproxy Web UI: http://127.0.0.1:8081" -ForegroundColor White
Write-Host ""
Write-Host "  1. 在 Windsurf 里发送 AI 聊天消息" -ForegroundColor Gray
Write-Host "  2. 打开浏览器访问 http://127.0.0.1:8081 查看抓包结果" -ForegroundColor Gray
Write-Host ""
Write-Host "按 Ctrl+C 停止" -ForegroundColor Yellow

# 启动 Web UI
Start-Process "http://127.0.0.1:8081"

# 等待
try {
    while ($true) {
        Start-Sleep -Seconds 1
        if ($mitmProcess.HasExited) {
            Write-Host ""
            Write-Host "[ERROR] mitmproxy 意外退出" -ForegroundColor Red
            break
        }
    }
} finally {
    Write-Host ""
    Write-Host "正在停止..." -ForegroundColor Yellow

    if (-not $windsurfProcess.HasExited) {
        Stop-Process -Name "Windsurf" -Force -ErrorAction SilentlyContinue
    }

    if (-not $mitmProcess.HasExited) {
        Stop-Process -Id $mitmProcess.Id -Force -ErrorAction SilentlyContinue
    }

    Write-Host "已停止" -ForegroundColor Green
}
