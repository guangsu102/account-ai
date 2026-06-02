# Windsurf app.asar 解压分析任务

> **任务类型**: 代码逆向分析
> **执行者**: 其他 Agent（需在 Windows 本地执行）
> **文档版本**: v1.0
> **创建日期**: 2026-04-22

---

## 一、任务背景

### 1.1 为什么需要分析 app.asar

Windsurf 是一个基于 Electron 框架的桌面应用。其所有前端代码（HTML/CSS/JS）、二进制资源、静态配置均被打包进 `app.asar` 文件中。

我们需要分析 app.asar 的原因：

1. **核心障碍**：Windsurf 的 AI 聊天 API（`server.self-serve.windsurf.com`）启用了**证书固定（Certificate Pinning）**，所有网络层抓包方案（mitmproxy、Proxifier、Wireshark）均已实测失败，无法看到真实的请求/响应格式。

2. **目标**：从打包后的源代码中提取：
   - API 端点 URL（完整路径和参数格式）
   - 请求头（Headers）结构
   - 请求体格式（JSON / Protobuf / 其他）
   - protobuf schema 定义（字段名、字段编号）
   - 证书固定的公钥/指纹（可用于后续绕过）
   - WebSocket 连接配置（如果有）

3. **已有信息**（仅供参考，不能作为开发依据）：
   - Token 已提取：`sk-ws-01-...`
   - AI API 域名：`server.self-serve.windsurf.com`
   - 推测协议：Connect RPC（protobuf）
   - 模型名：`claude-opus-4-7-*`, `claude-sonnet-4-6-*` 等

### 1.2 文档与工具现状

| 文档 | 路径 | 说明 |
|------|------|------|
| Windsurf API 调研 | `docs/windsurf_api_discovery.md` | 抓包失败记录、已提取凭证 |
| 抓包研究 | `docs/capture/CAPTURE_RESEARCH.md` | 所有抓包方法及失败原因 |
| 抓包指南 | `docs/capture/CAPTURE_FIXED_GUIDE.md` | 工具配置参考 |
| 执行计划 | `docs/execution_plan.md` | 整体项目计划 |

**注意**：以上文档均不能替代直接分析源码。源码中的信息是唯一可信的 ground truth。

---

## 二、环境准备

### 2.1 前置条件

- 操作系统：Windows
- 已安装：Node.js（`npx` 命令可用）
- Windsurf 已安装：`%LOCALAPPDATA%\Windsurf\resources\app.asar` 存在
- 网络：可访问 GitHub（下载 asar 全局包）

### 2.2 安装 asar 工具

在任意终端执行（全局安装，一次性）：

```bash
npm install -g asar
```

验证安装成功：

```bash
asar --version
```

---

## 三、提取 app.asar

### 3.1 定位文件

路径：

```
C:\Users\<你的用户名>\AppData\Local\Windsurf\resources\app.asar
```

注意：`AppData` 是隐藏文件夹，需要确保文件浏览器显示隐藏文件，或者直接在资源管理器地址栏粘贴完整路径。

### 3.2 解压操作

创建工作目录并解压：

```bash
# 创建工作目录
mkdir %USERPROFILE%\windsurf_asar_extract
cd %USERPROFILE%\windsurf_asar_extract

# 解压 app.asar
asar extract "C:\Users\<你的用户名>\AppData\Local\Windsurf\resources\app.asar" .
```

解压完成后，当前目录下会生成大量文件，包括：
- `.js` 文件（渲染进程和主进程代码）
- `.html` 文件
- `.json` 文件（配置、manifest）
- `pb/` 或类似目录（protobuf 编译产物）
- `node_modules/` 依赖

### 3.3 目录结构参考

解压后的典型结构：

```
%USERPROFILE%\windsurf_asar_extract\
├── app.asar.unpacked\         # 大文件资源（图片、字体等）
├── app\
│   ├── background.js          # 主进程入口
│   ├── renderer\              # 渲染进程代码
│   ├── offscreen\
│   └── vendor\
├── package.json
└── ...
```

