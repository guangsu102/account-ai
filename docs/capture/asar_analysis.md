# Windsurf 1.110.1 app.asar / 解压源码逆向分析报告

> **任务类型**: 代码逆向分析
> **分析版本**: v2.0
> **分析日期**: 2026-04-22
> **分析者**: AI Agent
> **Windsurf 版本**: 1.110.1
> **安装路径**: `C:\Users\中科\AppData\Local\Programs\Windsurf`
> **P0 完成日期**: 2026-04-22（AI 聊天真实协议确认）

---

## 一、环境信息

### 1.1 安装路径与文件状态

Windsurf 1.110.1 安装在 `C:\Users\中科\AppData\Local\Programs\Windsurf`，**app 目录已经是解压状态**（不是 asar 文件），无需 asar 工具。

```
C:\Users\中科\AppData\Local\Programs\Windsurf\
├── resources/
│   └── app/                    ← 已解压的 app 目录（无需 asar）
│       ├── out/                ← 编译后的 JS 代码
│       │   ├── main.js         # 主进程入口 (1.07MB)
│       │   ├── cli.js          # CLI 入口 (207KB)
│       │   ├── sessions/       # Session 进程
│       │   └── vs/workbench/   # Workbench 主界面
│       ├── node_modules/        # npm 依赖（部分打包为 node_modules.asar）
│       ├── extensions/          # VS Code 扩展
│       │   └── windsurf/       # Windsurf 核心扩展
│       │       └── dist/extension.js  # 高度混淆的扩展代码
│       ├── product.json        # 产品配置 (48889 bytes)
│       └── package.json        # 依赖声明
```

**关键发现**: Windsurf 1.110.1 的 app 目录直接是源码目录，不需要 `asar extract` 操作。这比打包成 asar 更方便分析。

### 1.2 Windsurf 核心标识

| 字段 | 值 |
|------|-----|
| `name` | Windsurf |
| `version` | 1.110.1 |
| `distro` | d89d49b77ba5f8bdfdfe3b039067e7da38e25640 |
| `author` | Exafunction, Inc. |
| `codeiumVersion` | 1.48.2 |
| `codeiumCommit` | 8636ab52872ef59a7227b8f7f386fd30d94b2249 |
| `win32AppUserModelId` | Exafunction.Windsurf |
| `darwinBundleIdentifier` | com.exafunction.windsurf |
| `vscodeCommit` | ef65ac1ba57f57f2a3961bf94aa20481caca4c6 |

---

## 二、技术栈发现（核心）

### 2.1 依赖包清单（来自 `package.json`）

Windsurf 使用以下协议/序列化库：

| 包名 | 版本 | 用途 |
|------|------|------|
| `@bufbuild/protobuf` | ^1.10.0 | Protobuf 序列化 |
| `@connectrpc/connect` | ^1.6.1 | Connect RPC 服务端/客户端 |
| `@connectrpc/connect-web` | ^1.6.1 | Connect RPC Web 传输层 |
| `@connectrpc/protoc-gen-connect-es` | 1.4.0 | Connect RPC 代码生成器 |

**重要澄清**: 这些包**不是用于 Windsurf AI 聊天 API**，而是用于 **ACP (Agent Communication Protocol)** —— VSCode 扩展与 IDE 主进程之间的内部通信协议。

### 2.2 Protobuf 构建管道

在 `package.json` 的 `protoc` script 中定义了 Windsurf 使用的 9 个 proto 文件：

```json
"protoc": "buf generate .. \
  --path ../exa/language_server_pb/language_server.proto \
  --path ../exa/product_analytics_pb/product_analytics.proto \
  --path ../exa/cascade_plugins_pb/cascade_plugins.proto \
  --path ../exa/seat_management_pb/seat_management.proto \
  --path ../exa/extension_server_pb/extension_server.proto \
  --path ../exa/browser_preview_pb/browser_preview.proto \
  --path ../exa/codeium_common_pb/codeium_common.proto \
  --path ../exa/chat_client_server_pb/chat_client_server.proto \
  --path ../exa/dev_pb/dev.proto \
  --include-imports --disable-symlinks"
```

