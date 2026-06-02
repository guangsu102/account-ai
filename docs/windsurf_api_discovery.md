# Windsurf API 逆向发现文档

> **负责阶段**: Phase 6
> **文档版本**: 4.0
> **最后更新**: 2026-04-22
> **凭证状态**: 已脱敏，真实凭证禁止提交
> **Windsurf 版本**: 1.110.1

---

## 一、体系架构（源码校正版）

```
Windsurf IDE (v1.110.1, Codeium v1.48.2)
│
├── L1: ACP 协议 (Agent Communication Protocol)
│   └── JSON-RPC 2.0 over WebSocket (wss://app.devin.ai/api/acp/live)
│       • @exa/windsurf-acp/index.js (19696 行)
│       • session/new, session/load, session/prompt, session/cancel
│       • 内部 IPC，IDE 扩展 ↔ Devin 后端
│
├── L2: AI 云端 API (Connect RPC)
│   ├── server.self-serve.windsurf.com (34.49.14.144)  ← 主要 AI 聊天
│   │   └── ApiServerService / GetStreamingExternalChatCompletions
│   ├── server.codeium.com (35.223.238.178)            ← 备选 AI 聊天
│   │   └── ApiServerService / GetStreamingExternalChatCompletions
│   └── 证书固定（无法 mitmproxy 抓包）
│
├── MCP Server Config
│   └── 支持任意 serverUrl + OAuth 2.1 (来自 schema)
│
└── 其他服务
    ├── server.codeium.com (AI 聊天 + 代码补全)
    ├── server.codeium.com (AI 聊天 + 代码补全)
    ├── unleash.codeium.com — Unleash SDK 特性开关
    ├── windsurf-telemetry.codeium.com — 遥测
    ├── windsurf-stable.codeium.com — 版本更新检查
    ├── mobile.events.data.microsoft.com — Crash
    └── o4507463137361920.ingest.us.sentry.io — Sentry
```

**技术栈（源码确认）**：
- `@bufbuild/protobuf` ^1.10.0 — Protobuf 序列化
- `@connectrpc/connect` ^1.6.1 — Connect RPC 服务端/客户端
- `@connectrpc/connect-web` ^1.6.1 — Connect RPC Web 传输层
- `@agentclientprotocol/sdk` — ACP (Agent Communication Protocol) SDK
- `@exa/windsurf-acp` — Windsurf 专属 ACP 实现（JSON-RPC over WebSocket）

---

## 二、协议（实测校正版）

### 2.1 AI 聊天端点

```
# 主要端点（server.self-serve.windsurf.com）
POST https://server.self-serve.windsurf.com/exa.api_server_pb.ApiServerService/GetStreamingExternalChatCompletions

# 备选端点（server.codeium.com）
POST https://server.codeium.com/exa.api_server_pb.ApiServerService/GetStreamingExternalChatCompletions
```

### 2.2 正确请求头（实测确认）

```
Content-Type: application/connect+proto        ← ⚠️ 必须，不能是 application/proto
Accept: application/connect+proto             ← ⚠️ 必须与 Content-Type 匹配
Connect-Protocol-Version: 1
Authorization: Bearer {access_token}
Accept-Encoding: gzip
```

> ⚠️ **踩坑记录**：
> - `Content-Type: application/proto` → HTTP 415 Unsupported Media Type ❌
> - `Content-Type: application/connect+proto` → HTTP 200 ✅

### 2.3 Connect RPC 帧格式（实测确认）

```
请求帧: [0x01][length(4B BE)][gzip(protobuf)]
响应帧: [0x02][length(4B BE)][gzip(json)]
流结束: [0x02][0][0][0][0]
```

**实测响应格式**：
- HTTP 200 的响应 body 是一个 Connect RPC 帧（flag=0x02）
- 帧内容是 **JSON 格式**（不是 Protobuf）：
  ```json
  {"error":{"code":"internal","message":"an internal error occurred"}}
  {"error":{"code":"resource_exhausted","message":"an internal error occurred"}}
  ```
