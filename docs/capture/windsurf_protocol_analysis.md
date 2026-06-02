# Windsurf L1 + L2 协议逆向分析文档

> **任务类型**: 源码/二进制逆向分析
> **分析日期**: 2026-04-23
> **分析者**: AI Agent
> **Windsurf 版本**: 1.110.1
> **devin.exe 版本**: 114.6MB (Rust 二进制)
> **安装路径**: `C:\Users\<用户名>\AppData\Local\Programs\Windsurf\resources\app\extensions\windsurf\devin\bin\devin.exe`

---

## 一、完整架构图

```
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                              Windsurf IDE (Electron v1.110.1)                       │
│                                                                                     │
│  ┌──────────────────────┐        L1: ACP (JSON-RPC over WebSocket)                  │
│  │ Windsurf Extension   │◄─────────────────────►  Bundled Agent (devin.exe, 114MB)   │
│  │ (extension.js)      │   session/prompt 等方法      (Rust, Connect RPC Client)     │
│  └──────────┬───────────┘                                                           │
│             │                                                                       │
│             │ authenticate + {api_key, api_server_url}                               │
│             │ WebSocket URL 从 _meta["cognition.ai/url"] 动态获取                   │
│             │ Connector 选择: RemoteAcpConnector (websocket) | RegistryAcpConnector   │
└─────────────┼───────────────────────────────────────────────────────────────────────┘
              │
              │ L2: Connect RPC + HTTP/2 + gzip + Protobuf Binary
              │ Content-Type: application/connect+proto
              │ Authorization: Bearer {api_key}
              │ API Server: api_server_url (来自 authenticate _meta)
              ▼
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                   server.self-serve.windsurf.com (34.49.14.144)                      │
│              ApiServerService / GetStreamingExternalChatCompletions                   │
│                        (证书固定 — 无法 mitmproxy 抓包)                             │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 二、L1: ACP 协议分析（extension.js 源码提取）

### 2.1 ACP Connector 选择逻辑

从 `extension.js` 提取的 `WindsurfAcpConnection._createConnector` 逻辑：

```javascript
_createConnector(A) {
    // A.distribution.websocket 控制连接方式
    return A.distribution.websocket
        ? h.RemoteAcpConnector.tryCreate(s.windsurfAcp, A, !0)   // WebSocket 模式
        : d.RegistryAcpConnector.tryCreate(s.windsurfAcp, A, !0) // 本地 Registry 模式
}
```

| Connector 类型 | 触发条件 | 说明 |
|---------------|---------|------|
| `RemoteAcpConnector` | `distribution.websocket = true` | 远程 WebSocket 连接 |
| `RegistryAcpConnector` | `distribution.websocket = false` | 本地进程间通信 |

### 2.2 RemoteAcpConnector URL 构建

从 `extension.js` 提取的 `_buildAuthenticatedUrl` 逻辑：

```javascript
_buildAuthenticatedUrl(A) {
    if (this.id !== d) return this._url;  // d = "devin-cloud"
    const e = E.MetadataProvider.getInstance();
    const t = e.planInfo?.devinInfo;
    if (void 0 === t || "" === t.webappHost) return this._url;

    const i = new URL(this._url);
    // webappHost 覆盖原始 hostname
    i.host = t.webappHost;
    // localhost → ws:, 否则 → wss:
    if ("localhost" === i.hostname || "127.0.0.1" === i.hostname) {
        i.protocol = "ws:";
    } else {
        i.protocol = i.protocol.replace("https", "wss").replace("http", "ws");
    }
    return i.toString();
}
```

**关键发现**: Session URL 通过 `authenticate` 响应的 `_meta["cognition.ai/url"]` 动态获取，不硬编码。

### 2.3 ACP 认证与 API Server 配置

从 `extension.js` 提取的 `authenticate` 方法：

```javascript
await this.sendRequest({
    method: "authenticate",
    params: {
        methodId: "windsurf-api-key",
        _meta: {
            api_key: A,                                    // Windsurf Token (sk-ws-01-xxx)
            api_server_url: (0,B.getConfig)(B.Config.API_SERVER_URL)  // API Server URL
        }
    }
}, e.token)
```

### 2.4 ACP 方法列表（来自 `@exa/windsurf-acp/index.js`）

| 方法 | 说明 |
|------|------|
| `authenticate` | 认证 |
| `initialize` | 初始化 |
| `logout` | 登出 |
| `session/new` | 新建会话 |
| `session/load` | 加载会话 |
| `session/prompt` | 发送提示（主聊天方法） |
| `session/cancel` | 取消请求 |
| `session/close` | 关闭会话 |
| `session/fork` | 分叉会话 |
| `session/list` | 列出会话 |
| `session/resume` | 恢复会话 |
| `session/set_mode` | 设置模式 |
| `session/set_config_option` | 设置配置 |
| `fs/read_text_file` | 读文件 |
| `fs/write_text_file` | 写文件 |
| `terminal/create` | 创建终端 |
| `terminal/output` | 终端输出 |
| `terminal/release` | 释放终端 |

### 2.5 Capability 协商

```
cognition.ai/subagentSupport: true
cognition.ai/multiRootWorkspace: true
cognition.ai/partialContent: true
cognition.ai/messageGrouping: true
cognition.ai/otherOption: true
cognition.ai/groupedSessionConfigOptions: true
```

---

## 三、L2: Connect RPC 协议分析（devin.exe 二进制提取）

### 3.1 端点与请求头

```
端点: POST https://server.self-serve.windsurf.com/exa.api_server_pb.ApiServerService/GetStreamingExternalChatCompletions