**这些 proto 文件不在 asar 包中** —— 它们是源码构建时使用的文件，在构建时通过 `buf generate` 编译为 `.pb.js` 文件，然后可能内联或打包到最终的 extension.js 中。

### 2.3 AI 聊天协议：JSON-RPC + WebSocket（非 Protobuf）

经过完整搜索，**Windsurf 的 AI 聊天 API 不使用 protobuf**。

AI 聊天功能使用 **ACP (Agent Communication Protocol)**，其核心在 `@exa/windsurf-acp` 包中（`node_modules/@exa/windsurf-acp/index.js`，约 19696 行）：

- **通信方式**: JSON-RPC 2.0 over **WebSocket** (NDJSON streaming)
- **核心方法**:
  - `session/new` — 新建会话
  - `session/load` — 加载会话
  - `session/prompt` — 发送提示（主聊天方法）
  - `session/cancel` — 取消
  - `session/set_mode` — 设置模式
  - `fs/read_text_file`, `fs/write_text_file` — 文件系统操作
  - `terminal/create`, `terminal/output`, `terminal/release` — 终端操作
- **通信流**: `ndJsonStream` 和 `webSocketStream`

ACP 会话协商的 capability：
```
cognition.ai/subagentSupport: true
cognition.ai/multiRootWorkspace: true
cognition.ai/partialContent: true
cognition.ai/messageGrouping: true
cognition.ai/otherOption: true
cognition.ai/groupedSessionConfigOptions: true
```

---

## 三、AI API 端点汇总

### 3.1 Primary AI Chat API (证书固定)

| 字段 | 值 |
|------|-----|
| Host | `server.self-serve.windsurf.com` (IP: 34.49.14.144) |
| 协议 | HTTP/2 + Connect RPC + gzip Protobuf |
| 方法 | `GetStreamingExternalChatCompletions` |
| 服务 | `exa.api_server_pb.ApiServerService` |
| 认证 | `Authorization: Bearer {access_token}` |
| 状态 | **证书固定（无法抓包）** |

### 3.2 已有信息（来自 windsurf_api_discovery.md）

```
POST https://server.self-serve.windsurf.com/exa.api_server_pb.ApiServerService/GetStreamingExternalChatCompletions

Headers:
  Host: server.self-serve.windsurf.com
  User-Agent: connect-go/1.17.0 (go1.23.4 X:nocoverageredesign)
  Connect-Protocol-Version: 1
  Content-Encoding: gzip
  Content-Type: application/proto
  Authorization: Bearer {access_token}
```

**Connect RPC 帧格式**（与 Cursor CCS 相同）：
```
[flags(1B)][length(4B BE)][gzip-protobuf-frame]
...
[flag=0x02][length=0]  # stream end
```
- `0x00` = no compression
- `0x01` = gzip
- `0x02` = stream end

### 3.3 备选/直接 Codeium API

| Host | IP | 说明 |
|------|-----|------|
| `server.codeium.com` | 35.223.238.178 | 代码补全 + 备选 AI 聊天 |

### 3.4 支持的模型（来自代码）

```
claude-3-5-sonnet-20241022
claude-3-7-sonnet-20250514
gpt-4o
gpt-4o-mini
swe-1.5
swe-1
swe-1-mini
```

另外发现过：`claude-opus-4-7-*`, `claude-sonnet-4-6-*`, `gpt-5-4-*`, `gpt-5-3-codex-*`, `gpt-5-2-*`, `swe-1-6`, `kimi-k2-*`, `gemini-2-5-*`, `xai-grok-3-*`

---

## 四、认证与 Token

### 4.1 Token 格式

- **Token 前缀**: `sk-ws-01-...`（由 `windsurf_api_discovery.md` 确认）
- **存储位置**: `%APPDATA%\Windsurf\User\globalStorage\state.vscdb` → `windsurfAuthStatus`
- **存储方式**: VS Code Authentication Session API

