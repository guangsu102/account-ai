# Windsurf Wireshark 抓包完全指南

> 基于 Wireshark + SSLKEYLOGFILE 方案，系统级捕获 Windsurf IDE 与 `server.codeium.com` 的所有加密流量。

**文档状态**: Phase 6 抓包分析  
**更新日期**: 2026-04-21

---

## 一、方案对比

| 方案 | 工具 | 优点 | 缺点 | 推荐度 |
|------|------|------|------|--------|
| **Wireshark + SSLKEYLOGFILE** | Wireshark | 能解密所有 HTTPS/HTTP2 流量，协议分析最完整 | 需要配置 SSLKEYLOGFILE | ⭐⭐⭐⭐⭐ |
| mitmproxy 强制代理 | mitmdump | 可实时查看，自动解析 JSON | Electron 默认不走代理，需额外参数 | ⭐⭐⭐ |
| netsh trace | Windows 内置 | 系统级捕获，无需安装工具 | ETL 格式需转换，解析复杂 | ⭐⭐ |

**推荐使用 Wireshark + SSLKEYLOGFILE 方案**，可以解密 HTTP/2 + Connect RPC 的完整二进制流量。

---

## 二、前置准备

### 2.1 安装 Wireshark

下载地址: https://www.wireshark.org/download.html

推荐版本: Wireshark 4.x (支持 HTTP/2 和 TLS 1.3 解密)

### 2.2 安装 Python 依赖

```powershell
pip install scapy colorama
```

### 2.3 创建临时目录

```powershell
if (-not (Test-Path C:\temp)) { New-Item -ItemType Directory -Path C:\temp }
```

---

## 三、Wireshark + SSLKEYLOGFILE 抓包流程

### Step 1: 配置 SSLKEYLOGFILE 环境变量

SSLKEYLOGFILE 让浏览器/应用在创建 TLS 连接时，将 (Pre)-Master-Secret 写入文件，Wireshark 可用此文件解密 HTTPS 流量。

**PowerShell (当前会话)**:

```powershell
$env:SSLKEYLOGFILE = "C:\temp\ssl_key.log"
```

**永久设置 (系统级)**:

```powershell
# 管理员权限
[System.Environment]::SetEnvironmentVariable(
    "SSLKEYLOGFILE",
    "C:\temp\ssl_key.log",
    [System.EnvironmentVariableTarget]::User
)
```

### Step 2: 在 Wireshark 中配置 TLS 解密

1. 打开 Wireshark
2. 点击 **Edit → Preferences**
3. 左侧选择 **Protocols → TLS**
4. 勾选 **(Pre)-Master-Secret log filename**
5. 浏览选择 `C:\temp\ssl_key.log`
6. 点击 **OK** 保存

```
Edit → Preferences → Protocols → TLS
  └─ (Pre)-Master-Secret log filename: C:\temp\ssl_key.log
```

### Step 3: 配置捕获接口

1. Wireshark 主界面点击 **Capture → Options**
2. 选择你的网络接口（Wi-Fi 或以太网）
3. 双击接口，勾选 **Capture on all interfaces** 或仅选网络接口
4. 点击 **Start** 开始捕获

### Step 4: 启动带 SSLKEYLOGFILE 的 Windsurf

在配置好 SSLKEYLOGFILE 的 PowerShell 窗口中启动:

```powershell
$env:SSLKEYLOGFILE = "C:\temp\ssl_key.log"

# Windsurf 路径（自动检测）
$windsurfPath = "$env:LOCALAPPDATA\Programs\Windsurf\Windsurf.exe"

# 如果上面路径不存在，尝试其他路径
if (-not (Test-Path $windsurfPath)) {
    $windsurfPath = "$env:LOCALAPPDATA\Windsurf\Windsurf.exe"
}

& $windsurfPath
```

### Step 5: 在 Cascade 中发起聊天

1. 打开 Windsurf IDE
2. 打开 Cascade (AI 助手) 面板
3. 发送一条测试消息，例如: `你好，请用中文回复`
4. 等待 AI 生成响应（可能需要几秒）

### Step 6: 停止捕获并保存

1. Wireshark 点击 **Stop** (红色方块按钮)
2. **File → Save As** 保存为 `windsurf_capture.pcapng`
3. 建议保存路径: `docs/capture/windsurf_capture_YYYYMMDD_HHMMSS.pcapng`

---

## 四、Wireshark 过滤器

### 4.1 关键过滤器

