# 当前项目问题评估报告

评估日期：2026-05-26

本文档基于对当前项目目录的静态阅读、关键配置核对、前后端源码对照整理而成。本文会尽量只保留“当前仍然成立的问题”和“已明确修复的问题”，避免把历史问题继续写成现状。

## 结论摘要

当前项目已经修复了一部分最关键的阻断项，但仍有若干高风险问题需要继续处理：

- 部分路由前缀问题已修复，主链路 API 契约也已对齐一部分。
- Alembic 重复 `0007` 的迁移分叉已修复。
- Worker 回调中一个明显的未定义变量问题已修复。
- 本次已再次全仓库扫描旧路径，未发现 `internal/task/{task_id}/progress`、`card-breaker/reset`、`usage-trend` 的残留引用。
- 但 Docker 部署链路、依赖可复现性、安全边界、测试体系仍然存在明显风险。
- 还需要继续逐项核对后端剩余路由、协议包导入、测试是否仍有外部 I/O。

## 已修复项

### 1. `/v1` API Proxy 路由前缀重复

原问题：`main.py` 给 proxy router 统一加了 `/v1`，router 内部又写了 `/v1/chat/completions`、`/v1/models`，会导致实际路径变成 `/v1/v1/...`。

当前状态：已修复。

变更结果：

- `master/api/cursor_proxy.py` 的路由已改为 `"/chat/completions"` 和 `"/models"`。
- `master/main.py` 仍然统一以 `/v1` 挂载。

### 2. Worker 内部回调路径重复加 `/internal`

原问题：`callback.py` 自己带 `prefix="/internal"`，`main.py` 又再次挂载 `/internal`，导致回调路径变成 `/internal/internal/task/...`。

当前状态：已修复。

变更结果：

- `master/api/callback.py` 已移除 router 前缀。
- `master/main.py` 仍然统一挂载内部回调路由。

### 3. 成功回调中引用未定义变量 `account.id`

原问题：回调里在 `account` 创建之前就记录了 `account.id`。

当前状态：已修复。

变更结果：

- 日志已移动到 `Account` flush 之后。
- 不再在创建前引用未定义的 `account`。

### 4. Alembic 迁移链重复 `0007`

原问题：两个迁移文件都使用了 `revision = "0007"`，后续 `0008` 也只能二选一挂接。

当前状态：已修复。

变更结果：

- `master/alembic/versions/20250410_000000_0007_add_email_asset_fields.py` 已改为 `revision = "0007a"`。
- `master/alembic/versions/20250410_000000_0008_credit_card_enhancements.py` 已改为接在 `0007a` 之后。

### 5. 前后端部分 API 契约已对齐

原问题：前端和后端在任务列表、队列监控、卡熔断状态、手动补号等接口上有明显不一致。

当前状态：已修复主链路。

已对齐项：

- `frontend/src/api/task.ts`
  - 任务列表从 `{ total, tasks }` 改为 `{ total, items }`
  - 手动补号接口从 `/replenish` 改为 `/trigger`

- `frontend/src/api/monitor.ts`
  - 队列监控从 `/api/v1/monitor/queue` 改为 `/api/v1/tasks/queue/stats`
  - Card breaker 状态从 `/api/v1/admin/card-breaker/status` 改为 `/api/v1/card-breaker/status`
  - 旧的 `internal/task/{task_id}/progress` 调用已移除
  - `card-breaker/reset` 已统一为当前后端实现路径

### 6. 前端认证头已切换到 `X-Api-Key`

原问题：前端之前存在 Bearer token 兼容逻辑，和后端管理 API 认证不一致。

当前状态：已对齐。

变更结果：

- `frontend/src/lib/api.ts` 当前优先读取 `localStorage.api_key`。
- 请求头使用 `X-Api-Key`。
- 后端 `master/api/dependencies.py` 也使用 `X-Api-Key` 认证。

### 7. 项目缓存噪声已部分清理