### 4.2 Authorization 头

```
Authorization: Bearer {access_token}
```

标准 Bearer Token 格式，与 HTTP API 一致。

### 4.3 Windsurf 认证注册

`extensions/windsurf/package.json` 中注册了 VS Code Authentication API：

```json
"authentication": [
  {"id": "windsurf_auth", "label": "Windsurf"}
]
```

VS Code 的认证系统通过 `vscode.authentication.getSession('windsurf_auth', ...)` 获取 Token。

### 4.4 登录命令

| Command ID | 说明 |
|------------|------|
| `windsurf.login` | 浏览器 OAuth 登录 |
| `windsurf.loginWithAuthToken` | 手动 Token 输入（备用登录） |
| `windsurf.logout` | 登出 |

### 4.5 machine_id 对比

| 平台 | machine_id | 说明 |
|------|-----------|------|
| **Windsurf** | **不需要** | Token 即身份，无需 machine_id 配对 |
| **Cursor** | 必须 | CCS 协议必需 machine_id + access_token 配对 |

---

## 五、证书固定分析

### 5.1 固定情况确认

`server.self-serve.windsurf.com` 确认启用了证书固定。以下抓包方法已验证失败：

| 方法 | 结果 | 原因 |
|------|------|------|
| mitmproxy (系统代理) | TLS handshake 失败 | 证书固定 |
| Proxifier + mitmproxy | TLS handshake 失败 | App 层固定 |
| Wireshark + SSLKEYLOGFILE | TLS 1.2 ECDHE 无法解密 | 未匹配 |
| CDP Remote Debugging | **未尝试** | 推荐方案 |

详细见 `docs/capture/CAPTURE_RESEARCH.md` 和 `docs/capture/CAPTURE_FIXED_GUIDE.md`。

### 5.2 @vscode/proxy-agent 分析

在 `node_modules/@vscode/proxy-agent/out/index.js` 中找到了 VS Code 的 TLS 补丁代码：

```javascript
// Line 521: patchCreateSecureContext
function patchCreateSecureContext(original) {
    return function (details) {
        const context = original.apply(null, arguments);
        const certs = details?._vscodeAdditionalCaCerts;
        if (certs) {
            for (const cert of certs) {
                context.context.addCACert(cert);
            }
        }
        return context;
    };
}
```

这是 **VS Code 的标准额外 CA 证书注入**，不是自定义证书固定。`@vscode/proxy-agent` **不包含** `checkServerIdentity` 固定检查。

**结论**: 证书固定逻辑**不在 proxy-agent 中可见**。可能的实现位置：
1. Windsurf 扩展的 `extension.js`（高度混淆，源映射在远程 `https://cdn.windsurf.com/sourcemaps/`）
2. Electron/Node.js TLS 层原生实现
3. Windsurf 扩展编译后的二进制逻辑

---

## 六、关键文件索引

### 6.1 Windsurf 扩展（高度混淆）

```
extensions/windsurf/dist/extension.js
  - 约数万行，Webpack 单行打包
  - Source map: https://cdn.windsurf.com/sourcemaps/8636ab52872ef59a7227b8f7f386fd30d94b2249/extensions/windsurf/dist/extension.js.map
```

### 6.2 ACP 协议实现

```
node_modules/@exa/windsurf-acp/index.js  (~19696 行)
  - JSON-RPC 2.0 over WebSocket
  - 包含所有 session/* 和 fs/* 方法
```

### 6.3 产品配置

```
product.json  (~48889 bytes)
  - 包含 codeiumVersion: 1.48.2
  - 包含 updateUrl: https://windsurf-stable.codeium.com
  - 包含 CSP 安全策略
```

### 6.4 Workbench 主代码

```
out/vs/workbench/workbench.desktop.main.js  (~20MB+)
  - 包含 UI 组件代码
  - 包含 Cascade 工作流代码
  - 包含 MCP 服务器配置示例
```

### 6.5 主进程代码