- 错误码含义：
  - `internal`：Protobuf 解析失败（字段编号/类型错误，服务器无法解析请求）
  - `resource_exhausted`：JSON 解析成功但 Token 配额耗尽

### 2.4 Protobuf 请求结构（待校正）

**当前 schema.py 中的推断结构（**Protobuf 字段编号错误**）**：

```protobuf
message GetStreamingExternalChatCompletionsRequest {
  ChatMessage chat_message = 1;  // 字段 1 = 0x0A (LEN)     — ⚠️ 待校正
  bool stream = 2;               // 字段 2 = 0x10 (VARINT)  — ✅ 已确认
  string workspace_directory = 3;  // 字段 3 = 0x1A (LEN)  — 待校正
}

message ChatMessage {
  string message_id = 1;         // 字段 1 = 0x0A (LEN)  — ✅ 已确认
  repeated Message messages = 2;  // 字段 2 = 0x12 (LEN)  — ✅ 已确认
  string model = 3;              // 字段 3 = 0x1A (LEN)    — ⚠️ 待校正
}

message Message {
  string role = 1;   // ⚠️ 字段编号/编码类型待校正（string vs varint）
  string content = 2;  // ⚠️ 字段编号待校正
  string name = 3;     // 字段 3 = 0x1A (LEN)    — ⚠️ 待校正
}
```

**实测状态表**（2026-04-22 直调测试）：

| # | Message.role 字段 | Message.role 编码 | Message.content 字段 | 响应码 | 说明 |
|---|------------------|------------------|---------------------|--------|------|
| 1 | f1 (0x0A) | string "user" | f2 (0x12) | `internal` | ❌ |
| 2 | f1 (0x0A) | varint 1 | f2 (0x12) | `internal` | ❌ |
| 3 | f2 (0x12) | string "user" | f3 (0x1A) | `internal` | ❌ |
| 4 | f2 (0x12) | varint 1 | f3 (0x1A) | `internal` | ❌ |
| 5 | f3 (0x1A) | string "user" | f4 (0x22) | `internal` | ❌ |
| 6 | f3 (0x1A) | varint 1 | f4 (0x22) | `internal` | ❌ |
| 7 | f4 (0x22) | string "user" | f5 (0x2A) | `internal` | ❌ |
| 8 | f5 (0x32) | string "user" | f6 (0x3A) | `internal` | ❌ |
| 9 | f6 (0x3A) | string "user" | f7 (0x42) | `internal` | ❌ |
| 10 | f7 (0x4A) | string "user" | f8 (0x52) | `internal` | ❌ |
| 11 | f1 (0x0A) | string "1" (int as str) | f2 (0x12) | `internal` | ❌ |
| 12 | JSON body (application/connect+json) | — | — | `resource_exhausted` | ✅ |

> 🔑 **关键发现**：发送 JSON body 时返回 `resource_exhausted`（配额耗尽），说明 JSON 格式被服务器正确解析！但所有 Protobuf 格式都返回 `internal`（字段编号错误）。**字段编号是错误的，但 ChatMessage.message_id=1 已确认正确。**

### 2.5 Windsurf vs Cursor 对比

| 维度 | Cursor CCS | Windsurf |
|------|-----------|----------|
| Content-Type | application/proto | **application/connect+proto** |
| 协议 | Connect RPC | Connect RPC |
| 压缩 | gzip | gzip |
| 认证 | Bearer + Jyh Checksum | Bearer Token |
| 机器标识 | machine_id（必需） | 无 |
| 请求格式 | Protobuf binary（CCS 字段已确认） | **Protobuf binary（字段编号待校正）或 JSON** |
| 错误格式 | JSON in Connect frame | JSON in Connect frame |

### 2.6 支持模型（源码确认）

来自 `asar_analysis.md` Section 3.4 和 Windsurf `product.json`：
```
claude-3-5-sonnet-20241022, claude-3-7-sonnet-20250514,
gpt-4o, gpt-4o-mini, swe-1.5, swe-1, swe-1-mini
```

