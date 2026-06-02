# Phase 3: 核心业务工作流串联 — 设计文档

> 本文档描述 Phase 3（核心业务工作流串联）的技术设计细节，涵盖 IMAP 动态接码、状态机调度、权益策略分发、信用卡熔断四大模块。

---

## 一、整体架构

```
┌─────────────────────────────────────────────────────────────────┐
│                        Master Node                              │
│                                                                 │
│  ┌──────────────┐   ┌──────────────────────────────┐   ┌──────────┐│
│  │  Task Queue  │──▶│  WorkflowOrchestrator       │──▶│  DB      ││
│  │  (DB/Pending)│   │  (状态机调度)                 │   │ (accounts││
│  └──────────────┘   │                              │   │ /pool)   ││
│                     │  INIT ─ REGISTERING ─       │   └──────────┘│
│                     │  WAITING_CODE ─             │               │
│                     │  GETTING_PRO ─ SUCCESS/FAIL│               │
│                     └──────────────┬──────────────┘               │
│                                    │                              │
│  ┌──────────────┐   ┌──────────────┴──────────────┐              │
│  │ CardCircuit  │◀──│  Master 回调接口            │◀──────┐     │
│  │ Breaker      │   │  POST /internal/task/{id}/  │      │      │
│  └──────────────┘   │  callback                    │      │      │
│                     └──────────────────────────────┘      │      │
│                                                          │      │
└──────────────────────────────────────────────────────────│──────┘
                                                           │
┌──────────────────────────────────────────────────────────│────────┐
│                        Docker Network                      │        │
│                                                           │        │
│  ┌────────────────┐    ┌─────────────────────────────┐ │        │
│  │ Worker Container│◀───│ docker run --env CURSOR_   │ │        │
│  │ (auto_remove)   │    │ MACHINE_ID=xxx              │ │        │
│  │                 │    │ EMAIL=xxx                  │ │        │
│  │  ┌───────────┐ │    │ MAIL_SENDER=xxx            │ │        │
│  │  │ CursorBot │ │    │ MAIL_KEYWORD=xxx           │ │        │
│  │  │ WindsurfBot│ │    │ PLATFORM_KEY=cursor        │ │        │
│  │  └─────┬─────┘ │    └─────────────────────────────┘ │        │
│  │        │       │                                     │        │
│  │  ┌─────┴─────┐ │                                     │        │
│  │  │ IMAP Client│ │                                     │        │
│  │  │ (动态参数) │ │                                     │        │
│  │  └───────────┘ │                                     │        │
│  │        │       │                                     │        │
│  │        ▼       │                                     │        │
│  │  ┌───────────┐ │                                     │        │
│  │  │ Playwright│ │                                     │        │
│  │  │ (RPA Flow)│ │                                     │        │
│  │  └───────────┘ │                                     │        │
│  └────────────────┘                                     │        │
└─────────────────────────────────────────────────────────────────┘
```

---

## 二、参数传递链路

从 `PlatformConfig`（DB）到 `Bot`（Worker）的全链路参数传递：

```
PlatformConfig (DB)
  ├── platform_key    ────────────────────────────────────── PLATFORM_KEY
  ├── mail_sender      ─────────────────────────── MAIL_SENDER
  ├── mail_keyword     ────────────────────────── MAIL_KEYWORD
  ├── promo_code       ────────────────────────── PROMO_CODE
  └── upgrade_strategy  ────────────────────────── UPGRADE_STRATEGY
         │
         ▼
  docker_scheduler.launch_cursor_task(...)
         │
         ▼
  WorkerEnv.to_dict() → Docker 容器环境变量
         │
         ▼
  WorkerSettings (pydantic_settings.BaseSettings)
         │
         ├── platform_key: PLATFORM_KEY
         ├── mail_sender: MAIL_SENDER
         ├── mail_keyword: MAIL_KEYWORD
         ├── promo_code: PROMO_CODE
         └── upgrade_strategy: UPGRADE_STRATEGY
         │
         ▼
  BrowserProfile(extra={
      "mail_sender": ...,
      "mail_keyword": ...,
      "promo_code": ...,
  })
         │
         ▼
  CursorBot / WindsurfBot
         │
         ├── MAIL_SENDER, MAIL_KEYWORD → _imap_fetch_code()
         └── PROMO_CODE → _apply_promo_code() / _activate_pro()
```

---

## 三、状态机设计

### 3.1 状态流转图

