# 当前项目剩余问题补充报告

评估日期：2026-05-26

这份补充报告只记录本轮重新核对后，仍然成立的遗留问题。已在上一版报告里明确归档的修复项，这里不重复展开。

## 结论摘要

当前项目的主链路比前一轮更完整，但仍然有几类问题没有收口：

- 有些核心逻辑会直接导致运行时异常。
- 有些前后端接口已经出现明显契约错位，页面能打开但数据拿不到，或按钮点击后失效。
- 有些统计口径有误，会把指标算偏。
- 还有几处业务状态没有真正统一，后续回写会被卡住。

## 仍然存在的高风险问题

### 1. API Key 创建时验证了 `plan_id`，但没有真正持久化

文件：[`master/api/api_keys_service.py`](../master/api/api_keys_service.py)

位置：`create_api_key()`

现象：

- 之前 `validate_plan(db, request.plan_id, request.tier)` 会校验套餐。
- 但 `new_key = ApiKeyModel(...)` 里没有写 `plan_id=request.plan_id`。
- 这会导致 Key 创建出来后仍然是老的 `tier/quota_total` 模式，`plan` 永远挂不上。

影响：

- 套餐制配额实际上不会生效。
- 后续 `/quota`、`usage-overview`、按计划统计都会偏离预期。

状态：

- 已修复：`create_api_key()` 现在会持久化 `plan_id`。

### 2. Windsurf 账号锁等待逻辑调用了不存在的 `redis.sleep`

文件：[`master/services/windsurf_pool_manager.py`](../master/services/windsurf_pool_manager.py)

位置：`acquire_windsurf_account_lock()`

现象：

- 代码写的是 `await redis.sleep(interval)`。
- `redis.asyncio` 没有这个方法。

影响：

- 一旦进入锁等待分支，会直接抛异常。
- Windsurf 账号池并发获取逻辑不稳定。

### 3. 自动补号调度器的数据库会话生命周期不对

文件：[`master/services/pool_replenishment_scheduler.py`](../master/services/pool_replenishment_scheduler.py)

位置：`run_check()`

现象：

- `async with async_session_maker() as db:` 里只查了平台列表。
- 退出上下文后，又把同一个 `db` 传给 `_check_and_replenish_platform()` 继续使用。

影响：

- 会话已经离开上下文，后续访问不可靠。
- 调度器可能在运行时偶发报错或提交异常。

### 4. 需要信用卡时，没卡就 `continue`，会留下悬空任务

文件：[`master/api/tasks.py`](../master/api/tasks.py)

位置：创建任务循环里 `upgrade_strategy == "REQUIRE_CARD"` 的分支

现象：

- 先创建了 `TaskLog(status="QUEUED")`。
- 如果没有可用信用卡，代码只是把邮箱资产恢复后 `continue`。
- 这条任务记录已经 flush 过，但没有真正入队，也没有回滚。

影响：

- 数据库里会留下“已排队但实际没发出去”的脏任务。
- 任务列表和队列状态会对不上。

### 5. 信用卡创建时的过期时间构造是错的

文件：[`master/api/cards.py`](../master/api/cards.py)

位置：`create_card()`

现象：

- 代码写成了 `datetime(UTC.year + 1, request.expiry_month, 1, tzinfo=UTC)`。
- `UTC` 是时区对象，不是年份来源。

影响：

- 创建卡片会直接崩。
- 这条接口当前不可用。

### 6. QuotaPlan 的日周期结束时间计算会在月末炸掉

文件：[`master/models/quota_plan.py`](../master/models/quota_plan.py)

位置：`period_start_end()`

现象：

- 日周期用了 `period_start.replace(day=period_start.day + 1)`。
- 月末或 31 号会直接越界。

影响：

- 日配额的周期边界不可靠。
- 配额重置和 `X-Quota-Reset-At` 可能错误。

### 7. 管理端 Top 用户统计把 `active_keys` 算偏了

文件：[`master/api/admin.py`](../master/api/admin.py)

位置：`get_admin_usage_overview()`

现象：

- `sum(cast(ApiKeyModel.is_active, Integer))` 是在和 `usage_log` 关联后再汇总。
- 一把 Key 有多条调用日志，就会被重复累加。

影响：

- `active_keys` 不是真实 Key 数，而是被调用记录放大的值。
- Top 用户统计不可信。

### 8. 任务状态里还混着一个不存在的 `QUEUED`

文件：[`master/api/tasks.py`](../master/api/tasks.py)、[`master/services/queue_service.py`](../master/services/queue_service.py)、[`master/services/task_status_service.py`](../master/services/task_status_service.py)

现象：

- 任务创建时写入了 `TaskLog.status = "QUEUED"`。
- 但真正的 `TaskStatus` 枚举里没有这个值。
- `update_task_status()` 里会把当前状态强制转成 `TaskStatus(task.status)`，这会在遇到 `QUEUED` 时直接炸。

影响：

