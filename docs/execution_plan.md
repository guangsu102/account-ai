# 多平台 AI 自动化注册分发中台 开发计划

> 核心变更：扩展为 **Cursor + Windsurf 双平台账号池运营**。
> - Cursor：移植 CCS (kaitranntt/ccs) v7.66+ 协议，Phase 2.5/Phase 5 实现
> - Windsurf：参考 `Exafunction/codeium.el` gRPC/Protobuf 协议，Phase 6 实现；**无公开 REST API 供 AI 聊天使用**
>
> 技术参考：[CCS](https://github.com/kaitranntt/ccs) | [codeium.el](https://github.com/Exafunction/codeium.el) | [codeium-sublime](https://github.com/Exafunction/codeium-sublime)

---

## 开发分组总览（并行路线图）

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           第一梯队（可立即并行启动）                       │
│  Phase 2.5: CCS 协议基础 (Encoder/Decoder/Checksum)                      │
│  Phase 3:   核心业务工作流 (状态机串联/风控熔断)                          │
│  Phase 4:   中控调度 (异步队列/Docker SDK/锁机制)                         │
│  Phase 7:   配额与认证基础设施 (QuotaMiddleware / API-Key CRUD)           │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                           第二梯队（Phase 2.5 完成后）                    │
│  Phase 5: Cursor API Proxy (Translator/Executor/PoolManager/Route)      │
│  Phase 6: Windsurf API Proxy (Protocol/Client/PoolManager/Route)       │
│  ⚡ WindsurfPoolManager 可在 Phase 2.5 完成前独立启动（仅依赖 DB）          │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                           第三梯队（Phase 5/6/7 完成后）                  │
│  Phase 8:  IDE 插件三路路由劫持转发 (Credential Router + IDE Routes)      │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                           第四梯队（Phase 3/4/8 完成后）                  │
│  Phase 9:  自动账号池补充 (PoolReplenishmentScheduler)                   │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                           最终阶段                                       │
│  Phase 10: 测试与部署验收                                                 │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Phase 1: 基础设施与数据建模 (Foundation & DB)

- [x] **Task 1: 初始化工程结构**
  - 使用 FastAPI 构建基础目录 (`api/`, `core/`, `models/`, `services/`, `worker/bot/plugins/`)。
  - 生成 `requirements.txt` 并包含核心依赖（FastAPI, SQLAlchemy, asyncpg, playwright, loguru, pydantic, httpx, tenacity）。

- [x] **Task 2: 容器化环境准备**
  - 编写 `docker-compose.yml`，拉起 PostgreSQL (带持久化卷) 和 Redis 容器。

- [x] **Task 3: 数据库模型设计 (ORM) 【双平台扩展】**
  - 在 `models/` 目录下创建异步 SQLAlchemy Base。
  - 创建 `PlatformConfig` 表 (包含平台标识、验证码类型、权益获取策略 `upgrade_strategy` 等)。
  - 创建 `Account` 表：新增 `platform_id`, `account_level`，包含 `session_cookies`, `local_storage` JSON 字段，扩展字段见 PRD。
  - 创建 `CreditCard` 表 (全平台共享，需包含 `card_bin`, `fail_count` 字段)。
  - 创建 `TaskLog` 任务流水表 (新增 `platform_id` 字段)。
  - **创建 `CursorAccountPool` 表**（Cursor 专用）：machine_id, token_imported_at, token_expires_at, health_score, credit_remaining, consecutive_failures, rate_limit_until。
  - **创建 `WindsurfAccountPool` 表**（Windsurf 专用）【新增】：account_id, health_score, consecutive_failures（无 machine_id，无需 token_expires）。
  - 使用 `alembic` 迁移管理，`alembic.ini` 配置 + `master/alembic/env.py` 驱动。
  - 首次迁移 `0001_initial_create_tables` 覆盖全部 7 张表（platform_configs / credit_cards / email_assets / accounts / task_logs / cursor_account_pools / windsurf_account_pools），包含所有索引和约束。
  - `init_database()` 改造为通过 Alembic API 执行 `upgrade head`，每次启动自动对齐迁移版本。
  - 迁移文档：`docs/migrations.md`。

- [x] **Task 4: OpenAPI 接口定义**
  - 实现 FastAPI 路由挂载。
  - 新增 `GET /api/v1/platforms` 查询支持的平台配置。
  - 实现 `POST /api/v1/tasks` (需校验 `platform` 字段，支持 `cursor` / `windsurf`)。
  - 实现 `GET /api/v1/accounts/fetch?platform={platform_id}`。
  - 确保 Swagger UI (`/docs`) 能正常访问并展示接口文档。

> 📌 **数据库说明**：本系统使用 **PostgreSQL** 作为主数据库（`docker-compose` 启动，`asyncpg` 异步驱动）。`machine_id` 由 **Master 在任务创建时随机生成**，无需读取 Cursor 本地文件。

---

## Phase 2: RPA 引擎与防风控底层 (RPA Engine & Anti-Bot)

- [x] **Task 1: Playwright 环境与策略模式重构**
  - 在 `worker/bot/` 下创建浏览器启动器基类 `BaseBot`。
  - 在 `worker/bot/plugins/` 下建立平台专有脚本 (`cursor_bot.py`, `windsurf_bot.py`)，实现动态加载。
  - 支持根据是否需要绑卡，动态分配对应账单属地的 HTTP/SOCKS5 代理 IP。

- [x] **Task 2: 流量成本优化 (全局请求拦截)**
  - 实现 `worker/bot/request_interceptor.py`：可配置请求拦截器
    - 支持按资源类型拦截 (image, media, font, stylesheet, script)
    - 支持按 URL 模式拦截 (glob / 正则表达式)
    - 动态规则管理 (添加/删除/启用/禁用规则)
    - 规则组与预设配置 (minimal / anti-tracking / ads-blocking / full-optimization)
    - 白名单支持，拦截行为可自定义 (abort / pass / custom)
  - `BrowserProfile` 新增 `interceptor_preset` 字段，支持预设切换
  - 保留 legacy `blocked_resource_types` / `blocked_url_patterns` 兼容旧代码
  - `BaseBot._register_routes()` 重构为使用 `RequestInterceptor`

- [x] **Task 3: 行为仿生引擎**
  - 实现 `worker/utils/human_behavior.py` — HumanBehavior 拟人化引擎
    - `type(text)`: 带随机延迟 (50-200ms) 和错误退格纠正的键盘输入
    - `move_to(x, y)`: 三阶贝塞尔曲线鼠标轨迹，含过冲 (Overshoot) 和颤抖 (Wobble) 效果
    - `click(x, y)`: 带预热移动和随机延迟的自然点击
    - `click_element(selector)`: 悬停到元素中心后点击
    - `scroll()`: 分步拟人化滚轮操作
    - `create_aggressive()` / `create_stealth()` 工厂方法快速切换配置
    - 可通过 `TypeConfig` / `MoveConfig` / `ClickConfig` / `ScrollConfig` 精细调控

- [x] **Task 4: 聚合验证码 (CAPTCHA) 处理**
  - 实现 `worker/bot/captcha_solver.py` — 验证码统一处理框架
    - `CaptchaConfig`: 验证码配置模型 (类型/sitekey/URL/打码平台/代理等)
    - `BaseCaptchaSolver`: 打码平台抽象基类，标准 submit/poll 接口
    - `TwoCaptchaSolver`: 2captcha.com 适配器 (Turnstile/reCAPTCHA/hCaptcha/Image)
    - `YesCaptchaSolver`: yescaptcha.com 适配器 (Turnstile)
    - `AntiCaptchaSolver`: anti-captcha.com 适配器
    - `CaptchaManager`: 统一调度器，支持从页面自动检测验证码类型/sitekey
    - `inject_token()`: 自动注入 token 到页面 (Turnstile/reCAPTCHA/hCaptcha)
    - `wait_for_done()`: 等待验证通过信号 (iframe 消失或文本域填充)
  - `CursorBot` / `WindsurfBot` 重构: 集成 CaptchaManager 替代原有内联打码逻辑
  - `CursorBot` / `WindsurfBot` `_human_type()` 委托给 HumanBehavior 引擎

---

## Phase 2.5: Cursor 注册增强与 CCS 协议基础 (Cursor Enhancement & Protocol Foundation)

> **目标**：改造 Cursor 注册流程以适配 CCS 协议需求，奠定协议转发层的 Python 实现基础。
> Windsurf 此阶段不涉及（Windsurf 使用 gRPC/Protobuf 协议，与 CCS 类似，均需协议移植）。
>
> **依赖**：Phase 2（Worker RPA 引擎）完成。

- [x] **Task 1: Cursor 注册流程凭证提取增强** ✅
  - **设计决策**：`machine_id` 由 Master 在任务创建时**随机生成** (`secrets.token_hex(16)`，32 位十六进制)，无需读取 Cursor SQLite。
    - 原因：Worker 运行在 Linux Docker 容器内，无法访问宿主机 Cursor IDE 的 `state.vscdb`；且每次注册都是新账号，无需复用已有凭证。
    - 验证依据：`eisbaw/cursor_api_demo` 源码在无法读取 SQLite 时会自动 fallback 生成假 `machine_id`，服务器仅校验 checksum 格式，不验证 `machine_id` 来源。
  - `CursorBot._extract_credentials()` 改造：从 `__init__` 参数 `machine_id` 读取（来自 WorkerSettings 环境变量注入），与 `access_token` 配对上报。
  - Master 侧新增 `master/core/docker_scheduler.py`：任务启动时调用 `_generate_machine_id()` 生成 `machine_id`，通过 `CURSOR_MACHINE_ID` 环境变量传递给 Worker。
  - Worker `main.py` 新增 `machine_id` 字段，接收环境变量注入。
  - 上报格式：`{ access_token, machine_id, token_imported_at }`
  - Master 层：接收上报后，同时写入 `Account` 表 + `CursorAccountPool` 表（`token_expires_at = imported_at + 24h`）。

- [x] **Task 2: CCS 协议 Python 移植 — Protobuf Schema 定义** ✅
  - 实现 `master/protocol/cursor/schema.py`：CCS `cursor-protobuf-schema.ts` 的 Python 版本。
    - Wire Type 常量: `VARINT=0`, `FIXED64=1`, `LEN=2`, `FIXED32=5`
    - Field 编号映射: `FIELD.Chat.MESSAGES=1` ~ `FIELD.Chat.UNIFIED_MODE_NAME=54`
    - `ROLE = { USER: 1, ASSISTANT: 2 }`
    - `UNIFIED_MODE = { CHAT: 1, AGENT: 2 }`
    - `THINKING_LEVEL = { UNSPECIFIED: 0, MEDIUM: 1, HIGH: 2 }`
    - 类型注解: `CursorMessage`, `CursorTool`, `CursorApiCredentials`, `FormattedMessage`
  - 配套 `__init__.py` 导出全部公开符号
  - 配套单元测试 `tests/unit/test_schema.py`：62 个用例，覆盖所有常量、字段编号、TypedDict 和工具函数
  - `master/__init__.py` 和 `master/core/__init__.py` 改为惰性导入（避免单元测试因 docker SDK 依赖报错）

- [x] **Task 3: CCS 协议 Python 移植 — Protobuf 编码器**
  - 实现 `master/protocol/cursor/encoder.py`：CCS `cursor-protobuf-encoder.ts` 的 Python 版本。
    - `encode_varint(value)` — Varint 变长编码
    - `encode_field(field_number, wire_type, data)` — 字段编码
    - `encode_message(content, role, message_id, is_last, has_tools, tool_results)` — 消息体编码
    - `encode_model(model_name)` — 模型名编码
    - `encode_instruction(text)` — 系统指令编码
    - `encode_metadata(platform, arch, version, cwd, timestamp)` — 元数据编码
    - `wrap_connect_rpc_frame(protobuf_bytes, compress=False)` — ConnectRPC 帧封装
    - `concat_arrays(*parts)` — 字节数组合并

- [x] **Task 4: CCS 协议 Python 移植 — Protobuf 解码器**
  - 实现 `master/protocol/cursor/decoder.py`：CCS `cursor-protobuf-decoder.ts` 的 Python 版本。
    - `decode_varint(reader)` — Varint 解码
    - `decode_field(reader)` — 字段解码
    - `parse_connect_rpc_frame(data)` — 帧解析，支持 gzip 解压
    - `extract_text_from_response(data)` — 从 protobuf 响应中提取 text / thinking / tool_call / error
  - 实现 `master/protocol/cursor/stream_parser.py`：CCS `cursor-stream-parser.ts` 的 Python 版本。
    - `StreamingFrameParser` — HTTP/2 分帧增量解析器，支持真正的流式 SSE 输出

- [x] **Task 5: CCS 协议 Python 移植 — Jyh Checksum 生成器**
  - 实现 `master/protocol/cursor/checksum.py`：CCS `cursor-client-policy.ts` 的 Python 版本。
    - `generate_cursor_checksum(machine_id: str, now_ms: float = None) -> str`
    - 时间戳 → 微秒级单位 → XOR 滚动加密 (seed=165) → base64url 编码 → 拼接 machine_id
    - `normalize_cursor_access_token(token)` — 处理 `user_xxx::` 前缀
    - `build_cursor_connect_headers(credentials)` — 构建完整的 ConnectRPC 请求头
      - `authorization`, `x-cursor-checksum`, `x-cursor-client-version`, `x-cursor-client-type`, `x-cursor-client-os`, `x-cursor-client-arch`, `x-ghost-mode`, `connect-protocol-version`, `content-type`

> ⚡ **可并行开发提示**：Phase 2.5 的 Task 3（Encoder）、Task 4（Decoder）、Task 5（Checksum）三者是完全独立的文件实现，均依赖 schema.py，不互相依赖，可以由三个 Agent 并行开发。

---

## Phase 3: 核心业务工作流串联 (Core Workflow)

> **依赖**：Phase 2（Worker RPA 引擎）完成即可开始，与 Phase 2.5/4/7 完全并行。
>
> **核心设计**：围绕"状态机驱动 + 凭证链式上报 + 信用卡 BIN 跨平台熔断"三大支柱串联完整注册-入池链路。

- [x] **Task 1: IMAP 动态接码模块** ✅ 已实现 (`worker/utils/imap_client.py` + Phase 3 增强)
  - `fetch_verification_code()` / `fetch_verification_link()` 已实现，支持 15 秒轮询、最多重试 20 次。
  - **Phase 3 增强**：从 `PlatformConfig` 动态读取 `mail_keyword` / `mail_sender` 并注入 Bot 实例。
  - **实现链路**：`PlatformConfig` → `WorkerEnv` → `WorkerSettings` → `BrowserProfile` → `Bot._imap_fetch_code()`
  - **文件变更**：`WorkerSettings` 增加 `platform_key / mail_sender / mail_keyword / promo_code / upgrade_strategy`；`BrowserProfile` 增加 `mail_sender / mail_keyword / promo_code`；`CursorBot` / `WindsurfBot` 移除硬编码常量，改为从 `profile` 读取。

- [x] **Task 2: 权益策略分发与状态机串联** ✅ 已实现
  - **状态机调度器**：`master/services/workflow_orchestrator.py` 管理任务全生命周期
  - **Master 回调接口**：`master/api/callback.py` — `POST /internal/task/{task_id}/callback`
  - **凭证持久化**：`callback.py` 中的 `_handle_success()` 将凭证写入 Account + CursorAccountPool/WindsurfAccountPool
  - **新增 `TaskSubStatus`**：`master/models/enums.py` — `BINDING_CARD / CARD_BOUND / CARD_REJECTED / APPLYING_PROMO / PROMO_APPLIED`
  - **DB 迁移**：`0006_add_task_logs_substatus_fields.py` — `sub_status` / `step_detail` 字段

- [x] **Task 3: 全局风控熔断逻辑** ✅ 已实现
  - `master/services/card_circuit_breaker.py` — `CardBINCircuitBreaker`
  - 触发条件：同一 `card_bin` 任意平台累计失败 ≥ 3 次 → 该 BIN 下所有卡片置为 `BLOCKED`
  - 冷却期：30 分钟（防止频繁触发）
  - 集成到 `callback.py` 的 `task_callback()` — 当 `sub_status=CARD_REJECTED` 时触发检测

- [x] **Task 4: 全量凭证自动提取** ✅ 已实现
  - **链路打通**：`TaskLog.email_asset_id` → `TaskJobPayload.email_asset_id` → `WorkerEnv` → `WorkerSettings` → `Bot.email_asset_id` → credential 上报
  - **EmailAsset 扩展**：`master/models/email_asset.py` 增加 `platform_key / proxy_url / assigned_at` 字段 + `decrypt_password()` 方法
  - **Account.email_asset_id**：新增 FK 字段关联邮箱资产
  - **Callback 关联**：`_handle_success()` 写入 `account.email_asset_id` 并更新 EmailAsset 状态为 IN_USE
  - **trial_end_date 提取**：`CursorBot._extract_trial_end_date_and_level()` 从 /settings/billing 页面提取试用到期日 + 账号等级
  - **平台分流**：Master 创建任务时从 `PlatformConfig` 读取 `mail_sender / mail_keyword / promo_code / upgrade_strategy` 注入队列 payload
  - **DB 迁移**：`0007_add_email_asset_fields.py`
  - `CursorBot` / `WindsurfBot` 已实现 `context.cookies()` + localStorage + Bearer Token 序列化。
  - **增强**: `CursorBot` 新增 `machine_id` 从 `WorkerSettings` 环境变量读取（由 Master `docker_scheduler.py` 生成注入）。
  - Master 层统一持久化到对应账号池表的写入逻辑（Cursor / Windsurf 分流）：在 `workflow_orchestrator.py` 的 `on_task_success()` 中处理。

## Phase 3.5: 信用卡分配链路完善 (Credit Card Allocation)

> **依赖**：Phase 3 Task 1-4 完成后实现，与 Phase 4 完全并行。

核心设计：按需分配 + 敏感数据不落盘 + API 对接预留。

- [x] **信用卡分配链路实现** ✅ 已实现
  - **CardService**：`master/services/card_service.py` — 卡片分配/释放/标记逻辑
    - `get_card_for_task()`: 查询 AVAILABLE 卡片，排除 BLOCKED BIN，分配后标记 IN_USE
    - `release_card()`: 任务失败时释放回 AVAILABLE
    - `mark_card_used()`: 绑卡成功标记为 USED
    - `mark_card_failed()`: 绑卡失败标记，触发熔断器
    - `get_card_inventory_status()`: 库存统计
  - **CreditCard.decrypt_card_info()**: 解密卡号+CVV 为 CardInfo 明文（容器内存中使用）
  - **VirtualCardProvider 抽象接口**: `master/services/card_service.py` — 对接虚拟卡平台 API
    - `@register_card_provider("dubfo")` 装饰器注册 Provider
    - `get_card_provider(source)` 按来源获取 Provider 实例
    - 未来实现：`DubfoProvider` / `NebusProvider` 等

- [x] **tasks.py REQUIRE_CARD 分支** ✅ 已实现
  - 当 `upgrade_strategy == "REQUIRE_CARD"` 时调用 `CardService.get_card_for_task()`
  - 无可用卡片时跳过该任务（记录 skipped_count）
  - 分配成功后 `TaskLog.credit_card_id` 写入 DB

- [x] **完整链路打通** ✅ 已实现
  - `tasks.py` → `enqueue_register_task(credit_card_info=card_info)` → Redis Queue
  - `worker_logic.py` → `WorkerEnv(credit_card_json=json.dumps(card_info))`
  - `WorkerSettings._parse_credit_card_json()` → `card_number/card_expiry/card_cvv`
  - `CursorBot._execute_flow()` → `_fill_credit_card()` → 填写信用卡表单
  - `callback.py` → `mark_card_used()` 成功 / `release_card()` 失败

- [x] **敏感数据安全** ✅ 已实现
  - 信用卡明文仅存在于容器内存
  - 通过 `CREDIT_CARD_JSON` 环境变量传递（容器销毁后自动消失）
  - Master DB 仅存储 `card_id`，不存任何明文卡片信息

---

## Phase 4: 中控调度与 API 交付 (Master Node & API)

> **依赖**：Phase 1（DB）完成即可开始，与 Phase 2.5/3 完全并行。
> Docker SDK 调度在 Worker 注册完成后才能真正联调，但代码实现不依赖 Worker 注册。

- [x] **Task 1: 异步任务队列配置**
  - 引入基于 Redis 的队列 `arq`，接收包含 `platform` 参数的任务指令。
  - 新建 `master/core/redis_pool.py` — Redis 连接池管理（独立于 FastAPI 依赖注入，供 Worker 进程使用）
  - 新建 `master/services/queue_service.py` — 通用任务队列服务（Producer），抽象支持 cursor / windsurf 双平台
  - 新建 `master/services/worker_logic.py` — Arq Worker Job Function 逻辑（Consumer）
  - 新建 `master/services/arq_worker.py` — Arq Worker 独立入口脚本（独立进程模式）
  - 改造 `master/api/tasks.py` — `create_task` 改为写入 Redis 队列而非同步启动容器
  - 新增 `PATCH /api/v1/tasks/{task_id}` — Worker 回调更新任务状态
  - 新增 `GET /api/v1/tasks/queue/stats` — 队列统计查询
  - 扩展 TaskLog 模型：新增 `container_id`、`machine_id`、`source` 字段
  - 创建数据库迁移 `0007_add_queue_fields_to_task_logs`
  - docker-compose.yml 新增 `arq_worker` 服务定义（独立容器，通过 Docker Socket 调度）
  - 设计决策：Consumer 独立进程模式，不与 Master 共用进程

- [x] **Task 2: 一次性执行舱调度 (Docker SDK)** ✅ (Phase 2.75 已实现)
  - 编写 Python Docker SDK 控制逻辑。
  - 接收到任务后，动态 `docker run` 一个包含 Playwright 的 Worker 容器。
  - 将 `platform_id`、代理信息等作为环境变量注入，强约束 `auto_remove=True` 以保证环境隔离。
  - **【增强】新增 `REFRESH_TOKEN` 任务类型**：接受 `{ account_id, email, password, platform }`，执行 token 刷新流程（仅 Cursor 需要）。

- [x] **Task 3: 高并发提卡 API 锁机制** ✅ (Phase 2.75 已实现)
  - 完善 `/api/v1/accounts/fetch` 接口。
  - 使用数据库排他锁 (`SELECT ... FOR UPDATE SKIP LOCKED`) 或 Redis 分布式锁，按平台提取状态为 `AVAILABLE` 的账号并更新为 `DELIVERED`，彻底杜绝高并发下"一号多发"。

- [x] **Task 4: 统一 API Proxy 网关**
  - 将 Cursor 和 Windsurf 的 Proxy 路由统一挂载到 FastAPI 应用中。
  - `POST /v1/chat/completions` 根据请求中的 `model` 或 `platform` 参数路由到对应平台。
  - `GET /health` 返回双平台账号池统计 `{ "cursor": {...}, "windsurf": {...} }`.

---

## Phase 5: Cursor API Proxy 核心实现 (API Proxy Core)

> **依赖**：Phase 2.5（CCS 协议基础）完成。

- [x] **Task 1: OpenAI → Cursor 请求格式翻译器**
  - 实现 `master/protocol/cursor/translator.py`：CCS `cursor-translator.ts` 的 Python 版本。
    - `build_cursor_request(model, body, stream, credentials)` — OpenAI 请求 → Cursor 格式
    - `convert_messages(messages)` — 消息转换:
      - `system` → `user` + `[System Instructions]` 前缀
      - `tool` → `user` + XML 结构化工具结果块
      - `assistant` + `tool_calls` → 保留 tool_calls 元数据
    - `extract_text_content(content)` — 从混合 content 提取纯文本
    - `render_user_content(content, tool_call_meta_map)` — 用户消息渲染

- [x] **Task 2: CursorExecutor — HTTP/2 请求执行器**
  - 实现 `master/protocol/cursor/executor.py`：CCS `cursor-executor.ts` 的 Python 版本。
    - `CursorExecutor` 类:
      - `build_url()` → `https://api2.cursor.sh/aiserver.v1.AiService/StreamChat`
      - `make_http2_request()` — HTTP/2 请求 (使用 `httpx.AsyncHTTP2Client`)
      - `execute(params)` → 统一执行入口 (streaming / non-streaming)
      - `execute_streaming()` — 流式处理，使用 `asyncio.StreamReader`
      - `parse_protobuf_frames()` — 帧迭代器
      - `transform_protobuf_to_sse()` → SSE 流式格式化
    - `StreamingFrameParser` → 逐帧增量解析，返回 `text` / `thinking` / `tool_call` / `error` 事件
    - SSE 输出格式遵循 OpenAI `chat.completion.chunk`:
      - `delta.role = 'assistant'`, `delta.content`
      - `delta.reasoning_content` — 思维链独立字段
      - `delta.tool_calls` — 工具调用分块累积
    - 错误映射: `resource_exhausted` → HTTP 429, `invalid_request_error` → HTTP 400

- [x] **Task 3: Cursor 账号池调度器** 【重大重构：动态超额容忍 + 会话亲和性】
  - 实现 `master/services/cursor_pool_manager.py`。
  - **额度体系**（2025年6月改革后，基于美分而非请求次数）：
    - `credit_base`: 固定 2000 美分（$20，含试用期超额后实际可达 $30-40）
    - `credit_remaining`: 实时余额（可负数，表示超额消耗）
    - `credit_total_spent`: 累计已消耗总量
    - `credit_overage_pct`: 动态超额容忍百分比（初始 0.5，上限 1.0）
    - `effective_limit` = `credit_base * (1 + overage_pct)` — 动态有效上限
  - **动态超额调整算法**：
    - 每 N 次请求（周期）统计消耗情况
    - 高消耗（> 90% 有效上限持续 2 周期）→ `overage_pct += 0.1`（最多到 1.0，即 $40）
    - 低消耗（< 50% 有效上限持续 3 周期）→ `overage_pct -= 0.1`（最少到 0.5，即 $30）
    - 根据实际运行数据自学习，动态适配账号真实消费能力
  - **剔除触发条件**：
    - 余额 ≤ 0 且累计消耗 > 动态有效上限 → `EXHAUSTED`
    - 试用期到期（`trial_end_at < NOW()`）→ `EXPIRED`
    - `consecutive_failures >= 5` → `BANNED`
  - **会话亲和性（Session Affinity）**：
    - 同一 `user_id` 尽量打到同一账号，除非账号被禁用/过期
    - 新增 `CursorUserBinding` 表：`user_id` → `account_pool_id` 绑定关系
    - 亲和性命中 → 直接返回绑定账号（score +1000 加权优先）
    - 绑定账号不可用时自动解绑（记录 `unbind_reason`），重新评分选号
  - **选号评分公式**：
    ```
    score = (is_affinity_match) * 1000                         # 亲和性命中优先
          + (credit_remaining / effective_limit) * 0.45       # 剩余额度比例
          + (trial_days_left / 14) * 0.25                        # 剩余试用天数
          + (health_score / 100) * 0.15                          # 健康分
          - (consecutive_failures * 8)                           # 失败惩罚
    ```
  - `CursorPoolManager` 类:
    - `select_account(user_id)` — 亲和性优先 + 评分选号
    - `report_success(account_id, spent_cents)` — 成功调用，更新余额，重置周期计数
    - `report_failure(account_id, error)` — 失败调用，健康分衰减
    - `sync_credit_from_api(account_id)` — 调用 `GetCurrentPeriodUsage` 校正余额
    - `adjust_overage(account_id)` — 动态调整超额容忍参数
    - `check_expiration()` — 每日检查试用到期
    - `get_pool_stats()` — 返回池统计
  - `CursorTokenRefreshScheduler` 定时任务: 每小时调用 `GetCurrentPeriodUsage` 同步余额
  - 账号锁定: 使用 Redis 分布式锁，确保同一账号同一时间只处理一个请求

- [x] **Task 4: Cursor API 路由接入**
  - 实现 `master/api/routes/cursor_proxy.py`。
    - `POST /v1/chat/completions` (platform=cursor):
      - 从 body 提取 `model`, `messages`, `stream`, `tools`, `reasoning_effort`
      - 调用 `CursorPoolManager.select_account()` 选择账号
      - 调用 `CursorExecutor.execute()` 执行请求
      - 正确处理 streaming response（使用 `StreamingResponse` 返回 SSE）
    - `GET /v1/models` (platform=cursor):
      - 从健康账号查询可用模型列表
      - 返回 OpenAI 模型列表格式
    - 异常处理: 401 → 账号过期切换，429 → 切换账号重试，5xx → 降级

---

## Phase 6: Windsurf API Proxy 核心实现 (Windsurf gRPC/Protobuf)

> **依赖**：Phase 2.5（CCS 协议基础）完成即可启动协议开发。
> ⚡ **可提前开始**：`WindsurfPoolManager`（Task 3）仅依赖 DB 表定义，不依赖协议实现，可在 Phase 2.5 完成前独立开发。
>
> ⚠️ **注意**：Task 1-4 代码实现已全部完成。protobuf 字段编号（schema.py）基于 codeium.el 源码 + 错误日志推断，**需抓包实测校正**。

> ⏳ **待办**：
> - 使用 WIRESHARK_CAPTURE_GUIDE.md 进行实测抓包
> - 校正 schema.py 中的 StreamResponseField 字段编号
> - 验证 Windsurf API 响应格式

- [x] **Task 1: Windsurf 协议分层与逆向规划** ✅
  - Connect RPC over HTTP/2 + gzip 压缩已确认
  - AI 聊天端点确认为 `GetStreamingExternalChatCompletions`
  - Windsurf 使用 `server.codeium.com` (Google Cloud) 作为后端
  - 抓包工具已完成：WIRESHARK_CAPTURE_GUIDE.md + 深度分析脚本
  - **确认 Windsurf 协议分层**：
    - `Codeium` 体系中存在两套协议：
      - `ApiServerService` (`exa.api_server_pb`)：代码补全 `GetCompletions`
      - `LanguageServerService` (`exa.language_server_pb`)：AI 聊天 `GetChatMessage`
    - Windsurf 与 Codeium 共用同一后端 `server.codeium.com`，区别仅在于插件客户端不同
    - 参考 `codeium.el` 源码（`/exa.language_server_pb.LanguageServerService/<api>`）确认端点
  - **AI 聊天（Cascade）逆向验证**：
    - 使用 Browser DevTools 抓取 Windsurf IDE 插件的实际通信：
      - 确认 `GetChatMessage` 的 protobuf 请求/响应结构
      - 确认 Headers、认证方式、流式响应格式
    - 将逆向结果记录到 `docs/windsurf_api_discovery.md`

- [x] **Task 2: Windsurf Protocol 实现** ✅
  - schema.py: protobuf 字段常量、TypedDict 类型定义
  - encoder.py: Varint 编码、Connect RPC 帧封装
  - decoder.py: Varint 解码、Connect RPC 帧解析、protobuf 字段提取
  - stream_parser.py: 流式响应增量解析器
  - translator.py: OpenAI ↔ Windsurf 消息格式转换
  - client.py: WindsurfClient (HTTP/2 + gzip + 流式 SSE)
  - 实现 `master/protocol/windsurf/schema.py`：
    - 参考 `codeium.el` 中定义的 protobuf message 结构
    - 定义 `GetCompletionsRequest/Response`、`GetChatMessageRequest/Response` 等类型
    - 字段类型注解：`WindsurfMessage`, `WindsurfTool`, `WindsurfCredentials`
  - 实现 `master/protocol/windsurf/encoder.py`：
    - Protobuf Varint 编码（与 CCS 协议共用底层实现）
    - `encode_message()` 消息体编码
    - `wrap_gRPC_frame()` gRPC 帧封装
  - 实现 `master/protocol/windsurf/decoder.py`：
    - Protobuf Varint 解码
    - `parse_gRPC_frame()` 帧解析
    - `extract_text_from_response()` 文本提取
  - 实现 `master/protocol/windsurf/client.py`：
    - `WindsurfClient` 类：
      - `__init__(access_token)` — 携带 Bearer Token
      - `get_completions()` → gRPC `GetCompletions`
      - `get_chat_message()` → gRPC `GetChatMessage`（AI 聊天，需逆向确认）
      - `heartbeat()` → 心跳检测
    - `WindsurfTranslator` 类（服务 API 用户 + 路由 B）：
      - `openai_to_windsurf(body)` — OpenAI 请求 → Windsurf 格式（API 用户场景）
      - `ccs_to_windsurf(ccs_request)` — **CCS protobuf → Windsurf protobuf**（路由 B：Cursor IDE → Windsurf 云端）
      - `windsurf_to_openai_chunk(chunk)` — Windsurf 响应 → OpenAI SSE chunk
      - 流式 SSE 格式化（`delta.role`, `delta.content` 等）

- [x] **Task 3: Windsurf 账号池调度器** ✅ 已完成
  - 选号策略：健康分降序 + 最近最少使用轮询
  - 健康分管理：成功 +5、失败 -15
  - Redis 分布式账号锁（TTL 30s）
  - 失败计数与封禁检测（阈值 5 次）
  - 实现 `master/services/windsurf_pool_manager.py`。
  - `WindsurfPoolManager` 类：
    - `select_account()` — 按策略选择健康账号（健康分降序、最近最少使用）
    - `mark_failed(account_id)` — 失败计数 + 健康分衰减
    - `mark_success(account_id)` — 成功计数 + 健康分恢复
    - `get_healthy_accounts()` — 过滤掉封禁/异常的账号
  - **注意**：Windsurf Token 无固定过期时间（初步判断），无需 Token 刷新定时任务
  - 账号锁定：使用 Redis 分布式锁，确保同一账号同一时间只处理一个请求

- [x] **Task 4: Windsurf API 路由接入** ✅ 已完成
  - POST /v1/chat/completions：WindsurfPoolManager + WindsurfClient
  - GET /v1/models：返回 Windsurf 支持模型列表
  - 流式/非流式均已实现，支持重试和错误处理
  - 注意：protobuf 字段编号需抓包实测校正
  - 实现 `master/api/routes/windsurf_proxy.py`。
  - `POST /v1/chat/completions` (platform=windsurf)：
    - 从 body 提取 `model`, `messages`, `stream`, `tools`
    - 调用 `WindsurfPoolManager.select_account()` 选择账号
    - 调用 `WindsurfClient.get_chat_message()` 执行请求
    - 流式响应（使用 `StreamingResponse` 返回 SSE）
  - `GET /v1/models` (platform=windsurf)：
    - 返回 Windsurf 可用模型列表
  - `GET /api/v1/windsurf/accounts` (内部接口)：
    - 返回 Windsurf 账号池统计

---

## Phase 7: 配额与认证基础设施 (Quota & Auth Infrastructure)

> **依赖**：Phase 1（DB 建表）完成即可开始，与 Phase 5/6 完全并行。
> QuotaMiddleware 是 IDE 插件路由（Phase 8）的必须前置。

- [x] **Task 1: 平台池配置 CRUD 接口** ✅ 已实现
  - `GET /api/v1/pool-config` — 查询所有平台池配置
  - `PUT /api/v1/pool-config/{platform_id}` — 更新指定平台池配置（min/max/batch_size/interval）
  - `POST /api/v1/pool-config/{platform_id}/trigger` — 手动立即触发一次补号（绕过 min_size 检查）
  - `GET /api/v1/pool-config/{platform_id}/stats` — 返回当前池大小、最后补号时间等统计

- [x] **Task 2: API-Key 生成与管理接口** ✅ 已实现
  - `POST /api/v1/keys` — 创建新 Key（传入 user_id/platform/name/plan_id），返回 key_id + 完整 Key（一次性展示）
  - `GET /api/v1/keys` — 列出当前用户的所有 Key（含 plan 信息，不展示完整 Key）
  - `GET /api/v1/keys/{key_id}` — 查询指定 Key 的详细信息（含剩余配额）
  - `DELETE /api/v1/keys/{key_id}` — 注销 Key（软删除，is_active=False）
  - `PATCH /api/v1/keys/{key_id}` — 更新 Key 信息（name / plan_id / platform）

- [x] **Task 3: 配额计划管理接口（管理员）** ✅ 已实现
  - `GET /api/v1/plans` — 列出所有配额计划
  - `POST /api/v1/plans` — 新增配额计划（管理员）
  - `PUT /api/v1/plans/{plan_id}` — 更新配额计划（管理员）
  - `GET /api/v1/plans/{plan_id}/stats` — 查看某计划下所有 Key 的用量聚合统计

- [x] **Task 4: 配额校验中间件 (QuotaMiddleware)** ✅ 已实现
  - 实现 `master/core/quota_middleware.py`
  - 挂载到所有 `/v1/chat/completions` 路由，优先于平台路由执行
  - 实现 `increment_quota(api_key_id, platform)` 异步增量函数（使用 Redis 缓存 + 批量写 DB 防惊群）
  - 配额耗尽时返回标准 429 响应，包含 `X-Quota-Reset-At` 响应头
  - **配额校验流程**：
    ```
    请求到达 /v1/chat/completions
        │
        ├─→ 提取 Authorization: Bearer {api_key}
        │       └─ 无 Key → 401 Unauthorized
        │
        ├─→ 验证 Key 有效性（哈希比对，is_active=True，未过期）
        │       └─ 无效 → 401 Unauthorized（reason: invalid_key / expired_key / inactive_key）
        │
        ├─→ 校验平台权限（Key.platform vs 请求 platform）
        │       └─ 不匹配 → 403 Forbidden（reason: platform_not_allowed）
        │
        ├─→ 查询/创建 ApiKeyQuota（根据 plan.period 计算当前周期）
        │       ├─ period='day':     周期 = 当天 00:00 UTC
        │       ├─ period='week':    周期 = 本周一 00:00 UTC
        │       └─ period='month':   周期 = 本月1日 00:00 UTC
        │
        ├─→ 判断 used_count >= limit_count
        │       └─ 超限 → 429 Too Many Requests（reason: quota_exceeded, reset_at=xxx）
        │
        ├─→ 请求放行 → 调用对应平台账号池
        │
        └─→ (异步) increment used_count + 写入 UsageLog
    ```

- [x] **Task 5: 用量查询与统计接口** ✅ 已实现
  - `GET /api/v1/keys/{key_id}/usage` — 查询该 Key 的用量明细（分页，支持按 day/week/month 聚合）
  - `GET /api/v1/keys/{key_id}/quota` — 查询当前配额状态（plan / used / limit / reset_at）
  - `GET /api/v1/admin/usage-overview` — 管理员全平台用量概览（总调用量 / 各平台占比 / Top 10 用户）

- [x] **Task 6: 配额重置定时任务 (QuotaResetScheduler)** ✅ 已实现
  - `master/services/quota_reset_scheduler.py` — 完整实现
  - 每分钟扫描 `period_end < NOW()` 的过期记录
  - 通过 QuotaPlan 计算下一个周期起止时间，UPSERT 新周期记录（used_count=0）
  - 精确删除 Redis 旧周期缓存 key（`quota:{api_key_id}:{period_key}`）
  - 使用 Redis 分布式锁（`scheduler:lock:quota_reset`，TTL 120s）防止多实例并发
  - APScheduler 每分钟调度，已集成到 `main.py` lifespan 统一启停

---

## Phase 8: IDE 插件三路路由劫持转发支持 (IDE Plugin Routing)

> **依赖**：Phase 5（Cursor API Proxy）、Phase 6（Windsurf API Proxy）、Phase 7（QuotaMiddleware）全部完成。

- [x] **Task 1: 凭证替换层重构** ✅ 已实现

  路由 A/B/C 共用统一的凭证替换接口，但内部按目标平台分流：

  - [x] **Task 1.1: Cursor 凭证替换（路由 A 专用）** ✅ 已实现
    - 实现 `master/protocol/cursor/credential_replacer.py`：
      - `replace(original_headers, original_body, user_id, keep_lock)` — 路由 A
      - 从 `cursor_account_pool` 选取健康账号
      - 替换 `Authorization` + `x-cursor-checksum` headers（通过 `build_cursor_connect_headers`）
      - protobuf body 原样透传
      - 支持 `keep_lock=True` 保留分布式锁（流式响应场景）

  - [x] **Task 1.2: Windsurf 凭证替换（路由 B/C 专用）** ✅ 已实现
    - 实现 `master/protocol/windsurf/credential_replacer.py`：
      - `replace(original_headers, original_body, keep_lock)` — 路由 B/C
      - 从 `windsurf_account_pool` 选取健康账号
      - 返回替换后的 `access_token`
      - 支持 `keep_lock=True` 保留分布式锁（流式响应场景）

  - [x] **Task 1.3: 统一凭证替换入口** ✅ 已实现
    - 实现 `master/protocol/credential_router.py`：
      - `route_and_replace(target, routing_mode, model, ...)` — 统一入口
      - 四层决策链：`?target=` > `routing_mode` > model 前缀 > 默认 cursor
      - 分发到 `CursorCredentialReplacer`（路由 A）或 `WindsurfCredentialReplacer`（路由 B/C）
      - `routing_mode` 来源：`api_keys` 表 `routing_mode` 字段

- [x] **Task 2: IDE 插件三路路由接入** ✅ 已实现

  ### 路由总览

  | 路由 | 来源 | 转发目标 | 端点路径 | 依赖 |
  |:---:|------|---------|----------|------|
  | **A** | Cursor IDE | Cursor 云端 (api2.cursor.sh) | `/v1/ide/chat/completions?target=cursor` | Phase 5 |
  | **B** | Cursor IDE | Windsurf 云端 (server.codeium.com) | `/v1/ide/chat/completions?target=windsurf` | Phase 5 + Phase 6 |
  | **C** | Windsurf IDE | Windsurf 云端 (server.codeium.com) | `/v1/windsurf/chat/completions` | Phase 6 |

  - [x] **Task 2.1: Cursor IDE 插件路由端点（路由 A + 路由 B）** ✅ 已实现
    - 实现 `master/api/ide_plugin_proxy.py`：
      - `POST /v1/ide/chat/completions?target=cursor` — 路由 A
        - 接收插件转发的原始 CCS HTTP 请求（headers + binary body）
        - `CursorPoolManager.select_account()` 选择健康账号
        - `CursorExecutor` 替换凭证后转发到 api2.cursor.sh
        - 流式 SSE 响应返回插件端
      - `POST /v1/ide/chat/completions?target=windsurf` — 路由 B
        - 接收插件转发的原始 CCS HTTP 请求
        - `ccs_to_windsurf_messages()` + `ccs_to_windsurf_model()` 提取并转换消息格式
        - `WindsurfPoolManager.select_account()` 选择健康账号
        - `WindsurfClient` 替换 Token 后转发到 server.codeium.com
        - 流式 SSE 响应返回插件端
      - `POST /v1/ide/completions` — Cursor 代码补全劫持（路由 A，非流式）
        - 透传原始 protobuf body 到 dumb model 端点
      - `GET /v1/ide/chat/models` — 插件可用模型查询
      - `GET /v1/ide/health` — 插件心跳检测

  - [x] **Task 2.2: Windsurf IDE 插件路由端点（路由 C）** ✅ 已实现
    - 实现 `master/api/windsurf_plugin_proxy.py`：
      - `POST /v1/windsurf/chat/completions` — 路由 C
        - 接收 Windsurf 插件转发的 gRPC-Web / Connect RPC 请求
        - `_parse_windsurf_plugin_request()` 解码 protobuf body 提取 messages + model
        - `WindsurfPoolManager.select_account()` 选择健康账号
        - `WindsurfClient` 替换 Token 后转发到 server.codeium.com
        - 流式 SSE 响应返回插件端
      - `GET /v1/windsurf/health` — Windsurf 插件心跳检测

  - [x] **Task 2.3: API-Key 认证集成** ✅ 已实现
    - IDE 路由挂载到 `/v1` 前缀，自动经过 QuotaMiddleware 配额校验
    - 插件端携带 `Authorization: Bearer {api_key}` 访问各端点
    - 路由模式由 `api_keys.routing_mode` 决定，或由插件显式传 `?target=` 参数覆盖
    - `routing_mode` 支持：`cursor`（路由 A）、`windsurf`（路由 B/C）、`auto`（自动判断）

---

## Phase 9: 自动账号池补充 (Auto-Replenishment)

> **依赖**：Phase 3（状态机 + 凭证提取）、Phase 4（Docker 调度）、Phase 8（IDE 路由）全部完成。

- [x] **Task 1: 补号任务与普通注册任务的区分** ✅ 已实现
  - `TaskLog.source` 字段已存在（`server_default='manual'`），`_dispatch_replenish_tasks` 显式写 `source='auto_replenish'`
  - 手动触发（`/pool-config/{id}/trigger`）的任务 `source='manual'`
  - 两者的注册流程完全相同，区别在于触发来源和统计归因

- [x] **Task 2: 自动补充调度器 (PoolReplenishmentScheduler)** ✅ 已实现
  - 实现 `master/services/pool_replenishment_scheduler.py`
  - APScheduler 每 30s 全局轮询（应用层通过 `pool_interval_seconds` 控制各平台独立间隔）
  - Redis 分布式锁（`replenish:lock:{platform_key}`，TTL 300s）防多实例并发
  - Redis 冷却期 Key（`replenish:cooldown:{platform_key}`，TTL=`pool_interval_seconds`）
  - **调度流程**：
    ```
    APScheduler 每 30s 轮询:
        → 获取 Redis 分布式锁（防多 Master 并发）
        → 检查冷却期 Redis Key（防止短时间重复触发）
        → 遍历所有 platform_pool_config（pool_enabled = TRUE）
        → 查询该平台可用账号数 (Account.status=AVAILABLE, health_score > 0)
        → 可用数 < pool_min_size:
            → 计算需补充数量 = min(pool_batch_size, pool_max_size - 当前数)
            → 生成 replenish_batch_size 个 RPA 注册任务入 Redis 队列
            → 设置冷却期 Redis Key
            → 更新 last_replenishment_at
        → 释放锁
    ```

- [x] **Task 3: 手动触发端点完善** ✅ 已实现
  - `POST /api/v1/pool-config/{platform_id}/trigger` — 绕过冷却期和 min_size 强制补号
  - `GET /api/v1/pool-config/{platform_id}/replenish/history` — 补号历史查询（按 `source='auto_replenish'` 过滤）
  - 实现 `master/services/pool_replenishment_service.py`

- [x] **Task 4: 补号统计与历史** ✅ 已实现
  - `platform_configs` 表新增 `replenish_success_count` / `replenish_fail_count` 字段（DB 迁移 `0010`）
  - `callback.py` 的 `_update_replenish_stats()` 在任务完成时自动递增统计
  - `/pool-config/{id}/stats` 响应包含补号成功/失败次数
  - `/pool-config` 列表响应包含补号成功/失败次数

- [x] **Task 5: 统一池大小查询服务** ✅ 已实现
  - 实现 `master/services/pool_size_service.py`
  - `get_pool_stats(platform_key)` — Cursor 和 Windsurf 均支持，返回 available_count / healthy_count / need_replenishment
  - 被 Scheduler 和 `/pool-config/{id}/stats` 共同依赖
  - Arq Cron `check_pool_replenishment` 已禁用，避免双重调度

---

## Phase 10: 测试与部署验收 (Testing & Deployment)

> **依赖**：Phase 9（自动补号）完成，所有代码实现完毕。

- [ ] **Task 1: 多平台端到端测试 (E2E)**
  - 编写 `tests/test_workflow.py`。
  - 模拟 Cursor 账号注册 + 入池 + API 转发全链路。
  - 模拟 Windsurf 账号注册 + 入池 + API 转发全链路。

- [ ] **Task 2: CCS 协议专项测试**
  - 编写 `tests/test_cursor_protocol.py`:
    - `test_checksum_generation` — 验证 Jyh XOR 算法与 CCS 一致
    - `test_protobuf_encode_decode` — 验证 request/response 编解码正确性
    - `test_streaming_frame_parser` — 验证增量 SSE 流输出
    - `test_translator_openai_to_cursor` — 验证消息格式转换

- [ ] **Task 3: Windsurf API 专项测试**
  - 编写 `tests/test_windsurf_client.py`:
    - `test_gRPC_frame_encode_decode` — 验证 Windsurf gRPC 帧编解码
    - `test_chat_completion` — 验证 `GetChatMessage` 聊天补全接口（需逆向确认后实现）
    - `test_openai_translation` — 验证 OpenAI → Windsurf 格式转换

- [ ] **Task 4: 账号池负载均衡测试**
  - 模拟 N 个并发请求（Cursor + Windsurf 分别测试）:
    - 同一账号不会被并发使用（Redis 锁生效）
    - Rate Limit 后自动切换账号（Cursor）
    - Token 过期后自动触发刷新（Cursor）
    - 账号全部耗尽时的降级策略

- [ ] **Task 5: 僵尸容器清理守护进程**
  - 编写定时任务，定期扫描并强制 kill 掉运行超过 10 分钟的异常卡死容器。

- [ ] **Task 6: 部署与扩展文档生成**
  - 编写 `README.md`，包含服务器环境要求和一键启动指令。
  - 编写**《平台接入指南》**，说明如何通过新增 Plugin 脚本和插入一条数据库记录，在 10 分钟内支持一个全新的 AI 工具平台。