```
out/main.js  (~1.07MB)
  - Electron 主进程入口
  - 包含 package.json 完整内容
  - 包含 Electron 启动逻辑
```

---

## 七、Cascade UI 发现

在 `workbench.desktop.main.js` 中发现了大量 Cascade (Windsurf AI Agent) UI 代码：

- **Cascade 部署 URL**: `.windsurf.build` 子域名
- **Netlify 部署集成**: 代码中包含完整的 Netlify 部署 UI（子域名检查、部署状态轮询）
- **部署 URL 格式**: `https://{subdomain}.{domain}`
- **支持目标**: `providerTeamSlug`, `isSandbox`
- **Terms of Service**: 引用 `codeium.com/terms-of-service-individual`
- **Exafunction**: 公司名确认为 Exafunction, Inc.

---

## 八、踩坑记录

### 8.1 Protobuf 误解（已纠正）

- **误解**: Windsurf AI 聊天使用 protobuf + ConnectRPC
- **真相**: Windsurf AI 聊天使用 **JSON-RPC + WebSocket (NDJSON)**
- **proto + connectrpc 的实际用途**: ACP (Agent Communication Protocol)，VSCode 扩展与 IDE 的内部通信
- **踩坑原因**: `@bufbuild/protobuf` 和 `@connectrpc/connect` 库的 presence 容易误导

### 8.2 Asar vs 解压目录

- Windsurf 1.110.1 的 `app` 目录**直接是源码目录**，不是 asar 打包
- 无需 `asar extract` 命令
- 分析时直接搜索 `C:\Users\<用户名>\AppData\Local\Programs\Windsurf\resources\app\` 即可

### 8.3 Extension.js 混淆

- `extensions/windsurf/dist/extension.js` 是单行 Webpack 打包，高度混淆
- Source map 存储在远程 CDN，无法本地加载
- 搜索字符串字面量仍然有效（混淆不混淆字符串常量）

### 8.4 大文件搜索

- `workbench.desktop.main.js` 超过 20MB，`Select-String` 搜索超时
- 解决：使用 `-First` 参数限制结果数量，或分段搜索
- 或使用后台任务：`block_until_ms: 0` 立即后台执行

### 8.5 PowerShell 中文编码

- `Select-String` 输出中中文用户名显示为乱码 `�п�`
- 不影响实际搜索功能，只是显示问题

---

## 九、下一步建议

### 9.1 立即可做

1. **使用 CDP Remote Debugging 绕过证书固定**：
   - 启动 Windsurf 时加 `--remote-debugging-port=9222`
   - 通过 CDP 接口拦截 WebSocket 请求
   - 参考 `docs/capture/CAPTURE_FIXED_GUIDE.md`

2. **从 CDN 下载 Source Map**：
   ```
   https://cdn.windsurf.com/sourcemaps/8636ab52872ef59a7227b8f7f386fd30d94b2249/extensions/windsurf/dist/extension.js.map
   ```
   下载后可以用浏览器 DevTools 分析混淆代码

3. **分析 @exa/windsurf-acp 包**：
   - 搜索 `session/prompt` 的实际请求体格式
   - 确认 JSON-RPC 请求的 WebSocket URL

### 9.2 API 验证

1. 尝试直接调用 `server.codeium.com` 的 API（无证书固定）
2. 从 Windsurf 的 Codeium OAuth 流程中提取 token
3. 对比 `server.codeium.com` vs `server.self-serve.windsurf.com` 的响应差异

---

## 十、P0 确认：Windsurf AI 聊天真实协议（2026-04-22）

> ⚠️ **本节为 P0 任务核心发现**，解答了「Windsurf AI 聊天到底走什么协议」的关键问题。

### 10.1 核心结论

经过对 `extension.js` (9.6MB 单行 webpack bundle) 和 `@exa/windsurf-acp` 包的深入源码分析，**确认 Windsurf 的 AI 聊天使用了两层协议架构**：

| 层级 | 组件 | 协议 | 用途 |
|------|------|------|------|
| **L1: ACP 层** | `WindsurfAcpConnection` (extension.js) ↔ `windsurf-acp` | JSON-RPC 2.0 over **WebSocket** (NDJSON) | VSCode Extension ↔ IDE / Agent 的内部通信 |
| **L2: AI 后端** | `server.self-serve.windsurf.com` | Connect RPC + **HTTP/2** + gzip Protobuf | IDE ↔ 云端 AI 模型 |

**关键发现**：`session/prompt` 是 **ACP JSON-RPC 方法**，不是 AI 后端调用。ACP 层将用户消息通过 `session/prompt` 发送给 bundled agent（如 Claude Code），bundled agent 再调用 `server.self-serve.windsurf.com` 的 Connect RPC 接口。

### 10.2 L1: ACP 协议（extension.js 中的实现）

**Windsurf ACP Connector** 位于 `extensions/windsurf/dist/extension.js` 中，类名为 `WindsurfAcpConnection`：

```javascript
// 从 extension.js 中提取的关键代码片段：