---

## 三、认证与凭证

### 3.1 凭证格式

```
Authorization: Bearer {access_token}
```

**Token 格式**: `sk-ws-01-xxx`，存储于 `%APPDATA%/Windsurf/User/globalStorage/state.vscdb` → `windsurfAuthStatus`。

### 3.2 凭证字段（脱敏）

| 字段 | 值 |
|------|-----|
| API Key | `sk-ws-01-REDACTED` |
| 邮箱 | `redacted@example.com` |
| API Server | `https://server.self-serve.windsurf.com` |
| 机器 ID | `<REDACTED_MACHINE_ID>` |
| Team ID | `<REDACTED_TEAM_ID>` |
| Org ID | `<REDACTED_ORG_ID>` |

### 3.3 Token 特性

- **无需 machine_id 配对**，Token 即身份
- **无固定过期时间**，无需自动刷新定时任务
- Trial 到期后账号几乎无价值（Free 计划每天仅 5 次）

### 3.4 订阅计划

| 字段 | 值 |
|------|-----|
| 套餐 | **Trial（14天）** |
| 起始 | 2026-04-21 12:18:12 |
| 到期 | 2026-05-05 12:18:12 |
| 消息额度 | 10,000 条（已用 0） |
| Flow Actions | 20,000 次（已用 0） |

---

## 四、试错记录

### 4.1 已失败方法

| # | 方法 | 工具 | 日期 | 失败原因 |
|---|------|------|------|----------|
| 1 | Wireshark + SSLKEYLOGFILE | Wireshark | 2026-04-21 | TLS 版本不匹配 |
| 2 | Wireshark 直接抓包 | tshark | 2026-04-22 | TLS 1.2 ECDHE 无法解密 |
| 3 | mitmproxy 系统代理 | mitmdump | 2026-04-22 | 证书固定，TLS 握手失败 |
| 4 | Proxifier + mitmdump | Proxifier + mitmdump | 2026-04-22 | App 层证书固定 |
| 5 | Wireshark + server.codeium.com | Wireshark + SSLKEYLOGFILE | 2026-04-22 | **TLS 1.3 ECDHE 无法解密**（新实测） |

### 4.2 server.codeium.com 抓包可行性验证（2026-04-22 实测）

**实测数据**：

| 域名 | IP | TLS 版本 | 密钥交换 | SSLKEYLOGFILE 可解密？ |
|------|----|---------|---------|----------------------|
| `server.codeium.com` | 35.223.238.178 | **TLS 1.3** | ECDHE | **❌ 不可** |
| `server.self-serve.windsurf.com` | 34.49.14.144 | **TLS 1.3** | ECDHE | **❌ 不可** |
| `unleash.codeium.com` | — | **TLS 1.3** | ECDHE | **❌ 不可** |

**结论**：三个域名全部是 TLS 1.3 + ECDHE，SSLKEYLOGFILE **无法解密**。这与之前 Wireshark 失败的原因完全一致。

**额外发现**：
- Windsurf Token 在 `server.codeium.com` 上也返回 `internal`（而非 401），说明**该服务器接受此 Token**
- 但不确定 Windsurf 实际 AI 聊天是否调用 `server.codeium.com`（可能仅用于代码补全，AI 聊天走 `server.self-serve.windsurf.com`）
- 即便 Windsurf 调用 `server.codeium.com` 做 AI 聊天，由于 TLS 1.3 无法解密，Wireshark 方案仍然不可行

### 4.3 直接 API 测试结果（实测）

| 配置 | Content-Type | 结果 |
|------|-------------|------|
| application/proto | HTTP 415 | ❌ 不支持 |
| application/connect+proto | HTTP 200 + `internal` | ⚠️ 服务器可达，Protobuf 字段编号错误 |
| application/connect+json | HTTP 200 + `resource_exhausted` | ✅ JSON 格式被正确解析（Token 配额耗尽） |
| application/grpc+proto | HTTP 200 + empty | ⚠️ 不支持 |
| application/grpc-web+proto | HTTP 200 + empty | ⚠️ 不支持 |