- 任务状态回写链路会卡死。
- 这是当前最该优先收口的状态一致性问题之一。

## 仍然存在的接口契约错位

### 9. 前端还在调用不存在的 `/api/v1/pools/*` 接口

文件：[`frontend/src/api/pool.ts`](../frontend/src/api/pool.ts)、[`frontend/src/api/dashboard.ts`](../frontend/src/api/dashboard.ts)、[`frontend/src/pages/CursorPoolsPage.tsx`](../frontend/src/pages/CursorPoolsPage.tsx)、[`frontend/src/pages/WindsurfPoolsPage.tsx`](../frontend/src/pages/WindsurfPoolsPage.tsx)

现象：

- 前端还在请求：
  - `/api/v1/pools/cursor/stats`
  - `/api/v1/pools/cursor`
  - `/api/v1/pools/windsurf/stats`
  - `/api/v1/pools/windsurf`
  - `/api/v1/pools/cursor/{id}/refresh`
- 但当前后端公开出来的主路由里没有对应实现。

影响：

- Cursor / Windsurf 池页面很可能 404。
- 仪表盘里的池统计也拿不到真实数据。

### 10. `taskApi.retry()` 没有后端对应实现

文件：[`frontend/src/api/task.ts`](../frontend/src/api/task.ts)、[`frontend/src/pages/TasksPage.tsx`](../frontend/src/pages/TasksPage.tsx)

现象：

- 前端调用 `/api/v1/tasks/{taskId}/retry`。
- 当前后端任务路由里没有这个 retry 接口。

影响：

- 任务页的“重试任务”按钮实际失效。

### 11. 账户页在按状态筛选，但后端没有对应过滤参数

文件：[`frontend/src/pages/AccountsPage.tsx`](../frontend/src/pages/AccountsPage.tsx)、[`frontend/src/api/account.ts`](../frontend/src/api/account.ts)

现象：

- 页面有 `STATUS_OPTIONS` 和 `statusFilter`。
- 但请求 `/api/v1/accounts/available` 时没有把状态筛选传给后端。

影响：

- UI 看起来能筛选，实际不会生效。

### 12. API Key 创建页选了 `plan_id`，但提交时没发给后端

文件：[`frontend/src/pages/ApiKeysPage.tsx`](../frontend/src/pages/ApiKeysPage.tsx)、[`frontend/src/pages/apiKeys/KeyFormModal.tsx`](../frontend/src/pages/apiKeys/KeyFormModal.tsx)

现象：

- 表单里有 `plan_id` 选择器。
- 但 `handleCreate()` 里提交的 payload 没有 `plan_id`。

影响：

- 页面上看起来支持套餐，实际创建出来还是不挂套餐。
- 这和后端的 `plan_id` 持久化缺失叠在一起，问题更明显。

### 13. 任务进度接口和前端返回结构不一致

文件：[`master/api/callback.py`](../master/api/callback.py)、[`frontend/src/api/task.ts`](../frontend/src/api/task.ts)

现象：

- 后端 `/internal/task/{task_id}/progress` 直接返回 `TaskProgressResponse`。
- 前端却按 `ApiResponse` 去取 `res.data.data`。

影响：

- 任务进度接口很容易拿到 `undefined`。
- 页面上会表现成“有接口但没数据”。

### 14. 仪表盘把 `recent_tasks` 字段名读错了

文件：[`master/api/admin.py`](../master/api/admin.py)、[`frontend/src/api/dashboard.ts`](../frontend/src/api/dashboard.ts)

现象：

- 仪表盘请求 `/api/v1/tasks?limit=20`。
- 后端任务列表返回的是 `{ total, items }`。
- 前端 `dashboard.ts` 仍然按 `tasks` 字段读取。

影响：

- 仪表盘近期任务区会空。

## 仍然存在的管理接口风险

### 15. `admin.py` 和 `admin_monitor.py` 同时定义了卡片熔断接口

文件：[`master/api/admin.py`](../master/api/admin.py)、[`master/api/admin_monitor.py`](../master/api/admin_monitor.py)

现象：

- 两个模块里都定义了 `/card-breaker/status` 和 `/card-breaker/reset`。
- 这类重复路由会带来维护和注册顺序风险。

影响：

- 后续改一个模块，另一个模块可能还在被挂载。
- 很容易出现“改了但没生效”的情况。

## 建议优先级

1. 先修 `QUEUED` 状态、`plan_id` 持久化、`redis.sleep`、信用卡过期时间。
2. 再修自动补号调度器的会话生命周期、日周期边界、Top 用户统计。
3. 接着收口前端契约错位，优先处理池接口、任务重试、API Key 创建、任务进度。
4. 最后清理重复路由和筛选参数这类体验问题。

## 备注

这份补充报告的目标是把“还能稳定复现的问题”单独拎出来，方便后续直接按文件修，不再混进历史已修复项。若你要，我可以继续把这份报告整理成更像正式交付的版本，或者直接按优先级开始修。