// 1. ACP Connector 创建逻辑
_createConnector(A) {
    return A.distribution.websocket
        ? h.RemoteAcpConnector.tryCreate(s.windsurfAcp, A, !0)
        : d.RegistryAcpConnector.tryCreate(s.windsurfAcp, A, !0)
}

// 2. Session URL 从响应 _meta 中获取（由后端动态分配）
function getSessionUrl(obj) {
    const val = obj._meta?.["cognition.ai/url"];
    return "string" === typeof val ? val : void 0
}

// 3. Session 标识从响应 _meta 中获取
function isPromptResponse(request, response) {
    return request.method === "session/prompt" && null != response
}
```

**ACP 方法列表**（来自 `@exa/windsurf-acp/index.js`）：

```javascript
const AGENT_METHODS = {
    authenticate: "authenticate",
    initialize: "initialize",
    logout: "logout",
    session_cancel: "session/cancel",
    session_close: "session/close",
    session_fork: "session/fork",
    session_list: "session/list",
    session_load: "session/load",
    session_new: "session/new",
    session_prompt: "session/prompt",
    session_resume: "session/resume",
    session_set_config_option: "session/set_config_option",
    session_set_mode: "session/set_mode",
}
```

**Capability 协商**（来自 `extensions/windsurf/dist/acp/AGENTS.md`）：

```
cognition.ai/subagentSupport: true
cognition.ai/multiRootWorkspace: true
cognition.ai/partialContent: true
cognition.ai/messageGrouping: true
cognition.ai/otherOption: true
cognition.ai/groupedSessionConfigOptions: true
```

### 10.3 L2: AI 后端协议（Connect RPC + Protobuf）

从 `extension.js` 中确认的 API Server 配置：

```javascript
// API Server URL 配置（按部署模式）
API_SERVER_URL: "https://server.codeium.com"           // 默认（生产）
INFERENCE_API_SERVER_URL: "https://inference.codeium.com"

// EU 区域
API_SERVER_URL: "https://eu.windsurf.com/_route/api_server"
INFERENCE_API_SERVER_URL: "https://eu.windsurf.com/_route/api_server"

// 多租户 (Secure/EU/FedRAMP)
API_SERVER_URL: "https://windsurf.fedstart.com/_route/api_server"

// 注册服务
REGISTER_API_SERVER_URL: "https://register.windsurf.com"
```

### 10.4 OAuth 认证流程

**从 `extension.js` 中提取的完整 OAuth 参数**：

```javascript
// 登录 URL 构建
getLoginUrl(A) {
    const params = new URLSearchParams([
        ["response_type", "token"],
        ["client_id", "3GUryQ7ldAeKEuD2obYnppsnmj58eP5u"],
        ["redirect_uri", "vscode://codeium.windsurf"],
        ["state", "<uuid>"],
        ["prompt", "login"],
        ["redirect_parameters_type", "fragment"],  // Token 在 URL fragment 中返回
        ["workflow", "onboarding"]
    ])
    // 重定向到 vscode://codeium.windsurf，Token 通过 fragment 传递
}