---

## 四、核心搜索任务

### 4.1 优先级 P0：必须找到

#### 4.1.1 AI API 端点搜索

**搜索关键词**（在所有 `.js` 和 `.json` 文件中全文搜索）：

| 关键词 | 目的 |
|--------|------|
| `server.self-serve.windsurf.com` | 找到 AI API 的完整 URL |
| `GetStreamingExternalChatCompletions` | 找到 chat completions 方法名 |
| `ExternalChatCompletions` | 同上 |
| `wandsurf` | 拼写变体 |
| `ChatMessage` | protobuf 消息类型名 |

搜索命令（PowerShell）：

```powershell
# 在解压目录中递归搜索
Get-ChildItem -Recurse -Include *.js,*.json | Select-String "server.self-serve" | Select-Object -First 50 Path,LineNumber,Line
```

#### 4.1.2 protobuf 相关文件

**搜索关键词**：

| 关键词 | 目的 |
|--------|------|
| `syntax = "proto3"` | protobuf 文件 |
| `import "google/protobuf/` | protobuf 依赖 |
| `option go_package` | protobuf 包定义 |
| `.proto` | 文件扩展名 |
| `any.pb` | Any 类型使用 |

**注意**：Electron app 中 proto 文件通常以 `.pb.js` 或 `.pb` 形式存在（预编译为 JavaScript），而不是原始 `.proto` 文件。需要搜索：

```powershell
Get-ChildItem -Recurse -Include *.pb,*.pb.js,*.js | Select-String "syntax.*proto3" | Select-Object -First 30 Path
```

#### 4.1.3 证书固定相关

**搜索关键词**：

| 关键词 | 目的 |
|--------|------|
| `createSecureContext` | TLS 安全上下文 |
| `TLSSocket` | TLS 证书验证 |
| `certificate` | 证书相关 |
| `pin` / `pinning` | 固定相关 |
| `checkServerIdentity` | 自定义证书校验 |
| `forge` | 证书伪造库（可能用于自定义 pinning） |
| `httpsAgent` | HTTPS Agent 配置 |

### 4.2 优先级 P1：尽量找到

#### 4.2.1 API 请求构造

搜索 Windsurf 如何发起 AI API 请求：

| 关键词 | 目的 |
|--------|------|
| `fetch` | fetch API 调用 |
| `XMLHttpRequest` | XHR 调用 |
| `protobuf` | protobuf 编码 |
| `buffer` / `Buffer` | 二进制数据处理 |
| `Uint8Array` | 二进制数组 |
| `btoa` / `atob` | Base64 编码 |

#### 4.2.2 Token 使用方式

搜索 Token 如何附加到请求：

| 关键词 | 目的 |
|--------|------|
| `Authorization` | 认证头 |
| `Bearer` | Bearer Token 格式 |
| `api_key` | API Key 参数 |
| `x-api-key` | 自定义 Header |
| `Authorization: Bearer` | 完整认证格式 |

### 4.3 优先级 P2：找到更好

#### 4.3.1 WebSocket 相关

| 关键词 | 目的 |
|--------|------|
| `WebSocket` | WebSocket 连接 |
| `ws://` / `wss://` | WebSocket URL |
| `connect` | 流式连接 |

#### 4.3.2 请求/响应类型定义

| 关键词 | 目的 |
|--------|------|
| `interface` | TypeScript 接口 |
| `type Chat` | 类型定义 |
| `ChatRequest` | 请求类型 |
| `ChatResponse` | 响应类型 |

---

## 五、输出要求

### 5.1 必须输出的内容

对于每一个找到的关键文件，必须记录：

```
文件名: <相对路径>
文件大小: <字节数>
关键代码片段: <至少 20 行相关代码，含行号>
说明: <这段代码做什么>
```

### 5.2 必须输出的汇总表

完成所有搜索后，输出以下汇总信息：