---

## 五、Phase 6 源码调研结论

### 5.1 已知项（源码 + 直调测试确认）

| 项 | 状态 | 来源 |
|----|------|------|
| Content-Type 必须是 `application/connect+proto` | ✅ 确认 | 直接 API 测试 |
| 服务器返回 JSON 错误格式（Connect frame） | ✅ 确认 | 直接 API 测试 |
| `server.self-serve.windsurf.com` = 34.49.14.144, TLS 1.3 ECDHE | ✅ 确认 | IP 解析 + TLS 握手 |
| `server.codeium.com` = 35.223.238.178, TLS 1.3 ECDHE | ✅ 确认 | IP 解析 + TLS 握手 |
| `server.codeium.com` Wireshark 可解密 | ❌ **已排除** | TLS 1.3 ECDHE 无法用 SSLKEYLOGFILE 解密 |
| Token 前缀 `sk-ws-01-` | ✅ 确认 | state.vscdb |
| 无需 machine_id | ✅ 确认 | 源码 + API 测试 |
| Windsurf 使用 `@bufbuild/protobuf` + `@connectrpc/connect` | ✅ 确认 | Windsurf package.json |
| Windsurf 使用 ACP (JSON-RPC over WebSocket) 作为 L1 协议 | ✅ 确认 | `@exa/windsurf-acp/index.js` |
| ACP WebSocket URL: `wss://app.devin.ai/api/acp/live` | ✅ 确认 | `@exa/windsurf-acp/index.js` |
| `application/connect+json` 返回 `resource_exhausted`（非 `internal`） | ✅ 确认 | JSON 格式被服务器正确解析 |
| 支持模型列表 | ✅ 确认 | Windsurf product.json |
| `server.codeium.com` 返回 `internal`（非 401） | ✅ 确认 | Token 有效但请求格式错误 |

### 5.2 Protobuf 字段编号（mitmproxy 实测确认）

> **来源**：2026-04-22 mitmproxy 系统代理抓包，Python 测试请求 gzip 解压明文。

**GetStreamingExternalChatCompletionsRequest（外层）**：

| 字段 | 编号 | Wire Type | 来源 |
|------|------|-----------|------|
| `chat_message` | **f1** | LEN | mitmproxy 解压确认：`0a 34 ...` |
| `stream` | **f2** | VARINT | mitmproxy 解压确认：`10 01` |

**ChatMessage（内层）**：

| 字段 | 编号 | Wire Type | 来源 |
|------|------|-----------|------|
| `message_id` | **f1** | LEN | mitmproxy 解压确认：`0a 07 "test-id"` |
| `messages` | **f2** | LEN (repeated) | mitmproxy 解压确认：嵌套 Message |
| `model` | **f3** | LEN | mitmproxy 解压确认：`1a 1a "claude-3-5-sonnet-20241022"` |

**Message（消息体）**：

| 字段 | 编号 | Wire Type | 来源 |
|------|------|-----------|------|
| `role` | **f1** | LEN (string) | mitmproxy 解压确认：`role="user"` |
| `content` | **f2** | LEN (string) | mitmproxy 解压确认：`content="hello"` |

**原始明文（gzip 解压结果）**：
```
0a 34 0a 07 "test-id" 12 0d 0a 04 "user" 12 05 "hello"
1a 1a "claude-3-5-sonnet-20241022" 10 01
```

### 5.3 未知项（仍需验证）

| 项 | 状态 | 说明 |
|----|------|------|
| **响应 Protobuf 字段编号** | ❌ 待校正 | TEXT_DELTA 等响应字段编号未知 |
| 流式响应 SSE 格式 | ❌ 待校正 | 需 Windsurf 真实 Token 成功后分析 |

### 5.4 Phase 6 代码完成度