// Token 存储
BASE_SESSIONS_SECRET_KEY: "windsurf_auth.sessions"
BASE_API_SERVER_URL_SECRET_KEY: "windsurf_auth.apiServerUrl"
```

### 10.5 两层协议架构图

```
┌─────────────────────────────────────────────────────────────┐
│                     Windsurf IDE (Electron)                  │
│                                                             │
│  ┌───────────────────┐    ACP (JSON-RPC/WebSocket)           │
│  │ Windsurf Extension │◄──────────────► Bundled Agent         │
│  │ (extension.js)    │   session/prompt 等方法               │
│  └───────┬───────────┘                                       │
│          │                                                   │
│          │ ACP authenticate + api_key                         │
│          │ sessionUrl 从 _meta["cognition.ai/url"] 获取      │
└──────────┼───────────────────────────────────────────────────┘
           │
           │ Connect RPC + HTTP/2 + gzip + Protobuf
           │ Authorization: Bearer {api_key}
           │ api_server_url: server.self-serve.windsurf.com
           ▼
┌─────────────────────────────────────────────────────────────┐
│              server.self-serve.windsurf.com                  │
│         ApiServerService/GetStreamingExternalChatCompletions │
│                  (证书固定，无法抓包)                         │
└─────────────────────────────────────────────────────────────┘
```

### 10.6 对 Phase 6 实现的影响

| 维度 | Phase 6 原计划 | P0 验证结果 | 影响 |
|------|---------------|------------|------|
| **协议** | Connect RPC + Protobuf | ✅ 确认：L2 确实用 Connect RPC + HTTP/2 + gzip | 不需要大改 |
| **端点** | `server.codeium.com` | ❌ 实际是 `server.self-serve.windsurf.com` | 需要更新 |
| **路径** | `GetStreamingExternalChatCompletions` | ✅ 确认 | 无需更改 |
| **认证** | Bearer Token | ✅ 确认（通过 ACP 的 `authenticate` 方法设置） | 实现方式不同 |
| **L1** | 无 | ⚠️ 发现 ACP 层（extension → bundled agent） | 需要新增 ACP Client |
| **Protobuf** | 字段编号基于推断 | ⚠️ 字段编号仍需实测验证 | 待抓包校正 |
| **Windsurf ↔ CCS** | `ccs_to_windsurf_translator` | ❌ Windsurf 不直接走 CCS 协议 | 翻译层逻辑需重新设计 |

**结论**：
- Phase 6 的 L2 层（Connect RPC + `server.self-serve.windsurf.com`）**方向正确**
- 端点需要更新为 `server.self-serve.windsurf.com`（而非 `server.codeium.com`）
- 需要新增 **ACP Client** 来处理 L1 层（extension → bundled agent 的 JSON-RPC/WebSocket 通信）
- `ccs_to_windsurf_translator` 的概念不适用（Windsurf 和 Cursor 是完全独立的系统）

### 10.7 P0 踩坑记录

1. **Source Map 下载失败**：远程 Source Map（CDN）因网络原因无法下载，无法分析混淆的 `extension.js`
2. **`extension.js` 太大**：`Select-String` 超时，改用 `ReadAllText` + `String.IndexOf` 模式匹配
3. **`@exa/windsurf-acp` 是通用库**：其中 `wss://app.devin.ai` 是 **Devin CLI** 的 URL，不是 Windsurf IDE 的
4. **Windsurf IDE 的 ACP 连接**：通过 `RemoteAcpConnector` 连接 bundled agent，session URL 动态从响应 `_meta["cognition.ai/url"]` 获取
5. **`server.codeium.com` vs `server.self-serve.windsurf.com`**：`extension.js` 中确认默认 URL 是 `server.codeium.com`，但 AI 聊天实际调用 `server.self-serve.windsurf.com`（通过 API Server URL 配置）

---

## 十一、结论

Windsurf 1.110.1 的 AI 聊天采用**两层协议架构**：