```
PENDING
   │
   ▼
INIT ──────────────────────────────────────────────────── (任务初始化，容器启动)
   │
   ▼
REGISTERING ──────────────────────────────────────────── (RPA 正在执行注册表单)
   │
   ▼
WAITING_CODE ─────────────────────────────────────────── (等待邮箱验证码)
   │                                                        ▲
   │   [IMAP 轮询验证码]                                      │
   │         │                                              │
   │         ▼ (超时不返回)                                  │
   │   CODE_FAILED ──► FAILED ─────────────────────────────┘
   │
   ▼ (验证码通过)
GETTING_PRO_OR_BINDING
   │
   ├─ upgrade_strategy == REQUIRE_CARD
   │     ├─ BINDING_CARD ──► (绑卡成功) ──► CARD_BOUND ──► SUCCESS
   │     └─ (绑卡失败)    ──► CARD_REJECTED ──► FAILED ──► [触发 BIN 熔断]
   │
   ├─ upgrade_strategy == PROMO_CODE
   │     ├─ APPLYING_PROMO ──► (填写邀请码) ──► PROMO_APPLIED ──► SUCCESS
   │     └─ (邀请码无效) ──► FAILED
   │
   └─ upgrade_strategy == NONE
         └─ (无需操作) ──► SUCCESS
             │
             ▼
         [提取凭证] → POST /internal/task/{id}/callback → Account + Pool
```

### 3.2 TaskSubStatus 子状态定义

扩展 `TaskStatus` 为支持子状态：

```python
class TaskSubStatus(StrEnum):
    """GETTING_PRO_OR_BINDING 阶段的子状态."""
    BINDING_CARD = "BINDING_CARD"
    CARD_BOUND = "CARD_BOUND"
    CARD_REJECTED = "CARD_REJECTED"
    APPLYING_PROMO = "APPLYING_PROMO"
    PROMO_APPLIED = "PROMO_APPLIED"
```

### 3.3 状态持久化

TaskLog 表新增字段：

```sql
ALTER TABLE task_logs ADD COLUMN sub_status VARCHAR(32);
ALTER TABLE task_logs ADD COLUMN step_detail VARCHAR(256);
ALTER TABLE task_logs ADD COLUMN credentials_snapshot JSONB;
```

---

## 四、Master 回调接口设计

### 4.1 请求格式

`POST /internal/task/{task_id}/callback`

```json
{
  "status": "SUCCESS",
  "sub_status": "CARD_BOUND",
  "credentials": {
    "platform_key": "cursor",
    "email": "test@example.com",
    "access_token": "user_xxx::...",
    "machine_id": "abcd1234...",
    "token_imported_at": "2026-04-10T12:00:00Z",
    "session_cookies": {...},
    "local_storage": {...},
    "bearer_token": "...",
    "account_level": "PRO_TRIAL",
    "trial_end_date": "2026-04-24T12:00:00Z"
  },
  "card_info": {
    "card_bin": "411111",
    "last_four": "1111"
  },
  "screenshot_base64": "...",
  "error_message": null,
  "step_detail": "Token extracted successfully"
}
```

### 4.2 响应格式

```json
{
  "code": 0,
  "message": "OK",
  "data": {
    "task_id": 123,
    "account_id": 456,
    "pool_id": 789,
    "pool_type": "cursor_account_pools"
  }
}
```

### 4.3 回调类型

| 回调类型 | status | 说明 |
|---------|--------|------|
| 阶段推进 | `REGISTERING` / `WAITING_CODE` / `GETTING_PRO` | Worker 推进状态，Master 更新 DB |
| 成功完成 | `SUCCESS` | Worker 上报凭证，Master 写入 Account + Pool |
| 失败 | `FAILED` / `CODE_FAILED` | Worker 上报错误，Master 标记任务失败 |
| 绑卡结果 | `CARD_BOUND` / `CARD_REJECTED` | 触发信用卡 BIN 熔断检测 |
| 崩溃上报 | `CRASHED` | Worker 异常退出，上报截图 |

---

## 五、WorkflowOrchestrator 设计

### 5.1 核心职责

- 管理每个任务的生命周期状态
- 驱动 Worker 执行进度（通过 Docker 容器生命周期）
- 接收 Worker 回调，更新 DB 状态
- 根据 `upgrade_strategy` 分发权益获取流程
- Token 刷新时重新编排注册流程（复用 orchestrator）

### 5.2 关键方法