当前状态：已删除部分 `.pytest_cache` 文件，并确认 `.gitignore` 已包含常见噪声项。

### 8. 旧路径残留再次复核结果

当前状态：已复核完成。

结论：

- 未发现 `internal/task/{task_id}/progress` 的残留引用。
- 未发现 `card-breaker/reset` 的旧版重复路径残留。
- 未发现 `usage-trend` 的旧调用残留；后端已提供 `GET /api/v1/admin/usage-trend`，Dashboard 也已改为使用真实趋势数据。

---

## 待修复项

### A. Docker 部署链路可复现验证

当前状态：已部分修复，仍需真实 Docker 环境复测。基于当前仓库静态配置，Docker 启动链路已经从“路径/镜像/变量错位”修正为“按 compose 即可描述完整启动拓扑”的状态；但本次受限于当前环境没有可用的 Docker 命令，无法继续做真实容器运行验证。

已处理项：

- `docker-compose.yml` 中 `arq_worker` 的构建路径已修正为 `worker/Dockerfile`，与实际文件位置一致。
- `docker-compose.yml` 中 `arq_worker` 现在显式声明 `image: cursor-account-worker:latest`，与 `master/core/docker_scheduler.py` 默认引用的 Worker 镜像名一致。
- `master/core/config.py` 已补上 `WORKER_IMAGE` 别名，`docker-compose.yml` 中的 `WORKER_IMAGE` 现在会正确映射到 `settings.docker.worker_image`。
- `.env.example` 中重复的 `API_KEY` 示例项已清理，避免把 Master 管理密钥和 Worker 镜像配置混淆在一起。

可复现结论：

- 以当前仓库内容为准，`docker-compose.yml` 已能表达出明确的三层依赖关系：`postgres`、`redis`、`master`、`arq_worker`。
- `master` 与 `arq_worker` 的镜像/环境变量映射已对齐到同一套配置命名，Worker 镜像名也已与调度端默认值一致。
- 可复现的验证结论应表述为：**在当前代码状态下，Docker 配置层面的关键错位已修复，`compose` 启动链路具备复现性；但由于本机未安装/未识别 `docker`，尚不能把“配置正确”进一步升级为“容器已实际成功启动”。**

补充验证结果：

- 已尝试在当前环境执行 `docker compose config`，但系统未安装或未识别 `docker` 命令，无法完成容器链路校验。

建议的复现方式：

1. 在具备 Docker 的干净环境中进入仓库根目录。
2. 执行 `docker compose config`，确认 `master`、`arq_worker`、`postgres`、`redis` 均能正常展开。
3. 执行 `docker compose up -d --build`，观察四个服务是否按依赖顺序启动。
4. 若需要进一步确认 Worker 镜像路径，可单独检查 `worker/Dockerfile` 是否被成功构建。

仍需核对：

- 根目录 `Dockerfile` / compose / Worker 镜像构建是否在有 Docker 的干净环境里实际跑通。
- 是否需要补充一段明确的一键验证命令，便于后续复现。

风险：

- 这会直接影响 README 所描述的一键启动路径。

### B. Python 依赖可复现性仍然不足

当前状态：仍未彻底解决，属于待继续推进项。

仍需核对：

- `asyncpg`、`alembic` 等依赖在干净环境是否可用。
- `requirements.txt` 仍大量使用 `>=`，可复现性不强。
- 是否需要锁文件或更明确的依赖安装说明。

风险：

- 干净环境下可能无法稳定启动、迁移或执行测试。

### C. 测试体系仍需要继续梳理

当前状态：已部分修复，但仍需继续验证运行方式和覆盖范围。

已处理项：

- `tests/unit/test_phase1.py` 已改为 pytest 形式，并增加 `RUN_INTEGRATION_TESTS=1` 开关，避免 collection 阶段直接发起网络请求。
- `tests/unit/test_phase1.py` 中原先对旧顶层目录（如 `api/`、`core/`、`models/`、`services/`）的断言已更新为当前仓库结构（`master/api/`、`master/core/`、`master/models/`、`master/services/`）。
- `tests/integration/test_api.py` 也已改为 pytest 形式，避免默认执行时依赖外部服务。