#### 5.2.1 API 端点汇总

| 方法 | 端点 | 功能 |
|------|------|------|
| POST | `https://server.self-serve.windsurf.com/...` | AI 聊天补全（待确认） |

#### 5.2.2 protobuf Schema（如果有）

```
文件名: xxx.proto
内容:
--- proto 文件完整内容 ---
```

#### 5.2.3 请求格式推断

| 字段 | 类型 | 示例值 | 来源 |
|------|------|--------|------|
| model | string | "claude-opus-4-7-20250505" | 代码中发现 |

#### 5.2.4 证书固定信息（如果有）

```
公钥指纹: <找到的内容>
绕过方法: <是否找到绕过逻辑>
```

### 5.3 输出位置

所有分析结果输出到：

```
docs/capture/asar_analysis.md
```

格式参考本文档的章节结构。

---

## 六、注意事项

1. **代码混淆**：Electron app 通常会对代码进行混淆（uglify、webpack bundle）。变量名可能是单字母（如 `e`、`t`、`n`），但字符串字面量（API 端点、方法名）不会被混淆，搜索字符串字面量是最有效的方法。

2. **bundle 文件**：代码通常打包成一个大 JS 文件（几 MB），不要试图手动阅读整个文件。使用 `Select-String` 搜索关键词，然后在具体位置附近查看上下文。

3. **Windsurf 版本**：不同版本的 Windsurf 可能 API 实现不同。请在输出中注明 Windsurf 版本号。查看版本号：

   ```
   %LOCALAPPDATA%\Windsurf\resources\app.asar\package.json
   ```

4. **Node_modules**：vendor 依赖（node_modules 内）通常不是分析重点，优先看 `app\` 目录下的代码。

5. **Protocol Buffer**：如果代码使用了 protobuf，找 `*.pb.js` 文件，通常在 vendor 目录下。这些是预编译的 protobuf Runtime，schema 定义可能在注释中或独立文件中。

---

## 七、快速开始命令汇总

```powershell
# 1. 安装 asar 工具
npm install -g asar

# 2. 创建工作目录
mkdir %USERPROFILE%\windsurf_asar_extract
cd %USERPROFILE%\windsurf_asar_extract

# 3. 解压
asar extract "C:\Users\<用户名>\AppData\Local\Windsurf\resources\app.asar" .

# 4. 查看 Windsurf 版本
Get-Content package.json | ConvertFrom-Json | Select-Object version

# 5. 搜索 AI API 域名
Get-ChildItem -Recurse -Include *.js,*.json | Select-String "server.self-serve.windsurf.com" | Select-Object -First 20 Path,LineNumber,Line

# 6. 搜索 Connect RPC 方法名
Get-ChildItem -Recurse -Include *.js,*.json | Select-String "GetStreamingExternalChatCompletions" | Select-Object -First 20 Path,LineNumber,Line

# 7. 搜索 protobuf 定义
Get-ChildItem -Recurse -Include *.js,*.json | Select-String "syntax.*proto3" | Select-Object -First 10 Path,LineNumber,Line

# 8. 搜索证书相关
Get-ChildItem -Recurse -Include *.js | Select-String "createSecureContext|checkServerIdentity" | Select-Object -First 20 Path,LineNumber,Line

# 9. 搜索 Authorization
Get-ChildItem -Recurse -Include *.js | Select-String "Authorization.*Bearer" | Select-Object -First 20 Path,LineNumber,Line
```

---

## 八、成功标准

任务成功的标志：

1. ✅ 找到了 `server.self-serve.windsurf.com` 的完整 API 路径
2. ✅ 找到了请求的 Headers 结构
3. ✅ 找到了请求体格式（至少知道是 JSON 还是 Protobuf）
4. ✅ 找到了 protobuf schema 定义（如果有）
5. ✅ 以上内容输出到 `docs/capture/asar_analysis.md`

如果以上 5 条全部找到，Windsurf API 代理就可以基于此开发了。