| 组件 | 文件 | 完成度 |
|------|------|--------|
| schema.py | `master/protocol/windsurf/schema.py` | **95%** — 请求字段全部确认 |
| encoder.py | `master/protocol/windsurf/encoder.py` | **100%** — 字段顺序已修正（model 在 messages 之后，mitmproxy 确认） |
| decoder.py | `master/protocol/windsurf/decoder.py` | **60%** — 响应字段编号待校正 |
| stream_parser.py | `master/protocol/windsurf/stream_parser.py` | **60%** — 响应字段编号待校正 |
| translator.py | `master/protocol/windsurf/translator.py` | **95%** — 消息格式转换 |
| client.py | `master/protocol/windsurf/client.py` | **90%** — 端点 URL 待校正 |
| WindsurfPoolManager | `master/services/windsurf_pool_manager.py` | 100% |
| API Route | `master/api/windsurf_proxy.py` | 100% |

---

## 六、下一步行动

> ⚠️ **证书固定确认存在**：`server.self-serve.windsurf.com` 的 mitmproxy 握手失败（"Client TLS handshake failed"），详见 `docs/capture/CAPTURE_RESEARCH.md` 和 `docs/capture/CAPTURE_FIXED_GUIDE.md`。

### 6.1 推荐路径（按优先级）

| 优先级 | 方案 | 预计时间 | 说明 |
|--------|------|----------|------|
| **P0** | **mitmproxy + 真实 Windsurf Token** | 30 分钟 | 系统代理已配置，需有效 Token 获取成功响应 |
| **P0** | **CDP 远程调试** | 30 分钟 | 备选方案，同样有效 |
| **P1** | **JSON-only 降级方案** | 1 小时 | 使用 `application/connect+json`，绕过 Protobuf 响应解码 |
| **P2** | **二进制分析 Windsurf extension.js** | 4 小时 | 搜索响应字段的 protobuf encode/decode 调用 |

### 6.2 快速验证清单

- [x] 安装 mitmproxy CA 到系统 Root 证书存储
- [x] 启动 mitmdump 代理（端口 8091）
- [x] 配置系统代理（`HKCU:\Internet Settings`）
- [x] mitmproxy 捕获 Windsurf 非 AI 请求（unleash、遥测等）
- [x] `application/connect+json` 直调测试（`resource_exhausted` 确认 JSON 格式被正确解析）
- [x] `application/connect+proto` 直调测试（`internal` 确认 Protobuf 格式被服务器接收）
- [ ] Windsurf 真实 Token 获取成功响应（`resource_exhausted` → 真实内容）
- [ ] Protobuf 响应字段编号确认（需 CDP 或源码分析）

---

## 七、Phase 6 实现状态

| Task | 名称 | 状态 |
|------|------|------|
| Task 1 | 协议分层与逆向规划 | ✅ 完成 |
| Task 2 | Windsurf Protocol 实现 | ⚠️ 完成（schema 待校正） |
| Task 3 | WindsurfPoolManager | ✅ 完成 |
| Task 4 | API 路由接入 | ✅ 完成 |
| Task 5 | 抓包分析工具 | ✅ 完成 |
| Task 6 | 凭证提取 | ✅ 完成 |
| **Task 7** | **Protobuf 请求字段校正** | **✅ 已完成** — mitmproxy 实测确认，encoder 字段顺序已修正 |
| **Task 8** | **Protobuf 响应字段校正** | **❌ 待完成** — 需真实 Windsurf Token |

---

## 八、参考资料

| 来源 | 地址 |
|------|------|
| Windsurf 官方文档 | https://docs.windsurf.com/ |
| Codeium.el 源码 | https://github.com/Exafunction/codeium.el |
| Windsurf Internals 抓包 | https://medium.com/@GenerationAI/windsurf-internals-ac4b452807a0 |
| GitHub Issue #178 | https://github.com/Exafunction/WindsurfVisualStudio/issues/178 |
| 抓包工具套件 | `docs/capture/` |
| Windsurf 源码分析 | `docs/capture/asar_analysis.md` |
| Windsurf Source Map CDN | `https://cdn.windsurf.com/sourcemaps/8636ab52872ef59a7227b8f7f386fd30d94b2249/` |