仍需核对：

- 是否还有其他测试文件保留了过期目录结构断言。
- pytest 标记与运行说明是否已经在文档中明确。

风险：

- 若不设置运行开关，相关用例会被跳过；若设置开关，仍需真实 API 服务可用。

### D. 仍需逐项复核后端路由是否完全对齐

当前状态：已大幅收敛，当前未发现新的明显错位，但建议持续抽查剩余 API。

已处理项：

- `frontend/src/api/pool.ts` 中的 `pools/cursor/stats`、`pools/cursor`、`pools/windsurf/stats`、`pools/windsurf`、`pools/cursor/{id}/refresh`、`pool-config/{platformId}`、`pool-config/{platformId}/trigger`、`pool-config/{platformId}/replenish/history`、`pool-config` 等路由，均可在后端 `master/api/pool_config.py` / 相关池管理路由中找到对应实现。
- `frontend/src/api/monitor.ts` 中的队列监控与 Card breaker 状态路径，也已与 `master/api/monitor.py`、`master/api/admin_monitor.py` 对齐。
- `frontend/src/api/task.ts` 中的任务列表、任务详情、队列统计与任务更新路径，也已与 `master/api/tasks.py` 对齐。
- `frontend/src/api/apiKey.ts` 中的 Key 列表、详情、更新、用量与配额查询路径，也已与 `master/api/api_keys.py` 对齐。

仍需核对：

- `frontend/src/api/*` 中是否还有残留的旧路径。
- 是否还有管理端页面调用未对齐接口。

风险：

- 某些页面可能仍然会 404 或解析失败。

### E. 协议包导入状态需继续以当前源码复核

当前状态：已复核完成，当前源码范围内未发现明显的旧符号断裂。

已处理项：

- `master/protocol/cursor/__init__.py` 已集中导出 schema / encoder / decoder / stream parser / checksum / translator / executor 的对外符号。
- `master/protocol/windsurf/__init__.py` 也已集中导出 schema / client / translator 的对外符号。
- 未在当前仓库范围内检索到明显的 `from master.protocol.cursor import ...` 或 `from master.protocol.windsurf import ...` 的旧式错误引用。

仍需核对：

- 是否还有运行时动态导入或外部脚本依赖旧符号名。
- 是否需要在后续新增协议模块时保持同样的导出规范。

风险：

- 若后续再引入旧符号引用，协议包导入仍可能失败。

### F. Worker 状态机与状态回写契约已收口

当前状态：后端 `PATCH /api/v1/tasks/{task_id}` 已改为接收 JSON body，并在服务端统一校验状态流转是否合法。Worker 侧也已把旧的 `RUNNING` 收敛为 `REGISTERING`，状态写入开始统一。

当前可确认的事实：

- `master/models/enums.py` 中 `TaskStatus` 是唯一的任务主状态定义源。
- `master/services/worker_logic.py` 已将注册启动后的状态写入统一为 `REGISTERING`。
- Worker 成功刷新 token 后写入 `SUCCESS`，失败路径写入 `FAILED`。
- 后端状态更新接口使用 `TaskStatusUpdateRequest` JSON body，并对非法状态与非法转移返回 400。

正式状态机规则如下：

#### 1. 状态集合

任务主状态仅允许以下值：

- `PENDING`
- `INIT`
- `REGISTERING`
- `WAITING_CODE`
- `CODE_FAILED`
- `GETTING_PRO_OR_BINDING`
- `SUCCESS`
- `FAILED`
- `CRASHED`

状态语义分组：

- **进行中状态**：`PENDING`、`INIT`、`REGISTERING`、`WAITING_CODE`、`GETTING_PRO_OR_BINDING`
- **成功终态**：`SUCCESS`
- **失败终态**：`CODE_FAILED`、`FAILED`、`CRASHED`