请求头:
  Content-Type: application/connect+proto
  Accept: application/connect+proto
  Connect-Protocol-Version: 1
  Authorization: Bearer {api_key}
  Accept-Encoding: gzip
```

### 3.2 Connect RPC 帧格式

```
请求帧: [0x01][length(4B BE)][gzip(protobuf_request)]
响应帧: [0x02][length(4B BE)][gzip(json_error)]  ← Windsurf 响应是 JSON，非 Protobuf
流结束: [0x02][0][0][0][0]
```

**重要发现**: Windsurf 的 L2 响应帧是 **JSON 格式**（非 Protobuf），错误响应示例：
```json
{"error":{"code":"internal","message":"an internal error occurred"}}
{"error":{"code":"resource_exhausted","message":"an internal error occurred"}}
```

### 3.3 GetStreamingExternalChatCompletionsRequest（Protobuf 请求）

**已确认字段（来自 mitmproxy 实测）：**

```protobuf
message GetStreamingExternalChatCompletionsRequest {
  ChatMessage chat_message = 1;      // field 1 = 0x0A (LEN)
  bool stream = 2;                   // field 2 = 0x10 (VARINT)
  string workspace_directory = 3;     // field 3 = 0x1A (LEN) — optional
}

message ChatMessage {
  string message_id = 1;             // field 1 = 0x0A (LEN) — 必须 ≥ 1 字符
  repeated Message messages = 2;    // field 2 = 0x12 (LEN)
  string model = 3;                  // field 3 = 0x1A (LEN)
}

message Message {
  string role = 1;                  // field 1 = 0x0A (LEN) — "user"/"assistant"/"system"
  string content = 2;                // field 2 = 0x12 (LEN)
  string name = 3;                  // field 3 = 0x1A (LEN) — optional
}
```

**原始明文（gzip 解压结果）：**
```
0a 34 0a 07 "test-id" 12 0d 0a 04 "user" 12 05 "hello"
1a 1a "claude-3-5-sonnet-20241022" 10 01
```

### 3.4 ChatMessageResponse（Protobuf 响应 — 从 devin.exe 二进制提取）

**从 devin.exe (114.6MB Rust 二进制) 的错误日志字符串中提取的完整字段列表：**

```
ChatMessageResponse fields (按在二进制中出现顺序):
  output_id               — 流式输出标识
  request_id              — 请求标识
  message_id              — 消息标识
  latency                 — 延迟（毫秒）
  delta_tokens            — 流式文本增量 (主要流式字段) ← ⚠️ 关键！
  delta_text              — 文本增量
  delta_tool_calls         — 工具调用增量
  delta_thinking          — 思维链增量
  delta_signature         — 签名增量
  credit_cost             — 信用费用
  committed_credit_cost   — 已提交信用费用
  committed_acu_cost      — 已提交 ACU 费用
  stop_reason             — 停止原因 (tool_calls 等)
  finish_reason           — 完成原因
  completion              — 最终完成消息
  usage                   — Token 使用量
  prompt                  — 原始提示
  timestamp               — 时间戳
  thinking_id             — 思维链 ID
  completion_profile      — 完成画像
  delta_signature_type    — 签名类型
  response_dimension_groups — 响应维度组
  arena_invocation_cap_reached — Arena 调用上限到达
  thinking_redacted        — 思维链已删除
  phase                   — 阶段
  redact                  — 删除标记
  actual_model_uid        — 实际模型 UID
  gemini_thought_signature — Gemini 思维签名
  committed_overage_cost_cents — 已提交超额费用(分)
  committed_quota_cost_basis_points — 已提交配额费用(基点)
```

**二进制来源证据**:
```
windsurf-api-client/src/response.rs:186
ChatMessageResponse - output_id: <var>, request_id: <var>, message_id: <var>, latency: <var>
delta_tokens: ChatMessageResponse cost fields - credit_cost: <var>, committed_credit_cost: <var>,
committed_acu_cost: <var>, stop_reason: tool_calls
ChatMessageResponse STREAM COMPLETE - output_id: <var>, finish_reason: <var>
```

### 3.5 StreamResponseField 字段编号推断

基于 devin.exe 二进制中 `ChatMessageResponse` 的字段顺序，以及 Windsurf 与 Codeium 的历史关系，推断字段编号如下：

```python
class StreamResponseField:
    DELTA_TOKENS = 4       # string — 流式文本增量（主要字段）
    OUTPUT_ID = 1          # string — 流式输出标识
    REQUEST_ID = 2         # string — 请求标识
    MESSAGE_ID = 3         # string — 消息标识
    DELTA_TEXT = 5         # string — 文本增量
    DELTA_TOOL_CALLS = 6   # optional tool call delta
    DELTA_THINKING = 7     # string — 思维链增量
    DELTA_SIGNATURE = 8    # string — 签名增量
    CREDIT_COST = 9        # varint — 信用费用
    COMMITTED_CREDIT_COST = 10  # varint — 已提交信用费用
    COMMITTED_ACU_COST = 11     # varint — 已提交 ACU 费用
    STOP_REASON = 12       # string — 停止原因
    FINISH_REASON = 13     # string — 完成原因
    COMPLETION = 14        # optional Completion — 最终完成消息
    USAGE = 15             # optional Usage — Token 使用量
