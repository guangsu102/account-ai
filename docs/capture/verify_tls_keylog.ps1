# Windsurf TLS Keylog 双开验证脚本
# 目标: 检查 keylog 中是否包含 server.self-serve.windsurf.com (34.49.14.144) 的 TLS 1.3 条目

$ErrorActionPreference = "Stop"

$KEYLOG_FILE = "$env:TEMP\windsurf_tls_keys.log"
$TARGET_IP = "34.49.14.144"
$TARGET_HOST = "server.self-serve.windsurf.com"

# 清理旧 keylog
if (Test-Path $KEYLOG_FILE) {
    Remove-Item $KEYLOG_FILE -Force
}

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "Windsurf TLS Keylog 验证脚本" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "[1/4] 环境变量检查" -ForegroundColor Yellow
Write-Host "  KEYLOG_FILE : $KEYLOG_FILE"
Write-Host "  TARGET_IP   : $TARGET_IP"
Write-Host "  TARGET_HOST : $TARGET_HOST"
Write-Host ""

# 检查 Windsurf 路径
$windsurfPaths = @(
    "$env:LOCALAPPDATA\Programs\Windsurf\Windsurf.exe",
    "$env:LOCALAPPDATA\Windsurf\Windsurf.exe"
)

$windsurfPath = $null
foreach ($p in $windsurfPaths) {
    if (Test-Path $p) {
        $windsurfPath = $p
        break
    }
}

if (-not $windsurfPath) {
    Write-Host "[ERROR] Windsurf 未找到，尝试路径:" -ForegroundColor Red
    foreach ($p in $windsurfPaths) {
        Write-Host "  $p" -ForegroundColor Red
    }
    exit 1
}

Write-Host "[2/4] Windsurf 路径确认: $windsurfPath" -ForegroundColor Green

# 删除旧的 keylog 文件（如果存在）
if (Test-Path $KEYLOG_FILE) {
    Write-Host "[3/4] 删除旧 keylog 文件..." -ForegroundColor Yellow
    Remove-Item $KEYLOG_FILE -Force
}

Write-Host ""
Write-Host "[3/4] 启动带双 keylog 的 Windsurf..." -ForegroundColor Yellow
Write-Host ""
Write-Host "  NODE_OPTIONS = --tls-keylog=$KEYLOG_FILE" -ForegroundColor White
Write-Host "  SSLKEYLOGFILE = $KEYLOG_FILE" -ForegroundColor White
Write-Host ""
Write-Host "  按 Ctrl+C 停止 Windsurf 并检查 keylog" -ForegroundColor Magenta
Write-Host ""

# 设置环境变量并启动 Windsurf
$env:NODE_OPTIONS = "--tls-keylog=$KEYLOG_FILE"
$env:SSLKEYLOGFILE = $KEYLOG_FILE

$proc = Start-Process -FilePath $windsurfPath -PassThru -WindowStyle Normal

Write-Host "[Windsurf PID: $($proc.Id)] 已启动，等待 keylog 文件生成..." -ForegroundColor Cyan
Write-Host ""

# 等待 keylog 文件出现
$timeout = 30
$elapsed = 0
$interval = 2

while ($elapsed -lt $timeout) {
    Start-Sleep -Seconds $interval
    $elapsed += $interval

    if (Test-Path $KEYLOG_FILE) {
        $size = (Get-Item $KEYLOG_FILE).Length
        Write-Host "  [$elapsed s] keylog 文件存在, 大小: $size bytes" -ForegroundColor Green

        # 实时显示 keylog 内容（尾部追加）
        Get-Content $KEYLOG_FILE -Tail 5 | ForEach-Object {
            Write-Host "    $_" -ForegroundColor DarkGray
        }
    } else {
        Write-Host "  [$elapsed s] 等待 keylog 文件..." -ForegroundColor DarkYellow
    }
}

Write-Host ""
Write-Host "[4/4] 分析 keylog 内容..." -ForegroundColor Yellow
Write-Host ""