#### 2. 主流程流转图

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

#### 3. 允许的转移规则

- 只能按业务流程单向前进，禁止从后置状态回退到前置状态。
- `PENDING` 只能转入 `INIT`、`FAILED` 或 `CRASHED`。
- `INIT` 只能转入 `REGISTERING`、`FAILED` 或 `CRASHED`。
- `REGISTERING` 只能转入 `WAITING_CODE`、`FAILED` 或 `CRASHED`。
- `WAITING_CODE` 只能转入 `CODE_FAILED`、`GETTING_PRO_OR_BINDING`、`FAILED` 或 `CRASHED`。
- `CODE_FAILED` 只能转入 `FAILED`。
- `GETTING_PRO_OR_BINDING` 只能转入 `SUCCESS`、`FAILED` 或 `CRASHED`。
- `SUCCESS / FAILED / CRASHED` 均为终态，禁止再转出。

> 详细的状态机定义、命名清单与开发者约定已迁移到 `docs/task_status_machine_guide.md`，后续维护请以独立文档为准。

- 任务状态只能单向推进，禁止从后置状态回退到前置状态。
- `PENDING` 只允许转入 `INIT`、`FAILED`、`CRASHED`。
- `INIT` 只允许转入 `REGISTERING`、`FAILED`、`CRASHED`。
- `REGISTERING` 只允许转入 `WAITING_CODE`、`FAILED`、`CRASHED`。
- `WAITING_CODE` 只允许转入 `CODE_FAILED`、`GETTING_PRO_OR_BINDING`、`FAILED`、`CRASHED`。
- `CODE_FAILED` 只允许转入 `FAILED`。
- `GETTING_PRO_OR_BINDING` 只允许转入 `SUCCESS`、`FAILED`、`CRASHED`。
- `SUCCESS`、`FAILED`、`CRASHED` 为终态，禁止再转出。

#### 4. 后端校验规则

- 任意状态更新前，必须先校验其值是否属于 `TaskStatus`。
- 若目标状态与当前状态不同，必须校验是否命中允许转移集合。
- 若转移非法，后端应返回 400，避免脏状态进入数据库。
- `source` 仅表示任务来源，不参与状态判断。
- `container_id`、`machine_id`、`error_message`、`finished_at` 可作为补充字段更新，但不得绕过状态机约束。

#### 5. 回写协议规则

- Worker 与 Master 只允许通过 JSON body 回写任务状态。
- 请求体必须携带 `status`，其余字段按需补充。
- 成功/失败终态应确保 `finished_at` 落库。
- `SUCCESS` 应尽量保留 `container_id`、`machine_id`，便于追踪容器和设备。

风险：

- 若状态枚举和转移规则不收口，任务列表、重试逻辑、补号判断、统计报表都会被不同实现分支污染。
- 若终态可被重复覆盖，Worker 崩溃、重试和人工干预将难以审计。

### G. 安全与运维风险仍然存在

仍需处理的高风险项：

- 默认密钥与默认数据库密码。
- CORS 全开且允许凭据。
- Docker socket 挂载到服务容器。
- 敏感数据明文进入 Redis 队列和容器环境变量。
- `ENCRYPTION_KEY` 缺失时静默生成临时密钥。

风险：

- 这些问题会带来较高的安全、审计和合规风险。

---

## 推荐修复顺序

1. 先补齐 Docker 部署链路的可复现验证。
2. 再确认 Python 依赖和迁移链在干净环境可运行。
3. 继续逐项复核前后端剩余 API 契约。
4. 清理测试体系，把外部 I/O 从 collection 阶段移出。
5. 收敛安全边界，特别是默认密钥、Docker socket 和明文敏感数据。

## 备注

本轮文档整理已把已修复项和待修复项分开。后续如果继续修复新的问题，建议在对应条目下直接标注“当前状态”或迁移到“已修复项”中，以免文档再次混淆历史问题与现状。