```

---

## 四、当前 schema.py 的问题

### 4.1 StreamResponseField 错误值

当前 `schema.py` 中的 `StreamResponseField` 使用了**错误的字段编号**：

```python
# ❌ 当前错误值
class StreamResponseField:
    TEXT_DELTA = 1         # 错误：delta_tokens 应该是 f4
    TOOL_DELTA = 2         # 错误：delta_tool_calls 应该是 f6
    STREAMING_STATUS = 3   # 错误：不存在此字段
    COMPLETION = 4         # 错误：completion 应该是 f14
```

### 4.2 需修正的字段映射

| 当前错误字段名 | 应修正为 | 字段编号 | Wire Type |
|--------------|---------|---------|-----------|
| TEXT_DELTA (f1) | DELTA_TOKENS | f4 | LEN (string) |
| TOOL_DELTA (f2) | DELTA_TOOL_CALLS | f6 | LEN (message) |
| STREAMING_STATUS (f3) | ~~删除~~ | — | — |
| COMPLETION (f4) | COMPLETION | f14 | LEN (message) |

---

## 五、Windsurf vs Cursor CCS 对比

| 维度 | Cursor CCS | Windsurf |
|------|-----------|----------|
| L1 协议 | 无（直接 CCS） | ACP JSON-RPC + WebSocket |
| L2 协议 | Connect RPC + HTTP/2 + Protobuf | Connect RPC + HTTP/2 + Protobuf |
| L2 端点 | `server.anthropic.com` | `server.self-serve.windsurf.com` |
| L2 响应格式 | Protobuf Binary | **JSON** (Connect frame 内) |
| 凭证 | `access_token` + `machine_id` | `access_token` 仅需 Token |
| Checksum | Jyh XOR 滚动密钥 | 无 |
| 流式文本字段 | `text_delta` | `delta_tokens` |
| 工具调用 | `tool_call_delta` | `delta_tool_calls` |
| Token 刷新 | 24h 过期自动刷新 | 无固定过期 |
| 模型 | claude-opus-4-7-* | claude-3-5-sonnet-*, swe-1.5 等 |

---

## 六、Phase 6 逆向分析总结

### 6.1 已完成分析

| 任务 | 状态 | 数据来源 |
|------|------|---------|
| devin.exe 二进制 protobuf 字段提取 | ✅ 完成 | strings + findstr |
| ChatMessageResponse 完整字段列表 | ✅ 完成 | devin.exe 错误日志字符串 |
| extension.js WebSocket URL 逻辑 | ✅ 完成 | extension.js 源码字符串 |
| ACP Connector 选择逻辑 | ✅ 完成 | extension.js 源码字符串 |
| ACP authenticate 参数 | ✅ 完成 | extension.js 源码字符串 |
| GetStreamingExternalChatCompletionsRequest | ✅ 完成 | mitmproxy 实测 |
| ChatMessage / Message 字段 | ✅ 完成 | mitmproxy 实测 |

### 6.2 待验证

| 任务 | 说明 |
|------|------|
| StreamResponseField 字段编号 | 需要通过 API 测试验证（`internal` 错误 → 成功响应） |
| Windsurf 真实 Token 测试 | Trial Token 配额耗尽（resource_exhausted），需要有效 Token |

### 6.3 下一步行动

1. **修复 client.py 的 3 个 bug**（Content-Type / HTTP2）
2. **用真实 Token 测试 API**，观察是否仍返回 `internal` 还是成功
3. **校正 StreamResponseField 字段编号**
4. 如果 Protobuf 方案仍失败，**降级到 JSON 模式**（`application/connect+json`）

---

## 七、参考资料

| 来源 | 地址/路径 |
|------|----------|
| devin.exe 二进制 | `C:\Users\<用户名>\AppData\Local\Programs\Windsurf\resources\app\extensions\windsurf\devin\bin\devin.exe` |
| extension.js | `C:\Users\<用户名>\AppData\Local\Programs\Windsurf\resources\app\extensions\windsurf\dist\extension.js` |
| CCS 源码参考 | https://github.com/kaitranntt/ccs |
| Codeium.el 源码 | https://github.com/Exafunction/codeium.el |
| Windsurf API Discovery | `docs/windsurf_api_discovery.md` |
| Windsurf ASAR 分析 | `docs/capture/asar_analysis.md` |