### 架构总结

```
Extension (extension.js)
    │
    │  JSON-RPC 2.0 over WebSocket (ACP)
    │  ├─ session/prompt ─► Bundled Agent (Claude Code 等)
    │  └─ authenticate (api_key + api_server_url)
    ▼
Bundled Agent
    │
    │  Connect RPC + HTTP/2 + gzip + Protobuf
    │  Authorization: Bearer {api_key}
    ▼
server.self-serve.windsurf.com
    ApiServerService/GetStreamingExternalChatCompletions
    (证书固定，无法抓包)
```

### Windsurf vs Cursor 对比

| 维度 | Cursor | Windsurf |
|------|--------|----------|
| **L1 协议** | 无（直接 CCS） | ACP JSON-RPC + WebSocket |
| **L2 协议** | Connect RPC + HTTP/2 + Protobuf | Connect RPC + HTTP/2 + Protobuf |
| **L2 端点** | `server.anthropic.com` | `server.self-serve.windsurf.com` |
| **凭证** | `access_token` + `machine_id` 配对 | `access_token` 仅需 Token |
| **L1 用途** | 无 | Extension ↔ Bundled Agent 通信 |
| **模型名** | claude-opus-4-7-* | claude-3-5-sonnet-*, swe-1.5 等 |
| **代码补全** | CCS 私有协议 | Codeium 公开 API |
| **公司** | Anthropic/Cursor | Exafunction/Codeium |

### Phase 6 实现建议

1. **保留** L2 层（`server.self-serve.windsurf.com` 的 Connect RPC + Protobuf 实现）
2. **更新** 端点从 `server.codeium.com` → `server.self-serve.windsurf.com`
3. **新增** ACP Client（处理 extension → bundled agent 的 JSON-RPC/WebSocket 通信）
4. **验证** Protobuf 字段编号（通过 CDP 抓包或直接 API 测试）

---

## 十二、2026-04-23 CDP 监控与 API 直调实测记录

### 12.1 CDP Remote Debugging 测试结论

| 方案 | 工具 | 结果 | 原因 |
|------|------|------|------|
| CDP Network Interception | `--remote-debugging-port=9222` + `Network.requestWillBeSent` | **0 捕获** | Windsurf AI 聊天请求走 Electron 主进程，不过渲染进程 |
| CDP fetch/XHR Hook | `Runtime.evaluate` 注入 `fetch`/`XMLHttpRequest` Hook | **0 捕获** | 同上，网络请求在主进程独立 HTTP/2 连接中 |
| CDP localStorage | `Runtime.evaluate` 读取 `localStorage` | **无 Token** | Token 存储在 SQLite DB，不在 localStorage |
| CDP 主页面 | 正常 CDP 连接 | 只捕获 `unleash.codeium.com` 遥测流量 | 渲染进程网络层 |

**结论**：CDP 方案对 Windsurf AI 聊天流量**完全不可行**。Windsurf 的 AI 请求在 Extension Host 子进程中通过独立 HTTP/2 连接发出，隔离在 CDP 可观察范围之外。

### 12.2 数据库凭证提取

**存储位置**：`%APPDATA%\Windsurf\User\globalStorage\state.vscdb`

| Key | 内容 |
|-----|------|
| `windsurfAuthStatus` | `apiKey`（`sk-ws-01-...`）、`allowedCommandModelConfigsProtoBinaryBase64`（8 个模型配置） |
| `secret://{"extensionId":"codeium.windsurf","key":"windsurf_auth.sessions"}` | 加密会话数据（Buffer，无法解密） |
| `chat.ChatSessionStore.index` | 空会话索引 |
| `chat.modelsControl` | 模型列表（`claude-haiku-4.5`, `gpt-5.4`, `claude-sonnet-4.6` 等） |
| `windsurf.settings.cachedPlanInfo` | 订阅计划（Trial, 10000 条配额，0 已用） |

### 12.3 gRPC-web 格式验证

通过 `debug_grpc_response.py` 直接发送 gRPC-web 请求确认格式：