```
# 过滤 server.codeium.com 相关流量
ip.addr == 34.82.0.0/16 or ip.addr == 104.198.0.0/16

# 或使用域名过滤（需要 DNS 解析后才有）
server.codeium.com

# 过滤所有 HTTPS 流量到 Codeium
tls.handshake.type == 1 && ssl.handshake.extensions_server_name contains "codeium"

# 过滤 HTTP/2 流量
http2

# 过滤 Connect RPC 请求
http2.header.value contains "GetStreamingExternalChatCompletions"
http2.header.value contains "GetChatMessage"

# 组合过滤：HTTP/2 + codeium
(http2) && (ip.addr contains 34.82 or ip.addr contains 104.198)
```

### 4.2 在 Wireshark 中定位 API 流量

1. **Statistics → HTTP2**: 查看所有 HTTP/2 流
2. **Statistics → Conversations**: 查看所有会话（按 IP/端口）
3. 右键流量 → **Follow → HTTP/2 Stream**: 查看完整请求/响应流

---

## 五、分析 Connect RPC 流量

### 5.1 Connect RPC 帧结构

Windsurf 使用 Connect RPC over HTTP/2，帧格式：

```
HTTP/2 Data Frame:
  [flags(1B)][length(4B BE)][gzip压缩的protobuf数据]

flags:
  0x00 - 无压缩
  0x01 - gzip 压缩
  0x02 - 流结束

length: 大端序 4 字节
```

### 5.2 在 Wireshark 中手动解析

1. 找到目标 HTTP/2 流 (server.codeium.com)
2. 右键 → **Follow → HTTP/2 Stream**
3. 查看 Data 帧的 payload
4. 前 5 字节是 Connect RPC 帧头
5. 剩余部分是 gzip 压缩的 protobuf

### 5.3 使用 Python 脚本深度分析

```powershell
# 安装依赖
pip install scapy colorama

# 运行分析脚本
python docs/capture/analyze_pcap_deep.py docs/capture/windsurf_capture.pcapng

# 或使用 process_pcap.py 生成完整报告
python docs/capture/process_pcap.py docs/capture/windsurf_capture.pcapng --output capture_report.json
```

---

## 六、Wireshark + HTTP2 深度分析

### 6.1 启用 HTTP/2 解析

Wireshark 默认可能不完全解析 HTTP/2，需要确认：

1. **Edit → Preferences → Protocols → HTTP2**
2. 确保 "Try to decode HTTP/2 data frames" 勾选
3. 确保 "Enable HTTP/2 reassembly" 勾选

### 6.2 HPACK 解码

Wireshark 会自动 HPACK 解码 HTTP/2 请求头。需要关注的头：

```
:method: POST
:scheme: https
:path: /exa.api_server_pb.ApiServerService/GetStreamingExternalChatCompletions
:authority: server.codeium.com
authorization: Bearer xxx
content-type: application/proto
connect-protocol-version: 1
```

### 6.3 追踪流

关键步骤：

1. 在 Wireshark 中找到 `server.codeium.com` 的 HTTP/2 连接
2. 右键 → **Follow → HTTP/2 Stream**
3. 找到 POST 请求（通常是第一个大 Data 帧）
4. 记录:
   - 请求头 (Headers 帧)
   - 请求体 (Data 帧 - Connect RPC 帧)
   - 响应头
   - 响应体 (流式 Data 帧)

---

## 七、识别 Windsurf AI 聊天 API

### 7.1 流量特征

| 特征 | 值 |
|------|-----|
| 目标域名 | `server.codeium.com` |
| 目标 IP | 34.82.x.x 或 104.198.x.x (Google Cloud) |
| HTTP/2 | 是 |
| Content-Type | `application/proto` 或 `application/connect+proto` |
| 认证 | `Authorization: Bearer {token}` |
| 请求路径 | `/exa.api_server_pb.ApiServerService/GetStreamingExternalChatCompletions` |

### 7.2 抓包成功标志

在 Wireshark 中能看到以下特征：

```
# 请求
Frame: HTTP/2, [Flags: 0x04 (END_STREAM)], URL: /exa.api_server_pb.ApiServerService/GetStreamingExternalChatCompletions

# 请求头
:method: POST
:path: /exa.api_server_pb.ApiServerService/GetStreamingExternalChatCompletions
authorization: Bearer xxx
content-type: application/proto
connect-protocol-version: 1

# 请求体（Connect RPC 帧）
[flags=0x01][length=4B][gzip compressed protobuf]
```

### 7.3 流式响应特征

Connect RPC 流式响应包含多个 Data 帧：

