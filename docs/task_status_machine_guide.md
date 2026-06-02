# TaskStatus 状态机开发者说明

本文档用于统一说明任务主状态 `TaskStatus` 的定义、允许流转、终态约束以及后端校验规则。后续新增 Worker 行为、重试逻辑、告警或统计口径时，都应以本文为准。

## 1. 状态定义

`TaskStatus` 仅允许以下主状态：

- `PENDING`：任务已创建，等待初始化
- `INIT`：任务初始化中
- `REGISTERING`：注册执行中
- `WAITING_CODE`：等待验证码
- `CODE_FAILED`：验证码获取失败
- `GETTING_PRO_OR_BINDING`：权益获取 / 绑卡中
- `SUCCESS`：执行成功终态
- `FAILED`：执行失败终态
- `CRASHED`：执行崩溃终态

## 2. 状态分组

### 2.1 进行中状态

以下状态表示任务仍在执行过程中：

- `PENDING`
- `INIT`
- `REGISTERING`
- `WAITING_CODE`
- `GETTING_PRO_OR_BINDING`

### 2.2 成功终态

- `SUCCESS`

### 2.3 失败终态

- `CODE_FAILED`
- `FAILED`
- `CRASHED`

## 3. 标准流转图

```text
PENDING
  ↓
INIT
  ↓
REGISTERING
  ↓
WAITING_CODE
  ├─(验证码失败)→ CODE_FAILED → FAILED
  └─(验证码成功)→ GETTING_PRO_OR_BINDING
                         ├─(权益/绑卡成功)→ SUCCESS
                         └─(权益/绑卡失败)→ FAILED
```

## 4. 允许的转移

### 4.1 前向流转

- `PENDING -> INIT`
- `INIT -> REGISTERING`
- `REGISTERING -> WAITING_CODE`
- `WAITING_CODE -> GETTING_PRO_OR_BINDING`
- `GETTING_PRO_OR_BINDING -> SUCCESS`

### 4.2 失败分支流转

- `PENDING -> FAILED`
- `PENDING -> CRASHED`
- `INIT -> FAILED`
- `INIT -> CRASHED`
- `REGISTERING -> FAILED`
- `REGISTERING -> CRASHED`
- `WAITING_CODE -> CODE_FAILED`
- `WAITING_CODE -> FAILED`
- `WAITING_CODE -> CRASHED`
- `CODE_FAILED -> FAILED`
- `GETTING_PRO_OR_BINDING -> FAILED`
- `GETTING_PRO_OR_BINDING -> CRASHED`

## 5. 严格禁止的行为

- 禁止把任何非 `TaskStatus` 枚举值写入数据库
- 禁止跳阶段更新状态
- 禁止从终态回退到非终态
- 禁止让 `source`、`container_id`、`machine_id`、`error_message` 之类的审计字段影响状态语义
- 禁止继续引入 `RUNNING`、`QUEUED` 这类旧状态字符串作为新状态值

## 6. 后端校验规则

后端状态更新接口必须执行两层校验：

1. **枚举校验**
   - 请求体中的 `status` 必须属于 `TaskStatus`

2. **流转校验**
   - 当前状态与目标状态必须满足允许流转表
   - 非法流转必须返回 `400 Bad Request`

## 7. 审计字段写入约定

- `container_id`：Worker 容器标识
- `machine_id`：Cursor 设备标识
- `error_message`：失败原因或异常摘要
- `finished_at`：任务终态完成时间
- `source`：任务来源，仅允许表示来源，不得参与状态判断

终态写入建议：

- `SUCCESS`：尽量保留 `container_id`、`machine_id`、`finished_at`
- `FAILED` / `CRASHED`：尽量保留 `error_message`、`finished_at`

## 8. 前后端统一命名清单

### 8.1 任务主状态命名

前后端必须统一使用 `TaskStatus` 枚举值，不得再引入新的字符串状态作为主状态值。

| 统一术语 | 含义 | 允许出现位置 |
|----------|------|--------------|
| `PENDING` | 任务已创建，等待初始化 | 数据库、API 响应、日志、测试、文档 |
| `INIT` | 任务初始化中 | 数据库、API 响应、日志、测试、文档 |
| `REGISTERING` | 注册执行中 | 数据库、API 响应、日志、测试、文档 |
| `WAITING_CODE` | 等待验证码 | 数据库、API 响应、日志、测试、文档 |
| `CODE_FAILED` | 验证码获取失败 | 数据库、API 响应、日志、测试、文档 |
| `GETTING_PRO_OR_BINDING` | 权益获取 / 绑卡中 | 数据库、API 响应、日志、测试、文档 |
| `SUCCESS` | 执行成功终态 | 数据库、API 响应、日志、测试、文档 |
| `FAILED` | 执行失败终态 | 数据库、API 响应、日志、测试、文档 |
| `CRASHED` | 执行崩溃终态 | 数据库、API 响应、日志、测试、文档 |

### 8.2 推荐语义用词

为了减少混用，以下表达建议保持一致：

- 任务主状态：指 `TaskStatus`，不要简称为“任务状态”后又混入其他子状态。
- 状态流转：指主状态之间的迁移，不包括 `source`、`container_id` 等字段变化。
- 终态：指 `SUCCESS / FAILED / CRASHED`。
- 失败分支：指 `CODE_FAILED -> FAILED` 以及从进行中状态转入失败终态的路径。
- 审计字段：指 `container_id`、`machine_id`、`error_message`、`finished_at`、`source`。

### 8.3 术语禁用项

以下旧术语不应再作为新规范中的主状态值出现：

- `RUNNING`
- `QUEUED`

如果历史数据、日志或兼容逻辑中仍需引用这些词，应明确标记为“历史字段”或“旧实现遗留”，不得与当前 `TaskStatus` 混用。

## 9. 新增流程时的约束

如果后续需要新增状态或扩展流程，必须同时更新以下位置：

- `master/models/enums.py`
- `master/services/task_status_service.py`
- `master/api/schemas_base.py`
- 相关 Worker 回写逻辑
- 对应单元测试与集成测试

任何新增状态都必须先经过评审，确认不会破坏现有统计、重试和终态判断逻辑。
