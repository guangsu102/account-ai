# 产品需求文档 (PRD)：多平台 AI 账号池 API 分发中台

> 一期支持 **Cursor** + **Windsurf** 双平台账号池运营。
> - Cursor：基于 [kaitranntt/ccs](https://github.com/kaitranntt/ccs) v7.66+ 逆向工程协议，OpenAI 兼容 API 转发
> - Windsurf：无公开聊天 API，需逆向 Windsurf IDE 插件协议（Phase 2.8）
> 继承原多平台 RPA 注册架构，新增**凭证池运营**能力，实现"注册 → 入池 → 转发 → 自动刷新"的完整生命周期闭环。

---

## 一、产品定位与核心价值

**产品定位**：一个以 **Cursor + Windsurf 双平台账号池运营** 为核心、可持续交付 AI 代码补全 API 能力的分发中台。

**核心链路**：

```
┌──────────────────────── Cursor ─────────────────────────┐
│ 下游 OpenAI 兼容请求                                       │
│     → Master 账号池调度（选一个健康 Cursor 账号）           │
│     → CCS 协议转发层（protobuf 编码 → HTTP/2）            │
│     → Cursor 官方 API (api2.cursor.sh)                    │
│     → 响应解码（protobuf → SSE/JSON）→ 返回下游            │
└──────────────────────────────────────────────────────────┘

┌─────────────────────── Windsurf ────────────────────────┐
│ 下游 OpenAI 兼容请求                                       │
│     → Master 账号池调度（选一个健康 Windsurf 账号）        │
│     → Windsurf gRPC/Protobuf 转发                        │
│     → JSON 响应 → 流式 SSE → 返回下游                      │
└──────────────────────────────────────────────────────────┘
```

**与原 RPA 注册系统的关系**：
- RPA 注册系统：**生产端** —— 负责批量制造双平台成品账号，并将凭证存入对应账号池
- API 分发系统：**运营端** —— 负责管理账号池生命周期，对外提供稳定的 AI API 服务
- 两者合一，构成完整的"产-销-运营"闭环

---

## 二、IDE 插件三路路由劫持模式

> ⚠️ **核心扩展**：Cursor IDE 插件劫持模式支持**三路可配置路由**，可灵活指定劫持后的请求转发目标云端（Cursor 或 Windsurf）。Windsurf IDE **仅支持 Windsurf 云端**，不支持跨平台。

### 2.1 三路路由总览

| 路由编号 | 来源 | 转发目标 | 是否跨平台 | 说明 |
|:-------:|------|---------|:---------:|------|
| **路由 A** | Cursor IDE 插件 | **Cursor 云端** (api2.cursor.sh) | ❌ 否 | 原生 CCS 协议直传，最稳定 |
| **路由 B** | Cursor IDE 插件 | **Windsurf 云端** (server.codeium.com) | ✅ 是 | CCS → gRPC 协议转换，Phase 2.8 后支持 |
| **路由 C** | Windsurf IDE 插件 | **Windsurf 云端** (server.codeium.com) | ❌ 否 | 原生 gRPC 直传，Phase 2.8 后支持 |

### 2.2 路由 A：Cursor IDE → Cursor 云端

```
Cursor IDE（已安装插件）
        │
        ▼ 插件拦截 CCS 请求（HTTPS 转发到服务器）
┌──────────────────────────────────────────────────────────┐
│  /ide/chat/completions?target=cursor                     │
│      │                                                  │
│      ▼ QuotaMiddleware（Phase 6：API-Key 校验）        │
│      │                                                  │
│      ▼ credential_replacer.py                           │
│      │ 替换 Authorization + x-cursor-checksum headers   │
│      │ 从 cursor_account_pool 选取健康账号               │
│      │ protobuf body 原样透传                           │
│      ▼                                                  │
│  executor.py (HTTP/2 CCS 转发)                         │
│      ▼                                                  │
│  api2.cursor.sh (Cursor 官方)                          │
│      ▼                                                  │
│  stream_parser.py → 流式 SSE                            │
└──────────────────────────────────────────────────────────┘
        │
        ▼
Cursor IDE（正常渲染 AI 输出，感知不到中转）
```

- **路由模式**：`target=cursor`（默认）
- **协议处理**：CCS protobuf → HTTP/2 → Cursor 官方，body 原样透传，无需格式转换
- **凭证替换**：从 `cursor_account_pool` 选健康账号，替换 Authorization + checksum headers
- **适用场景**：最稳定路径，官方 CCS 协议完全一致，无兼容性风险

### 2.3 路由 B：Cursor IDE → Windsurf 云端（跨平台）

```
Cursor IDE（已安装插件）
        │
        ▼ 插件拦截 CCS 请求（HTTPS 转发到服务器）
┌──────────────────────────────────────────────────────────┐
│  /ide/chat/completions?target=windsurf                  │
│      │                                                  │
│      ▼ QuotaMiddleware（Phase 6：API-Key 校验）         │
│      │                                                  │
│      ▼ CCS-to-Windsurf 格式转换层                        │
│      │  CCS protobuf → Windsurf gRPC 请求格式           │
│      │  OpenAI 消息格式 → Codeium 消息格式               │
│      ▼                                                  │
│  credential_replacer.py                                  │
│      │ 从 windsurf_account_pool 选取健康账号            │
│      │ 替换 Windsurf access_token                       │
│      ▼                                                  │
│  windsurf_client.py (HTTP/gRPC 调用)                    │
│      ▼                                                  │
│  server.codeium.com (Windsurf 官方)                    │
│      ▼                                                  │
│  Windsurf 响应 → OpenAI SSE 格式转换 → 流式 SSE        │
└──────────────────────────────────────────────────────────┘
        │
        ▼
Cursor IDE（正常渲染 AI 输出，使用 Windsurf AI 能力）
```

- **路由模式**：`target=windsurf`
- **协议处理**：CCS protobuf → 解码 → **转换为 Windsurf gRPC/Protobuf 格式** → Windsurf 官方
- **消息转换**：CCS role/tool/reasoning → Codeium protocol schema（Phase 2.8 实现）
- **凭证替换**：从 `windsurf_account_pool` 选健康账号，替换 Windsurf access_token
- **适用场景**：利用 Windsurf 更宽松的限制，为 Cursor 用户提供额外 AI 能力
- **依赖**：Phase 2.8（ Windsurf 协议实现）完成

### 2.4 路由 C：Windsurf IDE → Windsurf 云端

```
Windsurf IDE（已安装插件）
        │
        ▼ 插件拦截 gRPC/HTTP 请求（HTTPS 转发到服务器）
┌──────────────────────────────────────────────────────────┐
│  /windsurf/chat/completions                              │
│      │                                                  │
│      ▼ QuotaMiddleware（Phase 6：API-Key 校验）         │
│      │                                                  │
│      ▼ credential_replacer.py                            │
│      │ 从 windsurf_account_pool 选取健康账号            │
│      │ 替换 Windsurf access_token                       │
│      │ gRPC body 原样透传（或轻度转换）                │
│      ▼                                                  │
│  windsurf_client.py (HTTP/gRPC 调用)                    │
│      ▼                                                  │
│  server.codeium.com (Windsurf 官方)                     │
│      ▼                                                  │
│  Windsurf 响应 → OpenAI SSE 格式转换 → 流式 SSE        │
└──────────────────────────────────────────────────────────┘
        │
        ▼
Windsurf IDE（正常渲染 Cascade AI 输出，感知不到中转）
```

- **路由模式**：固定路由（无 target 参数，Windsurf 插件仅能访问 Windsurf 云端）
- **协议处理**：gRPC protobuf → Windsurf 官方，body 原样透传
- **凭证替换**：从 `windsurf_account_pool` 选健康账号，替换 Windsurf access_token
- **适用场景**：Windsurf 用户使用 Windsurf 官方 AI，无跨平台需求
- **依赖**：Phase 2.8（ Windsurf 协议实现）完成

### 2.5 路由配置与选择策略

**路由配置方式**（API-Key 维度）：

```sql
ALTER TABLE api_keys ADD COLUMN routing_mode VARCHAR(20) DEFAULT 'cursor';
-- 'cursor'   — 路由 A：Cursor IDE → Cursor 云端
-- 'windsurf' — 路由 B：Cursor IDE → Windsurf 云端
-- 'auto'     — 路由 C：按插件来源自动选择（Cursor插件走A/B，Windsurf插件走C）
```

**插件端请求时携带路由参数**：

| 场景 | 插件请求路径 | 说明 |
|------|------------|------|
| Cursor IDE → Cursor 云端 | `POST /ide/chat/completions?target=cursor` | 插件默认携带 `target=cursor` |
| Cursor IDE → Windsurf 云端 | `POST /ide/chat/completions?target=windsurf` | 插件携带 `target=windsurf`（需账号池有 Windsurf 额度） |
| Windsurf IDE → Windsurf 云端 | `POST /windsurf/chat/completions` | Windsurf 插件，固定路由到 Windsurf 云端 |

**路由 B（跨平台）的限制条件**：
- 必须配置 `api_keys.routing_mode = 'windsurf'` 或显式传递 `target=windsurf`
- 插件端可展示可选的 Windsurf 云端切换按钮，由用户自行选择
- 建议优先使用路由 A（Cursor 云端），路由 B 作为增强能力

### 2.6 三路路由模块归属

| 模块 | 路由 A | 路由 B | 路由 C |
|------|:------:|:------:|:------:|
| `ide_plugin_proxy.py` | ✅ `/ide/chat/completions` | ✅ `/ide/chat/completions` | ✅ `/windsurf/chat/completions` |
| `credential_replacer.py` | ✅ Cursor 凭证替换 | ✅ Windsurf 凭证替换 | ✅ Windsurf 凭证替换 |
| `executor.py` (CCS) | ✅ 直传 | ❌ 不适用 | ❌ 不适用 |
| `windsurf_client.py` | ❌ 不适用 | ✅ gRPC 调用 | ✅ gRPC 调用 |
| `windsurf_translator.py` | ❌ 不适用 | ✅ CCS → Codeium 转换 | ⚠️ 可能需要 |
| `QuotaMiddleware` | ✅ 校验 | ✅ 校验 | ✅ 校验 |

---

## 三、双平台技术对比

### 3.1 系统数据库说明

> ⚠️ **概念澄清**：本系统使用 **PostgreSQL** 作为主数据库（`docker-compose` 启动，`asyncpg` 异步驱动）。**系统代码中不存在 SQLite 配置**。
>
> `machine_id` 由 **Master 在任务创建时随机生成** (`secrets.token_hex(16)`，32 位十六进制)，**无需读取 Cursor 本地文件**。

### 3.2 双平台技术对比表

| 维度 | Cursor | Windsurf (Codeium) |
|------|--------|--------------------|
| **协议类型** | 私有 ConnectRPC + Protobuf（二进制） | 公开 gRPC/Protobuf + 部分 REST API |
| **API 文档** | 无公开文档，靠逆向工程 | ⚠️ 部分公开（代码补全有文档，AI 聊天无文档，需逆向） |
| **机器标识** | `machine_id`（32位16进制，Master 在任务创建时随机生成） | 无（Bearer Token 即身份） |
| **认证方式** | `Bearer {access_token}` + `x-cursor-checksum` | `Bearer {api_key}` |
| **逆向难度** | ⚠️⚠️⚠️ 高（需要 CCS 协议移植） | ⚠️⚠️ 中（gRPC/Protobuf 有源码；AI 聊天需逆向 IDE 插件） |
| **API Proxy 复杂度** | ⚠️ 高（Phase 2.5/2.75） | ⚠️ 中（Phase 2.8）：gRPC/Protobuf 移植（代码补全）+ 逆向验证（AI 聊天） |
| **Token 过期机制** | Cursor token **24h 过期**，需自动刷新 | Token 无固定过期限制（需实测确认） |
| **凭证字段** | `access_token` + `machine_id`（必须配对） | `access_token`（Token 即身份） |
| **速率限制** | 有 rate limit，需要账号切换 | 需实测确认 |

---

## 四、核心功能模块

### 模块 1：资产管理模块 (Asset Management)

提供基础的资产管理，所有资产需具备"平台隔离"或"跨平台复用"属性。
- **邮箱库管理**：支持录入邮箱账号和密码（支持 IMAP 协议读取）。需支持标记邮箱的平台注册状态。
- **信用卡池管理**：支持录入卡号、有效期、CVV、账单地址。仅在目标平台需要绑卡验证时调用。
- **代理与风控隔离池 (Proxy Pool)**：
  - **动态住宅会话管理**：对接 Decodo 等动态住宅 IP 提供商，指定美国 (US) 区域。系统通过生成并管理唯一的 Session ID 来维持代理 IP 的粘性。
  - **24小时生命周期**：每个代理 Session 自生成起，最多保留 24 小时，超时系统自动强制回收，防止僵尸 IP 堆积。
  - **风控反馈与熔断回路**：Worker 容器在注册过程中一旦捕获到底层网络拒绝、Cloudflare 盾死循环、或明确的“欺诈/高危行为”拦截，将上报异常。Master 中控收到反馈后，立即将该 Session ID 的代理拉黑 (BLOCKED)，防止风控 IP 污染后续排队任务。

### 模块 2：RPA 自动化执行模块 (RPA Engine)

系统的注册生产引擎，采用策略模式设计，每次注册任务在全新、隔离的浏览器环境中运行。
- **平台脚本热加载与自定义配置**：根据任务传入的 `Platform_ID`，动态加载对应的自动化执行脚本。
- **防风控与隔离机制**：独立代理 IP、流量拦截优化、行为仿生引擎。
- **聚合打码平台对接**：根据平台动态配置验证码类型，自动调用第三方打码 API。
- **全量凭证提取**：
  - **Cursor**：提取 `access_token` + **`machine_id`**（配对存储，CCS 协议核心依赖）
  - **Windsurf**：提取 `Bearer Token`（直接用于 Codeium gRPC API 认证）

### 模块 3：Cursor API Proxy 模块 (CCS 协议转发层)

参考 [CCS (kaitranntt/ccs)](https://github.com/kaitranntt/ccs) v7.66+ 的逆向工程实现，将 Cursor 私有协议封装为 OpenAI 兼容 API。

#### 3.1 协议原理

| 组件 | 实现 |
|------|------|
| **API 端点** | `POST https://api2.cursor.sh/aiserver.v1.AiService/StreamChat` |
| **协议格式** | ConnectRPC + Protocol Buffers (二进制) |
| **HTTP 版本** | HTTP/2 |
| **认证方式** | `Authorization: Bearer {access_token}` + `x-cursor-checksum` (Jyh XOR 滚动密钥) |
| **机器标识** | `machine_id` — 由 Master 在任务创建时随机生成 (`secrets.token_hex(16)`)，非哈希生成 |
| **流式输出** | HTTP/2 分帧 → gzip 解压 → protobuf 解码 → SSE 流 |

#### 3.2 Cursor 账号池管理

- **额度体系**（2025年6月改革后，按美分计费）：
  - `credit_base`: 固定 2000 美分（$20），试用账号基础额度
  - `credit_remaining`: 实时余额（可负数，允许超额）
  - `credit_total_spent`: 累计已消耗总量
  - `effective_limit` = `credit_base * (1 + overage_pct)` — 动态有效上限（初期 $30，逐步自学习到 $40）
- **动态超额容忍机制**：
  - 初始 `overage_pct = 0.5`（即上限 $30）
  - 每 N 次请求（周期）根据实际消耗动态调整：
    - 高消耗（> 90% 有效上限持续 2 周期）→ `overage_pct += 0.1`（最多 1.0，即 $40）
    - 低消耗（< 50% 有效上限持续 3 周期）→ `overage_pct -= 0.1`（最少 0.5，即 $30）
  - **只做试用期**：不支持绑卡正式账号，所有账号均为 14 天 Pro Trial
- **会话亲和性（Session Affinity）**：
  - 同一外部用户 `user_id` 尽量打到同一账号，除非账号被禁用/过期
  - 亲和性绑定表 `CursorUserBinding` 维护 `user_id → account_pool_id` 映射
  - 命中亲和性 → 直接返回；绑定账号不可用 → 自动解绑后重新选号
- **凭证存储**：每个账号存储 `{ access_token, machine_id, imported_at, health_score, credit_remaining, trial_end_at }`
- **健康检测**：定时调用 `GetCurrentPeriodUsage` API（`POST https://api2.cursor.sh/aiserver.v1.DashboardService/GetCurrentPeriodUsage`）同步余额
- **Token 刷新**：Cursor token **24 小时过期**，需在过期前刷新
- **Rate Limit 感知**：捕获 `resource_exhausted` 响应，自动切换账号
- **账号隔离**：每个 API 请求对应一个账号，避免多请求打到同一账号触发风控

### 模块 4：Windsurf API Proxy 模块 (gRPC/Protobuf 转发层)

Windsurf **没有公开的聊天/Cascade REST API**。实现 AI 聊天功能必须逆向 Windsurf IDE 插件通信协议（Phase 2.8）。

#### 4.1 API 现状分析

| Windsurf 能力 | 是否可接入 | 说明 |
|--------------|:---------:|------|
| **代码补全** | ✅ gRPC/Protobuf | 参考 codeium.el，`server.codeium.com/exa.api_server_pb`，有源码可循 |
| **AI 聊天（Cascade）** | ❌ 无公开 API | 需逆向 Windsurf IDE 插件通信协议 |
| **企业管理 API** | ✅ REST | 仅限 Enterprise plan，用于 Analytics/UsageConfig，**不支持聊天** |

**结论**：实现 Windsurf AI 聊天转发必须走逆向路线。代码补全可直接参考 `Exafunction/codeium.el` 源码。

#### 4.2 API 端点（来自 codeium.el 源码分析）

| 端点 | 服务 | 说明 |
|------|------|------|
| `https://server.codeium.com/exa.api_server_pb.ApiServerService/GetCompletions` | `ApiServerService` | 代码补全（gRPC/Protobuf） |
| `https://server.codeium.com/exa.language_server_pb.LanguageServerService/GetChatMessage` | `LanguageServerService` | AI 聊天（需逆向确认） |
| `https://server.codeium.com/exa.language_server_pb.LanguageServerService/Heartbeat` | `LanguageServerService` | 心跳 |

#### 4.3 Windsurf 账号池管理

- **凭证存储**：每个账号存储 `{ access_token, email, health_score }`（无需 machine_id）
- **健康检测**：定时调用 gRPC `Heartbeat` 检测 token 是否有效
- **无 Token 刷新需求**：Windsurf Token 通常无固定过期机制（需实测确认）
- **账号隔离**：每个 API 请求对应一个账号

---

## 五、核心业务工作流

### 5.1 账号生产流程（RPA 注册）

```
[PENDING] → [INIT] → [REGISTERING] → [WAITING_CODE]
  → [GETTING_PRO_OR_BINDING] → [SUCCESS]
```

**关键提取步骤**：
- **Cursor**：`access_token` + `machine_id`（配对，必须同时上报）
- **Windsurf**：`Bearer Token`（直接用于 Codeium gRPC API 认证）

### 5.2 账号运营流程（API 转发 + 会话亲和性）

```
API 请求到达 /v1/chat/completions
    → QuotaMiddleware 校验 API-Key 和配额（Phase 6）
    → 路由判断目标平台（Cursor / Windsurf）
    → 提取 user_id（如有）
    → 平台对应账号池调度器选择健康账号
        → Cursor: 检查会话亲和性绑定（user_id → account）
            → 命中绑定账号且账号可用 → 直接返回
            → 绑定账号不可用 → 自动解绑，重新评分选号
    → Cursor：CCS 协议转发 → api2.cursor.sh
    → Windsurf：gRPC/Protobuf 直调 → server.codeium.com
    → 流式 SSE 响应返回下游
    → (异步) 更新该账号的健康分 / credit_remaining / 累计消耗
    → (异步) increment_quota(api_key_id, platform)（Phase 6）
```

### 5.3 Cursor Token 刷新 + 额度同步流程

```
每小时定时任务：
    → 调用 GetCurrentPeriodUsage API (api2.cursor.sh)
    → 同步 credit_remaining / trial_end_at / billing_cycle_end
    → 检测 trial_end_at 即将到期 → 标记 EXPIRED

每日定时任务：
    → 扫描 trial_end_at < NOW() 的账号
    → 标记 EXHAUSTED / EXPIRED

Token 刷新（24h）：
    → 扫描 token_imported_at 超过 20h 的账号
    → 分配 Worker 容器（携带已有 machine_id）
    → 用该账号密码重新登录 Cursor
    → 从浏览器提取新 access_token（machine_id 不变）
    → 更新 Account + CursorAccountPool 表
    → 销毁容器
```

---

## 六、核心数据实体

### 6.1 Account 表（双平台通用）

```sql
platform_id       VARCHAR(20) NOT NULL,  -- 'cursor' / 'windsurf'
machine_id        VARCHAR(64),           -- Cursor 专用（由 Master 任务创建时生成）
token_imported_at TIMESTAMPTZ,           -- Cursor 专用（计算24h过期）
token_expires_at  TIMESTAMPTZ,           -- Cursor 专用
health_score      INTEGER DEFAULT 100,   -- 健康分 0-100
credit_remaining  INTEGER,               -- Cursor 专用：剩余美分（可负数）
is_trial          BOOLEAN DEFAULT TRUE,  -- 是否试用期账号（仅做试用）
trial_start_at    TIMESTAMPTZ,           -- 试用期开始时间
trial_end_at      TIMESTAMPTZ,           -- 试用期到期时间（start + 14天）
account_level     VARCHAR(20),           -- Free / Pro-Trial
status            VARCHAR(20)             -- AVAILABLE / DELIVERED / EXPIRED / BLOCKED
```

### 6.2 CursorAccountPool 表（Cursor 专用）

```sql
CREATE TABLE cursor_account_pool (
    id                              SERIAL PRIMARY KEY,
    account_id                      INTEGER REFERENCES account(id),
    machine_id                      VARCHAR(64) NOT NULL UNIQUE,
    token_imported_at               TIMESTAMP NOT NULL,
    token_expires_at                TIMESTAMP NOT NULL,

    -- 额度核心字段（2025年6月改革后，按美分计费）
    credit_base                     INTEGER DEFAULT 2000,
    credit_remaining                INTEGER DEFAULT 2000,
    credit_total_spent              INTEGER DEFAULT 0,
    credit_overage_pct             FLOAT DEFAULT 0.5,         -- 动态超额容忍（初始 0.5，最大 1.0）
    overage_adjust_count            INTEGER DEFAULT 0,
    consecutive_high_usage_cycles   INTEGER DEFAULT 0,
    consecutive_low_usage_cycles    INTEGER DEFAULT 0,

    -- 试用生命周期（仅支持试用期账号）
    trial_start_at                  TIMESTAMPTZ,
    trial_end_at                    TIMESTAMPTZ,
    is_trial                        BOOLEAN DEFAULT TRUE,
    billing_cycle_end               TIMESTAMPTZ,

    -- 运营元数据
    health_score                    INTEGER DEFAULT 100,
    last_used_at                    TIMESTAMPTZ,
    last_success_at                 TIMESTAMPTZ,
    consecutive_failures            INTEGER DEFAULT 0,
    rate_limit_until                TIMESTAMPTZ,

    created_at                      TIMESTAMPTZ DEFAULT NOW(),
    updated_at                      TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE cursor_user_binding (
    id                  SERIAL PRIMARY KEY,
    user_id             VARCHAR(128) NOT NULL,
    account_pool_id     INTEGER NOT NULL REFERENCES cursor_account_pool(id),
    bound_at            TIMESTAMPTZ DEFAULT NOW(),
    request_count       INTEGER DEFAULT 0,
    is_active           BOOLEAN DEFAULT TRUE,
    unbind_reason       VARCHAR(32),
    UNIQUE(user_id) WHERE is_active = TRUE
);

-- cursor_account_pool 查询高频路径
CREATE INDEX idx_cursor_pool_health
  ON cursor_account_pool(health_score DESC, rate_limit_until)
  WHERE health_score > 0 AND (rate_limit_until IS NULL OR rate_limit_until < NOW());

CREATE INDEX idx_cursor_pool_available
  ON cursor_account_pool(status)
  WHERE status = 'AVAILABLE';

CREATE INDEX idx_cursor_pool_trial_end
  ON cursor_account_pool(trial_end_at)
  WHERE status = 'AVAILABLE';

CREATE INDEX idx_cursor_pool_credit_remaining
  ON cursor_account_pool(credit_remaining)
  WHERE status = 'AVAILABLE';

-- cursor_user_binding 会话亲和性查询
CREATE INDEX ix_cursor_user_binding_user_id
  ON cursor_user_binding(user_id)
  WHERE is_active = TRUE;

-- windsurf_account_pool 查询高频路径
CREATE INDEX idx_windsurf_pool_health
  ON windsurf_account_pool(health_score DESC)
  WHERE health_score > 0;

```

### 6.3 WindsurfAccountPool 表（Windsurf 专用）

```sql
CREATE TABLE windsurf_account_pool (
    id                  SERIAL PRIMARY KEY,
    account_id          INTEGER REFERENCES account(id),
    health_score        INTEGER DEFAULT 100,
    last_used_at        TIMESTAMPTZ,
    last_success_at     TIMESTAMPTZ,
    consecutive_failures INTEGER DEFAULT 0,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);
-- 注意：Windsurf 无需 machine_id / token_expires_at，Token 通常无固定过期
```

### 6.4 Phase 6 新增表

详见第九章（自动账号池补充）和第十章（API-Key 配额）。

---

## 七、扩容与负载均衡架构

### 7.1 设计目标

在单机基础设施（PostgreSQL + Redis）不变的前提下，通过 Master 水平扩展 + Nginx 负载均衡，支撑 **1000 用户同时在线**场景。

详细文档：`docs/scaling_architecture.md`（含完整架构图、关键索引、数据库连接池配置、扩容路径表）。

### 7.2 扩容路径概览

| 阶段 | 动作 | 并发承载 |
|------|------|----------|
| 当前 | 单 Master | ~100-200 |
| Phase B（最小改动） | Master + Nginx upstream 水平扩展 | ~500-800 |
| Phase C（可选） | Worker 池化 + 账号亲和性调度 | 1000+ |
| 触发升级条件 | PG CPU > 70% 持续 / 账号规模 > 50 万 | — |

> **结论**：单机 PG + 单机 Redis 完全够用，无需过早引入集群复杂度。Master 水平扩展 + Nginx 是最轻量的扩容路径，后续按需演进即可。

### 7.3 Phase 6 新模块对扩容架构的影响

自动账号池补充（Phase 6）：定时巡检几乎无额外负载，对扩容无影响。

API-Key 配额模块（Phase 6）：
- 初期（< 100 并发）：直接读库
- 中期（100-500 并发）：Redis 缓存 + 批量写 DB
- 1000+ 并发：Redis 原子增量 + 批量写 DB，无需引入额外分布式组件

详见 `docs/scaling_architecture.md` 第六章。

---

## 八、一期核心目标：Cursor + Windsurf 双平台

### 功能边界（一期）

| 功能 | Cursor | Windsurf |
|------|:------:|:--------:|
| 单账号注册 + 入池 | ✅ | ✅ |
| 账号池 API 转发 | ✅ | ✅ |
| Token 24h 自动刷新（Cursor） | ✅ | — |
| Rate Limit 自动切换 | ✅ | 需实测 |
| SSE 流式响应 | ✅ | ✅ |
| Tool Calls 支持 | ✅ | 待确认 |
| 多账号负载均衡 | ✅ | ✅ |
| CCS 协议移植（Cursor） | ✅ | — |
| gRPC/Protobuf 直调（Windsurf） | — | ✅ |
| **动态超额容忍（自学习）** | ✅ | — |
| **会话亲和性（Session Affinity）** | ✅ | — |
| 额度 API 同步（GetCurrentPeriodUsage） | ✅ | — |
| 试用账号专属（不支持绑卡正式账号） | ✅ | — |

### Windsurf 一期特别说明

> ⚠️ Windsurf **没有公开的聊天/Cascade REST API**。其公开的 `/api/v1/*` API 仅供 Enterprise plan 管理 Analytics/UsageConfig，不支持 AI 聊天转发。实现 Windsurf AI 聊天功能必须逆向 Windsurf IDE 插件通信协议。
>
> - **代码补全**：直接参考 `Exafunction/codeium.el` 源码（gRPC/Protobuf，`GetCompletions`）
> - **AI 聊天（Cascade）**：需抓包 Windsurf IDE 插件的实际 HTTP/WebSocket 通信
>
> 建议 Phase 2.8 完成后，单独安排 Windsurf 插件逆向验证，确认 Cascade 实际端点和请求格式。

---

## 九、自动账号池补充模块 (Auto-Replenishment)

### 9.1 设计背景

当前 Phase 1-5 仅覆盖了账号的手动注册流程和账号池的静态管理。实际运营中，当可用账号数量低于某个阈值时，需要系统自动触发 RPA 注册任务补充账号，否则 API 服务将因账号耗尽而中断。

### 9.2 平台池配置表 (PlatformPoolConfig)

```sql
CREATE TABLE platform_pool_config (
    id                    SERIAL PRIMARY KEY,
    platform_id           VARCHAR(20) NOT NULL UNIQUE,  -- 'cursor' / 'windsurf'
    pool_min_size         INTEGER NOT NULL DEFAULT 5,   -- 低于此值触发补号
    pool_max_size         INTEGER NOT NULL DEFAULT 100, -- 达到此值停止补号
    replenish_batch_size  INTEGER NOT NULL DEFAULT 3,  -- 每次触发补充的账号数量
    check_interval_secs   INTEGER NOT NULL DEFAULT 300, -- 巡检间隔（秒），默认 5 分钟
    is_enabled            BOOLEAN DEFAULT TRUE,
    last_check_at         TIMESTAMPTZ,
    last_replenish_at     TIMESTAMPTZ,
    created_at            TIMESTAMPTZ DEFAULT NOW(),
    updated_at            TIMESTAMPTZ DEFAULT NOW()
);
```

### 9.3 自动补充调度流程

```
定时任务（每 check_interval_secs 秒）:
    → 遍历所有 platform_pool_config（is_enabled = TRUE）
    → 查询该平台可用账号数 (status = 'AVAILABLE', health_score > 0)
    → 可用数 < pool_min_size:
        → 计算需补充数量 = replenish_batch_size
        → 检查 pool_max_size：当前数 + 补充数 <= pool_max_size
        → 生成 replenish_batch_size 个 RPA 注册任务入 Redis 队列
        → 更新 last_replenish_at
    → 可用数 >= pool_min_size: 无操作
    → 更新 last_check_at
```

### 9.4 补号任务与普通注册任务的区分

| 维度 | 普通注册任务 | 自动补号任务 |
|------|-------------|-------------|
| 触发来源 | 用户手动或 API 调用 | 调度器自动 |
| 任务标识 | 有外部 task_id | 无外部 task_id，标记 `source='auto_replenish'` |
| 注册流程 | 完全相同 | 完全相同 |
| 统计归因 | 归因到具体 task_id | 归因到 `auto_replenish` |

---

## 十、API-Key 认证与多租户配额模块 (API-Key Auth & Quota)

### 10.1 设计背景

当前系统仅覆盖了账号池侧的管理（Cursor 美分计费、超额容忍），没有面向客户端（API 用户）的认证与用量管控。面向多租户的商业化运营，必须具备以下能力：

- 不同 API 用户使用不同的 Key 访问系统
- 每个 Key 可绑定不同的平台权限（仅 Cursor / 仅 Windsurf / 全平台）
- 每个 Key 有独立的用量配额（按天/周/月限制调用次数）
- 支持 500/1000/1500/2000/3000/5000 次/月等多种配额阶梯

### 10.2 核心数据模型

**ApiKey 表 — API 密钥主表**

```sql
CREATE TABLE api_keys (
    id                  SERIAL PRIMARY KEY,
    key_id              VARCHAR(32) NOT NULL UNIQUE,  -- key_id 前缀（展示用）
    key_hash            VARCHAR(64) NOT NULL UNIQUE,  -- SHA-256 哈希存储
    user_id             VARCHAR(64) NOT NULL,         -- 租户标识
    platform            VARCHAR(20) NOT NULL DEFAULT 'all',  -- 'cursor' / 'windsurf' / 'all'
    routing_mode        VARCHAR(20) NOT NULL DEFAULT 'cursor',  -- IDE 插件路由模式
    name                VARCHAR(128),                -- Key 名称
    is_active           BOOLEAN DEFAULT TRUE,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    expires_at          TIMESTAMPTZ,                  -- NULL 表示永不过期
    last_used_at        TIMESTAMPTZ
);

-- routing_mode 说明：
-- 'cursor'   — 路由 A：Cursor IDE → Cursor 云端（默认）
-- 'windsurf'  — 路由 B：Cursor IDE → Windsurf 云端
-- 'auto'     — 路由 C：按插件来源自动选择
```

**QuotaPlan 表 — 配额计划主表**

```sql
CREATE TABLE quota_plans (
    id                  SERIAL PRIMARY KEY,
    plan_name           VARCHAR(64) NOT NULL UNIQUE,
    period              VARCHAR(10) NOT NULL,          -- 'day' / 'week' / 'month'
    limit_count         INTEGER NOT NULL,             -- 允许的调用次数上限
    description         VARCHAR(256),
    is_active           BOOLEAN DEFAULT TRUE,
    created_at          TIMESTAMPTZ DEFAULT NOW()
);

-- 预置数据：
INSERT INTO quota_plans (plan_name, period, limit_count, description) VALUES
    ('free_500',      'month', 500,      '免费档：500次/月'),
    ('basic_1000',    'month', 1000,     '基础档：1000次/月'),
    ('standard_2000', 'month', 2000,     '标准档：2000次/月'),
    ('pro_3000',      'month', 3000,     '专业档：3000次/月'),
    ('ultra_5000',    'month', 5000,     '高级档：5000次/月'),
    ('unlimited',     'month', 999999999,'无限制'),
    ('daily_50',     'day',   50,       '每日50次'),
    ('weekly_200',    'week',  200,      '每周200次');
```

**ApiKeyQuota 表 — Key 与配额的绑定关系及用量记录**

```sql
CREATE TABLE api_key_quotas (
    id                  SERIAL PRIMARY KEY,
    api_key_id          INTEGER NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    quota_plan_id       INTEGER NOT NULL REFERENCES quota_plans(id),
    period_start        TIMESTAMPTZ NOT NULL,          -- 当前周期的起始时间
    used_count          INTEGER NOT NULL DEFAULT 0,     -- 当前周期已用次数
    reset_at            TIMESTAMPTZ NOT NULL,           -- 预计重置时间
    UNIQUE(api_key_id, period_start)
);

CREATE INDEX ix_api_key_quotas_api_key_id ON api_key_quotas(api_key_id);
CREATE INDEX ix_api_key_quotas_reset_at ON api_key_quotas(reset_at) WHERE used_count > 0;
```

**ApiKeyUsageLog 表 — 用量明细日志（可选开启）**

```sql
CREATE TABLE api_key_usage_logs (
    id                  SERIAL PRIMARY KEY,
    api_key_id          INTEGER NOT NULL REFERENCES api_keys(id),
    platform            VARCHAR(20) NOT NULL,
    request_id          VARCHAR(64) NOT NULL,
    model               VARCHAR(64),
    tokens_used         INTEGER,
    response_status     INTEGER,
    created_at          TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX ix_usage_logs_api_key_created ON api_key_usage_logs(api_key_id, created_at DESC);
```

### 10.3 配额校验中间件 (QuotaMiddleware)

QuotaMiddleware 统一应用于所有对外端点（`/v1/chat/completions`、`/ide/chat/completions`、`/windsurf/chat/completions`），校验流程相同：

```
请求到达 /v1/chat/completions 或 /ide/chat/completions 或 /windsurf/chat/completions
    │
    ├─→ 提取 Authorization: Bearer {api_key}
    │       └─ 无 Key → 401 Unauthorized
    │
    ├─→ 验证 Key 有效性（哈希比对，is_active=True，未过期）
    │       └─ 无效 → 401 Unauthorized（reason: invalid_key / expired_key / inactive_key）
    │
    ├─→ 校验平台权限（Key.platform vs 实际转发目标 platform）
    │       └─ 不匹配 → 403 Forbidden（reason: platform_not_allowed）
    │
    ├─→ 查询/创建 ApiKeyQuota（根据 plan.period 计算当前周期）
    │       ├─ period='day':    周期 = 当天 00:00 UTC
    │       ├─ period='week':    周期 = 本周一 00:00 UTC
    │       └─ period='month':  周期 = 本月1日 00:00 UTC
    │
    ├─→ 判断 used_count >= limit_count
    │       └─ 超限 → 429 Too Many Requests（reason: quota_exceeded, reset_at=xxx）
    │
    ├─→ 放行 → 根据路由模式（routing_mode / target 参数）选择目标账号池
    │
    └─→ (异步) increment used_count（按实际目标 platform）+ 写入 UsageLog
```

### 10.4 三路路由完整交互关系

```
                            ┌──────────────────────────────────────┐
                            │          外部客户端（三种来源）          │
                            │                                       │
   API 用户                  │  Cursor IDE 插件   Windsurf IDE 插件 │
   (OpenAI SDK)             │   ?target=cursor    (固定路由)       │
   platform=cursor/windsurf │   ?target=windsurf                   │
                            └───────────────┬──────────────────────┘
                                            │
              ┌─────────────────────────────┼─────────────────────────────┐
              │                             │                             │
              ▼                             ▼                             ▼
    ┌──────────────────┐       ┌────────────────────┐       ┌────────────────────┐
    │ /v1/chat/        │       │ /ide/chat/        │       │ /windsurf/chat/  │
    │ completions       │       │ completions        │       │ completions       │
    └────────┬─────────┘       └────────┬─────────┘       └────────┬─────────┘
             │                             │                             │
             │                             │ QuotaMiddleware             │
             │                             │ (统一校验)                  │
             │                             ▼                             │
             │                   ┌────────────────────┐               │
             │                   │ ① Key 有效性验证  │               │
             │                   │ ② 平台权限校验    │               │
             │                   │ ③ 配额检查        │               │
             │                   │ ④ 路由模式判断    │               │
             │                   │   routing_mode /  │               │
             │                   │   target 参数     │               │
             │                   └─────────┬──────────┘               │
             │                             │                             │
    ┌────────┴────────┐         ┌─────────┴─────────┐       ┌────────┴────────┐
    │ API 用户场景    │         │ Cursor IDE 插件场景 │       │ Windsurf IDE    │
    │ translator.py   │         │ 凭证替换层          │       │ 凭证替换层      │
    └────────┬────────┘         └─────────┬─────────┘       └────────┬────────┘
              │                             │                             │
    ┌─────────┴────────┐          ┌───────┴───────────────────────────┴───────┐
    │                 │          │                                         │
    │  ┌─────────────┐│    路由A (target=cursor)                      │
    │  │ CursorPool  ││    ┌────────────┐     ┌──────────┐    ┌────────┐ │
    │  │ Manager     ││    │ credential │────▶│ executor │───▶│ Cursor  │ │
    │  └─────────────┘│    │ _replacer │     │  .py   │    │ Cloud  │ │
    │                 │    └────────────┘     └──────────┘    └────────┘ │
    │  ┌─────────────┐│                                                  │
    │  │ WindsurfPool││    路由B (target=windsurf)                     │
    │  │ Manager     ││    ┌────────────┐   ┌────────────┐ ┌────────┐ │
    │  └──────┬──────┘│    │ CCS→Windsurf│──▶│ WindsurfPool│▶│ Windsurf│ │
    │         │       │    │ Translator  │   │ Manager    │ │ Cloud  │ │
    └─────────┼───────┘    └────────────┘   └────────────┘ └────────┘ │
              │                  路由C (固定 Windsurf)                    │
    ┌─────────┴───────┐       ┌────────────┐   ┌────────────┐ ┌────────┐ │
    │ Windsurf gRPC   │       │ Windsurf    │──▶│ WindsurfPool│▶│ Windsurf│ │
    │ / REST 直调    │       │ credential  │   │ Manager    │ │ Cloud  │ │
    └─────────────────┘       │ _replacer   │   └────────────┘ └────────┘ │
                              └────────────┘                               │
              ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ │
              │                    │                      │              │
              ▼                    ▼                      ▼              │
    ┌─────────────────────────────────────────────────────────────────┐
    │  (异步) increment_quota(api_key_id, target_platform)         │
    │  → Redis 缓存已用次数                                           │
    │  → 批量写入 api_key_quotas + api_key_usage_logs               │
    └─────────────────────────────────────────────────────────────────┘
```

**配额扣减说明**：
- 配额扣减按**实际转发的目标云端**计算，与来源插件无关
- 路由 A：扣减 Cursor 配额
- 路由 B：扣减 Windsurf 配额
- 路由 C：扣减 Windsurf 配额

### 10.5 新增 API 接口汇总

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/v1/keys` | POST | 创建新 Key |
| `/api/v1/keys` | GET | 列出当前用户所有 Key |
| `/api/v1/keys/{key_id}` | GET | 查询指定 Key 详情（含剩余配额） |
| `/api/v1/keys/{key_id}` | DELETE | 注销 Key |
| `/api/v1/keys/{key_id}` | PATCH | 更新 Key 信息 |
| `/api/v1/keys/{key_id}/usage` | GET | 查询 Key 用量明细 |
| `/api/v1/keys/{key_id}/quota` | GET | 查询当前配额状态 |
| `/api/v1/plans` | GET | 列出所有配额计划 |
| `/api/v1/plans` | POST | 新增配额计划（管理员） |
| `/api/v1/plans/{plan_id}` | PUT | 更新配额计划（管理员） |
| `/api/v1/pool-config` | GET | 查询所有平台池配置 |
| `/api/v1/pool-config/{platform_id}` | PUT | 更新平台池配置 |
| `/api/v1/pool-config/{platform_id}/trigger` | POST | 手动触发补号 |
| `/api/v1/pool-config/{platform_id}/stats` | GET | 平台池统计 |
| `/api/v1/admin/usage-overview` | GET | 全平台用量概览（管理员） |
| `/ide/chat/completions` | POST | Cursor IDE 插件三路路由端点（?target=cursor/windsurf） |
| `/windsurf/chat/completions` | POST | Windsurf IDE 插件路由端点（固定 Windsurf 云端） |
| `/ide/health` | GET | IDE 插件心跳检测 |

### 10.6 Phase 6 与原 PRD 的差异摘要

| 变更项 | 原 PRD | Phase 6 补充后 |
|--------|--------|---------------|
| 账号池管理 | 手动注册入池 | **自动弹性伸缩**：低于 min 自动补号 |
| API 接入认证 | 无 | **API-Key 多租户认证** |
| 用量管控 | 仅 Cursor 美分 | **按 Key 的配额计划**（day/week/month） |
| 配额阶梯 | 无 | **8 档预设**：500/1000/2000/3000/5000/月 + 日/周档 |
| IDE 插件路由 | 单一路由（Cursor→Cursor） | **三路路由**：Cursor→Cursor / Cursor→Windsurf / Windsurf→Windsurf |
| API-Key 路由模式 | 无 | **routing_mode 字段**：cursor / windsurf / auto |
| 新增数据表 | 无 | **5 张新表**：platform_pool_config / api_keys（含 routing_mode）/ quota_plans / api_key_quotas / api_key_usage_logs |