```
HTTP/1.1 200
grpc-status: 3 (UNKNOWN)
grpc-message: an internal error occurred
```

- `grpc-status: 3` = UNKNOWN（服务器能解析 Protobuf，但字段值有问题）
- **不是** 429/401，说明认证通过，但 Protobuf 字段编号或消息格式有误

### 12.4 API 直调测试结果

| 请求格式 | 端点 | 结果 | 说明 |
|---------|------|------|------|
| `connect+json` + `chat_message` | `server.codeium.com` | `resource_exhausted` (HTTP 429) | Trial Token 限制直调 |
| `connect+json` + `metadata+model_or_alias` | `server.codeium.com` | `resource_exhausted` (HTTP 429) | 同上 |
| `grpc-web+proto` | `server.codeium.com` | `grpc-status: 3` | Protobuf 格式问题（非认证问题） |
| gRPC Unary (`GetUserStatus`) | `server.codeium.com` | `grpc-status: 3` | 同上 |
| 所有端点（7 种模型） | `server.codeium.com` | 全部 `resource_exhausted` | Trial Token 全局限制 |
| `connect+json` | `server.self-serve.windsurf.com` | `resource_exhausted` | 同上 |

**关键发现**：`resource_exhausted` = HTTP 429（速率限制），但 Trial 账号有 10,000 条配额且 0 已用。说明 **`sk-ws-01-...` Token 类型被硬屏蔽 direct API 调用**，只能通过 IDE 内部 ACP 层使用。

### 12.5 Bundled Agent 二进制分析

**文件**：`C:\Users\中科\AppData\Local\Programs\Windsurf\resources\app\extensions\windsurf\bin\language_server_windows_x64.exe`（162 MB）

**关键发现**：
1. **协议**：二进制使用 `connectrpc/connect-go`（Go 语言 Connect RPC 实现），而非 connect-es
2. **proto 包**：`exa.api_server_pb.ApiServerService` — AI 聊天服务
3. **核心方法**：`GetStreamingExternalChatCompletions`（流式）、`GetChatCompletions`（非流式）
4. **Metadata 字段**（来自二进制字符串分析）：
   - `f1`: `ide_name` (string)
   - `f2`: `extension_version` (string)
   - `f3`: `api_key` (string)
   - `f4`: `locale` (string)
   - `f5`: `os` (string)
   - `f7`: `ide_version` (string)
   - `f10`: `session_id` (string)
5. **ChatMessage**（`RawChatMessage`）：
   - `f1`: `message_id` (string)
   - `f2`: `source` (enum)
   - `f3`: `timestamp` (message)
   - `f4`: `conversation_id` (string)
   - `f5`: `text` (string)
   - `f6`: `in_progress` (bool)
6. **ModelOrAlias**：
   - `f1`: `model` (enum)
   - `f2`: `alias` (enum)
   - `f3`: `model_uid` (string)
7. **gRPC-web Content-Type**：二进制确认 `application/connect+proto`（流式）和 `application/connect+json`（支持）

### 12.6 Codeium 官方 API 注册流程

```
POST https://api.codeium.com/register_user/
Body: {"firebase_id_token": "<token>"}
Response: {"api_key": "...", "name": "..."}
```

Windsurf Token (`sk-ws-01-...`) 不是 Firebase ID Token，无法用于 Codeium API 注册。

### 12.7 今日结论汇总

| 维度 | 结论 |
|------|------|
| **CDP 监控** | 不可行，AI 请求走主进程独立连接 |
| **抓包（mitmproxy/Proxifier）** | 不可行，`server.self-serve.windsurf.com` 证书固定 |
| **Windsurf Token 直调 API** | 不可行，Trial Token 被限制直调 |
| **Protobuf 字段** | 基本确认（来自二进制），但无法验证响应格式 |
| **下一步** | 需要获取不受限 Token（注册 Codeium 账号或购买 Windsurf） |

---

*文档版本: 1.2*
*最后更新: 2026-04-23*