```python
class WorkflowOrchestrator:
    """任务全生命周期状态机调度器."""

    async def start_task(self, task_id: int) -> Container:
        """启动注册任务：分配资源、生成 machine_id、启动 Worker 容器."""

    async def on_worker_callback(self, task_id: int, callback: WorkerCallback) -> None:
        """处理 Worker 回调：更新状态、写凭证、触发熔断."""

    async def on_task_success(self, task_id: int, credentials: Credentials) -> TaskResult:
        """任务成功：写入 Account + CursorAccountPool/WindsurfAccountPool."""

    async def on_task_failure(self, task_id: int, error: str) -> None:
        """任务失败：标记 TaskLog 失败，记录错误."""

    async def on_card_rejected(self, card_bin: str, card_id: int | None) -> None:
        """绑卡被拒：触发 CardBINCircuitBreaker 检测."""

    def get_task_progress(self, task_id: int) -> TaskProgress:
        """获取任务当前进度（状态、子状态、step_detail）."""
```

---

## 六、CardBINCircuitBreaker 设计

### 6.1 核心规则

- **触发条件**：任意平台（Cursor/Windsurf）绑卡被拒
- **熔断阈值**：同一 `card_bin` 累计失败 3 次
- **冷却时间**：30 分钟（防止频繁触发）
- **影响范围**：将该 BIN 的所有卡片状态置为 `BLOCKED`

### 6.2 实现要点

```python
class CardBINCircuitBreaker:
    """信用卡 BIN 跨平台熔断器.

    在任意平台的绑卡被拒事件触发时，累加对应 BIN 的失败计数。
    当失败计数达到阈值（默认 3），将该 BIN 的所有卡片标记为 BLOCKED。
    """

    async def record_card_rejection(
        self, card_bin: str, card_id: int | None = None
    ) -> CircuitBreakerResult:
        """记录一次绑卡被拒事件.

        Returns:
            CircuitBreakerResult: 包含触发状态、该 BIN 累计失败次数、是否已熔断
        """
```

### 6.3 冷却期机制

- 在 `credit_cards` 表存储 `last_fail_at` 和 `fail_count`
- 冷却期内（30 分钟）的失败事件不累加计数
- 冷却期结束后，`fail_count` 清零

---

## 七、文件清单与变更概览

| 文件路径 | 变更类型 | 说明 |
|---------|---------|------|
| `master/api/callback.py` | **新增** | Worker 回调接口，接收凭证上报 |
| `master/services/workflow_orchestrator.py` | **新增** | 状态机调度器，管理任务全生命周期 |
| `master/services/card_circuit_breaker.py` | **新增** | 信用卡 BIN 熔断器 |
| `worker/main.py` | **修改** | 扩展环境变量接收，调用 orchestrator 状态回调 |
| `worker/bot/models.py` | **修改** | `BrowserProfile` 增加 `mail_sender / mail_keyword` |
| `worker/bot/plugins/cursor_bot.py` | **修改** | 移除硬编码 MAIL_SENDER/MAIL_KEYWORD，从 profile 读取 |
| `worker/bot/plugins/windsurf_bot.py` | **修改** | 同上 |
| `master/models/enums.py` | **修改** | 新增 `TaskSubStatus` 子状态枚举 |
| `master/core/docker_scheduler.py` | **修改** | `WorkerEnv` 增加 `platform_key / mail_sender / mail_keyword / promo_code / upgrade_strategy` |
| `docs/phase3_design.md` | **新增** | 本设计文档 |

---

## 八、实现顺序（推荐）

1. **Step 1**: `WorkerSettings` 扩展 + `BrowserProfile` 字段增加（基础设施）
2. **Step 2**: `CursorBot` / `WindsurfBot` 改为从 `profile` 读取邮件参数
3. **Step 3**: `Worker main.py` 集成动态参数到 `BrowserProfile`
4. **Step 4**: `Master` 回调接口（凭证上报）
5. **Step 5**: `WorkflowOrchestrator`（状态机核心）
6. **Step 6**: `CardBINCircuitBreaker`（风控熔断）
7. **Step 7**: 端到端联调 + 更新执行计划

---

## 九、注意事项

1. **Worker 崩溃兜底**：Worker 必须始终回调，即使异常退���也应调用 `/internal/task/{task_id}/callback` 状态为 `CRASHED`
2. **幂等性**：回调接口需处理重复回调（Worker 可能在超时后重试）
3. **截图上报**：`screenshot_base64` 仅在崩溃或失败时填写，正常成功时为 `null`
4. **Token 过期**：成功后计算 `token_expires_at = imported + 24h`（Cursor），Windsurf 无此字段
5. **凭证安全**：`access_token` / `session_cookies` 等敏感字段在传输和存储时需考虑加密（当前使用 DB 列加密）