```
# Data 帧 1-N: 流式内容
[flags=0x00][length=xxx][gzip compressed protobuf data]
...

# 最后一个 Data 帧: 流结束
[flags=0x02][length=0x00000000]
```

---

## 八、提取 Connect RPC 帧数据

### 8.1 手动提取

1. 在 Wireshark 中找到 Connect RPC 请求的 Data 帧
2. 右键 → **Export Packet Bytes...**
3. 保存为 `request_frame.bin`
4. 前 5 字节是帧头，后面是 gzip 数据

### 8.2 解压 gzip 数据

使用 Python:

```python
import gzip

with open('request_frame.bin', 'rb') as f:
    frame = f.read()

# 解析帧头
flags = frame[0]
length = (frame[1] << 24) | (frame[2] << 16) | (frame[3] << 8) | frame[4]
compressed_data = frame[5:5+length]

# 解压
if flags & 0x01:  # gzip 压缩
    protobuf_data = gzip.decompress(compressed_data)
else:
    protobuf_data = compressed_data

print(f"Protobuf data ({len(protobuf_data)} bytes):")
print(protobuf_data.hex())
```

---

## 九、常见问题

### Q1: Wireshark 显示 "TLS segment data" 而不是明文

**原因**: SSLKEYLOGFILE 未配置或 Windsurf 启动时未设置该环境变量。

**解决**:
1. 确保在启动 Windsurf 前已设置 `SSLKEYLOGFILE`
2. 确认 Wireshark 中已配置 TLS `(Pre)-Master-Secret log filename`
3. 重启 Windsurf 和 Wireshark

### Q2: Windsurf 不走系统代理

**原因**: Windsurf 基于 Electron，默认不走系统代理。

**解决**: 使用 SSLKEYLOGFILE 方案即可，不需要代理。

### Q3: 捕获不到 server.codeium.com 流量

**可能原因**:
1. Windsurf 未发起 AI 聊天请求（仅开了 IDE 但没聊天）
2. 防火墙阻止了出站流量
3. Windsurf 使用了 HTTP/2 但 Wireshark 版本不支持

**解决**:
1. 确保在 Cascade 中实际发送了消息
2. 检查防火墙设置
3. 升级 Wireshark 到 4.x

### Q4: HTTP/2 流无法正确解析

**原因**: HPACK 动态表状态不同步。

**解决**:
1. 在 Wireshark 中关闭 "Do not dissocate HPACK static table entries"
2. 或者使用 "Follow → HTTP/2 Stream" 查看原始帧

---

## 十、关键输出格式

### 10.1 期望从抓包中获取的信息

```
1. Connect RPC 端点路径
   - 确认: /exa.api_server_pb.ApiServerService/GetStreamingExternalChatCompletions
   - 或发现新的 AI 聊天端点

2. 请求 Headers
   - Authorization: Bearer xxx
   - Content-Type: ?
   - connect-protocol-version: ?
   - 其他自定义头

3. 请求 Body (protobuf)
   - ChatMessage 结构
   - message_id 格式
   - model 字段
   - workspace_context 字段

4. 响应 Body (protobuf)
   - Text delta 字段编号
   - Tool call 字段编号
   - Completion 结构

5. 流式帧格式
   - flags 含义
   - 流结束标志
```

### 10.2 记录抓包结果

抓包完成后，将结果记录到 `docs/windsurf_api_discovery.md` 的 "附录 D"：

```
## 附录 D：抓包结果记录（YYYY-MM-DD）

### D.1 抓包环境
| 项目 | 值 |
|------|-----|
| 文件 | xxx.pcapng |
| 大小 | xxx MB |
| Windsurf 版本 | x.x.x |
| Wireshark 版本 | x.x.x |

### D.2 API 端点确认
[记录实际发现的端点]

### D.3 请求格式
[记录实际请求的 headers 和 body]

### D.4 响应格式
[记录实际响应的格式]
```

---

## 十一、后续行动

1. 使用本指南执行抓包
2. 运行分析脚本: `python docs/capture/process_pcap.py <pcap_file> --output report.json`
3. 提取 Connect RPC 帧数据
4. 更新 `docs/windsurf_api_discovery.md` 的 "附录 D"
5. 根据抓包结果更新 `master/protocol/windsurf/schema.py` 的字段定义
6. 更新 `master/protocol/windsurf/encoder.py` 和 `decoder.py` 的编解码逻辑

---

*文档版本: 1.0*  
*最后更新: 2026-04-21*
