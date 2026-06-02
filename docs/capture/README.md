# Windsurf Capture Scripts
# 用于捕获 Windsurf IDE 与 server.codeium.com 的 Connect RPC 通信

## 文件说明

| 文件 | 用途 |
|------|------|
| `capture_windsurf_electron.bat` | 一键启动抓包（Electron 强制代理模式） |
| `capture_diagnostic.py` | 诊断工具 — 实时显示是否拦截到 Windsurf 流量 |
| `capture_wireshark.bat` | Wireshark 兜底方案 — 自动启动 Wireshark |
| `capture_wireshark.ps1` | PowerShell 版 Wireshark 方案 — 更完整的脚本 |
| `start_windsurf_proxy.bat` | 启动 Windsurf 走代理（简化版） |
| `setup_proxy.bat` | 配置系统代理（Windows） |
| `stop_proxy.bat` | 关闭系统代理（Windows） |
| `process_capture.py` | mitmproxy 抓包后处理脚本（提取 Windsurf API） |
| `README.md` | 使用说明 |

## 推荐抓包流程

### 第一步：诊断 — 先确认能不能抓到

```batch
:: 终端 1: 启动诊断工具
python docs/capture/capture_diagnostic.py

:: 终端 2: 启动带代理的 Windsurf
docs\capture\capture_windsurf_electron.bat

:: 然后在 Windsurf Cascade 中发一条聊天
```

如果诊断工具显示 `[CHAT!]` 标记，**说明抓包成功**，直接用 `process_capture.py` 分析即可。

### 第二步：如果诊断工具显示 0 flows — 改用 Wireshark 方案

**Windsurf (Electron) 有概率不遵守 `--proxy-server` 参数**，
此时 mitmproxy 完全收不到流量。需要改用 Wireshark。

```powershell
# PowerShell 方式（推荐）
cd d:\tanxuan\project\cursor-account
.\docs\capture\capture_wireshark.ps1
```

或使用批处理：

```batch
docs\capture\capture_wireshark.bat
```

### Wireshark 方案操作步骤

1. 运行脚本 → 自动打开 Wireshark
2. 在 Wireshark 中选网络接口 → 点击开始抓包
3. **在新 PowerShell 窗口**设置 SSLKEYLOGFILE 并启动 Windsurf：

```powershell
$env:SSLKEYLOGFILE = "C:\temp\ssl_key.log"
& "$env:LOCALAPPDATA\Programs\Windsurf\Windsurf.exe"
```

4. 在 Windsurf Cascade 发一条聊天
5. Wireshark 停止 → 保存文件
6. 分析：

```powershell
# 快速提取 Windsurf API 请求
python docs/capture/analyze_pcap.py capture_windsurf_xxx.pcapng

# 提取 Protobuf 帧（十六进制）
python docs/capture/extract_connect_rpc_frames.py capture_windsurf_xxx.pcapng
```

### Wireshark 过滤器

```
# 只看 Windsurf API 流量
server.codeium.com

# 按 IP 段过滤（Codeium 服务器）
ip.addr == 34.82.0.0/16 or ip.addr == 104.198.0.0/16

# 排除遥测噪音
server.codeium.com and not unleash.codeium.com and not telemetry

# 只看 AI 聊天请求（HTTP/2）
http2 and frame contains "GetStreamingExternalChat"
```

## 重要：Electron 抓包说明

### 为什么 mitmproxy 可能失效？

Windsurf 基于 Electron/Chromium 框架，**默认不走系统代理**。
`--proxy-server` 参数对 HTTP/2 流量的支持不稳定，部分版本会绕过代理直连。

**症状**：诊断工具显示 total_flows=0，但 Windows 系统代理已配置。

### 解决方案

| 方案 | 可靠性 | 复杂度 | 推荐场景 |
|------|--------|--------|----------|
| mitmproxy + 诊断工具 | ⚠️ 不稳定 | 低 | 先尝试 |
| Wireshark + SSLKEYLOGFILE | ✅ 稳定 | 中 | mitmproxy 失效时使用 |

### 验证代理是否生效

启动带代理的 Windsurf 后，可以在 mitmdump 窗口观察是否有 `server.codeium.com` 的流量出现。

## 注意事项

1. **仅捕获 Windsurf 流量**：推荐使用 Wireshark 的域名过滤器
2. **SSLKEYLOGFILE 含密钥**：抓包完成后删除 `C:\temp\ssl_key.log`
3. **清理敏感数据**：分析后删除抓包文件
4. **CA 证书必须安装**：否则无法解密 HTTPS 流量