if (-not (Test-Path $KEYLOG_FILE)) {
    Write-Host "[RESULT] keylog 文件未生成，可能 Windsurf 未产生任何 keylog" -ForegroundColor Red
    Write-Host ""
    Write-Host "可能原因:" -ForegroundColor Yellow
    Write-Host "  1. Electron 主进程未使用 Node.js TLS (走了 Chromium net)" -ForegroundColor White
    Write-Host "  2. Windsurf 对 34.49.14.144 使用 TLS 1.2 (ECDHE)" -ForegroundColor White
    Write-Host "  3. SSLKEYLOGFILE 在 Windows 上不生效 (需要 NSS 支持)" -ForegroundColor White
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    exit 1
}

Write-Host "--- keylog 完整内容 ---" -ForegroundColor Cyan
Get-Content $KEYLOG_FILE | ForEach-Object {
    Write-Host $_ -ForegroundColor White
}
Write-Host ""

# 检查目标 IP/域名
Write-Host "--- 筛选目标相关条目 ---" -ForegroundColor Cyan
$matches = Get-Content $KEYLOG_FILE | Where-Object {
    $_ -match $TARGET_IP -or $_ -match $TARGET_HOST -or $_ -match "CLIENT_TRAFFIC_SECRET"
}

if ($matches) {
    Write-Host "[SUCCESS] 找到 $($matches.Count) 条目标相关 keylog!" -ForegroundColor Green
    $matches | ForEach-Object {
        Write-Host $_ -ForegroundColor Green
    }
} else {
    Write-Host "[FAILED] keylog 中无目标 IP ($TARGET_IP) 的条目" -ForegroundColor Red
}

Write-Host ""
Write-Host "--- keylog 条目类型统计 ---" -ForegroundColor Cyan
$allLines = Get-Content $KEYLOG_FILE
$types = @{}
foreach ($line in $allLines) {
    if ($line -match "^(\S+)") {
        $type = $Matches[1]
        if (-not $types.ContainsKey($type)) { $types[$type] = 0 }
        $types[$type]++
    }
}
$types.GetEnumerator() | Sort-Object Value -Descending | ForEach-Object {
    Write-Host "  $($_.Key): $($_.Value) 条" -ForegroundColor White
}

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "Windsurf 仍在运行中 (PID: $($proc.Id))" -ForegroundColor Magenta
Write-Host "请在 Windsurf 中发送一条 AI 聊天消息，然后按 Enter 重新检查 keylog..." -ForegroundColor Magenta
Write-Host "(或按 Ctrl+C 退出)" -ForegroundColor Magenta
Write-Host "========================================" -ForegroundColor Cyan

try {
    Read-Host "按 Enter 重新检查 keylog..."
} catch {}

Write-Host ""
Write-Host "--- 重新检查 keylog ---" -ForegroundColor Cyan

if (Test-Path $KEYLOG_FILE) {
    Write-Host "keylog 当前大小: $((Get-Item $KEYLOG_FILE).Length) bytes" -ForegroundColor White

    # 再次检查目标条目
    $newMatches = Get-Content $KEYLOG_FILE | Where-Object {
        $_ -match $TARGET_IP -or $_ -match $TARGET_HOST -or $_ -match "CLIENT_TRAFFIC_SECRET"
    }

    if ($newMatches) {
        Write-Host "[SUCCESS] 找到 $($newMatches.Count) 条目标相关 keylog!" -ForegroundColor Green
        $newMatches | ForEach-Object {
            Write-Host $_ -ForegroundColor Green
        }
    } else {
        Write-Host "[RESULT] keylog 中仍无目标 IP ($TARGET_IP) 的条目" -ForegroundColor Red
        Write-Host ""
        Write-Host "结论: Windsurf 对 server.self-serve.windsurf.com 使用 TLS 1.2 (ECDHE)，" -ForegroundColor Red
        Write-Host "      不产生 TLS 1.3 keylog，无法通过 SSLKEYLOGFILE 解密" -ForegroundColor Red
    }
}

Write-Host ""
Write-Host "关闭 Windsurf..." -ForegroundColor Yellow
Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue

Write-Host ""
Write-Host "验证完成，keylog 文件保留在: $KEYLOG_FILE" -ForegroundColor Cyan
