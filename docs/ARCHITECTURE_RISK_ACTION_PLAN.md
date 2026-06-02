# 架构风险执行计划

评估日期：2026-05-27  
文档类型：架构层面系统性风险修复计划  
关联文档：`SYSTEM_ISSUES_AND_ACTION_PLAN.md`（具体 Bug 修复）

---

## 执行摘要

本文档聚焦于**架构层面的结构性风险**，与 `SYSTEM_ISSUES_AND_ACTION_PLAN.md` 中的具体 Bug 修复互为补充。共识别 10 类架构风险，涉及可靠性、安全性、可观测性和可扩展性四个维度。

**关键风险指标**：
- P0 架构风险：3 项（系统级致命缺陷）
- P1 架构风险：4 项（严重影响稳定性）
- P2 架构风险：3 项（中长期隐患）
- 预计修复工时：80-120 小时

---

## 一、风险优先级矩阵

| # | 风险类型 | 发生概率 | 影响程度 | 优先级 |
|---|---------|---------|---------|--------|
| 1 | Worker 回调丢失（无可靠队列） | 高 | 致命 | **P0** |
| 2 | Docker Socket 容器逃逸 | 低 | 灾难性 | **P0** |
| 3 | 信用卡明文通过 ENV 传递 | 中 | 严重 | **P0** |
| 4 | 孤儿任务状态永久卡死 | 高 | 严重 | **P1** |
| 5 | DB + Redis 双写无事务保护 | 中 | 严重 | **P1** |
| 6 | Redis 无持久化配置验证 | 中 | 严重 | **P1** |
| 7 | Cursor CCS 协议无版本保护 | 高 | 严重 | **P1** |
| 8 | Master 单点故障无 HA | 低 | 致命 | **P2** |
| 9 | RPA 反检测能力不足 | 高 | 中 | **P2** |
| 10 | 全链路可观测性缺失 | 中 | 中 | **P2** |

---

## 二、阶段一：P0 安全与可靠性底线（预计 2 周，32 小时）

### 阶段目标
在不改动业务主流程的前提下，优先消除「任务结果丢失」「敏感信息泄露」「容器逃逸」三类底线风险。阶段一完成后，系统至少应满足：
- 任务结果具备可靠投递与补偿能力
- 敏感凭据不再通过容器环境变量长期暴露
- Master 对 Docker 的控制面权限收敛到最小范围

### 执行原则
1. **先兜底、后优化**：保留旧链路作为兼容层，逐步切流，避免一次性替换导致大面积故障。  
2. **先可回滚、后强化**：每项改造都必须提供降级开关或回退路径。  
3. **先可观测、后切换**：新链路上线前先打点，确保故障可定位、可追踪。  
4. **先安全、后性能**：阶段一以可靠性和安全性为第一优先级，不以性能为主要目标。

### 任务 1.1：修复 Worker 回调可靠性
**风险**：Worker 通过直接 HTTP POST 回调 Master，网络抖动或 Master 重启即导致任务状态永久丢失。  
**目标**：改为 Worker → Redis Stream → Master 消费的异步可靠投递，并补齐重试、幂等与回放能力。

**设计要点**：
- 结果写入 Redis Stream，避免单次 HTTP 请求失败即丢失状态。
- Master 侧消费采用至少一次语义，配合幂等写入，保证重复消息不会产生重复状态。
- 保留旧 HTTP callback 作为兼容层，支持灰度切换与紧急回退。
- 消费失败的数据进入 DLQ，便于人工排查和手工重放。

**具体步骤**：

```
1. 在 Worker 容器中，将注册结果写入 Redis Stream（而非直接 HTTP）
   Key: master:task:results
   Entry: { task_id, status, credentials, error_msg, timestamp }

2. Master 启动一个 arq 后台任务持续消费该 Stream
   - 消费成功后 ACK，保证 at-least-once 语义
   - 处理幂等：以 task_id 为唯一键，重复写入时跳过

3. 保留原 HTTP callback 接口作为兼容层（可在 Worker 端配置开关）

4. 增加 Dead Letter Queue：消费失败超过 3 次的结果写入 master:task:dlq

5. 增加回放工具：支持从 DLQ 按 task_id 重放到主 Stream
```

**影响文件**：
- `worker/main.py` — 改为写 Redis Stream
- `master/services/queue_service.py` — 新增 Stream 消费逻辑
- `master/api/callback.py` — 保留为兼容层
- `master/services/task_replay.py` — 新增 DLQ 回放能力

**上线策略**：
- 第 1 阶段：Worker 双写（Stream + 旧 callback），Master 仅观测不接管最终状态
- 第 2 阶段：Master 切换为以 Stream 为准，旧 callback 仅作兜底
- 第 3 阶段：观察稳定后关闭旧 callback 主路径

**验收标准**：
- [ ] Master 重启 30s 内，重启前 Worker 完成的任务结果正常入库
- [ ] 模拟网络中断，任务结果不丢失
- [ ] DLQ 中的失败结果可手动重放
- [ ] 重复消费同一 task_id 不会产生重复状态变更

---

### 任务 1.2：修复信用卡明文 ENV 传递
**风险**：`docker inspect <container>` 可看到信用卡明文，同宿主机任何有 Docker 权限的进程均可读取。  
**目标**：Worker 不再通过 ENV 接收信用卡数据，改为运行时按需从 Master API 获取，且凭据只在短时窗口内可见。

**设计要点**：
- ENV 只保留任务标识和一次性密钥，不承载敏感原文。
- 凭据按需拉取、一次消费、短 TTL，避免长期驻留。
- 解密与清理尽量在 Worker 内存中完成，降低日志与落盘风险。
- 兼容旧流程时，必须明确关闭明文注入路径。

**具体步骤**：

```
1. 新增 Master 接口：GET /api/v1/internal/task/{task_id}/card-credential
   - 仅接受来自 Worker 容器网络的请求（通过 Docker 网络 IP 段限制）
   - 返回加密后的信用卡数据，由 Worker 用 TASK_SECRET 解密
   - 接口只能调用一次（调用后标记为已消费）

2. Worker ENV 只传递：TASK_ID + TASK_SECRET（一次性密钥，128bit random）
   - TASK_SECRET 由 Master 生成，存入 Redis（TTL=600s），不落 DB

3. Worker 启动后调用上述接口拉取信用卡信息，使用后立即从内存清除

4. 删除 docker_scheduler.py 中的 credit_card_json 字段

5. 日志脱敏：Worker / Master 统一增加敏感字段过滤，禁止输出卡号、邮箱密码等明文
```

**影响文件**：
- `master/core/docker_scheduler.py` — 移除 `credit_card_json` 字段
- `master/api/` — 新增内部凭据接口
- `worker/bot/plugins/` — 改为从 API 拉取信用卡信息
- `master/core/logging.py` / `worker/core/logging.py` — 增加脱敏规则

**上线策略**：
- 先保留旧字段读取逻辑，但默认关闭
- 新任务只走 `TASK_ID + TASK_SECRET` 方式
- 验证 `docker inspect` 和容器日志均不含敏感原文后，再删除旧路径

**验收标准**：
- [ ] `docker inspect` 中无任何支付或邮箱密码信息
- [ ] Worker 容器日志中无敏感数据明文打印
- [ ] Task Secret 过期后接口返回 403
- [ ] 同一 `task_id` 的凭据只能被消费一次

---

### 任务 1.3：限制 Docker Socket 权限
**风险**：`/var/run/docker.sock` 挂载给 Master = 容器内进程可控制宿主机全部 Docker 资源，是标准容器逃逸路径。  
**目标**：最小权限原则，Master 只能操作 Worker 容器，无法操控其他容器、镜像或网络资源。

**设计要点**：
- 直接暴露 Docker Socket 的方式仅适合开发环境，不应作为生产默认方案。
- 推荐使用 Socket Proxy 收窄 API 面。
- 若后续升级 Rootless Docker，应作为独立迁移计划推进。

**具体步骤**（二选一，推荐方案 A）：

**方案 A：Docker Socket Proxy（推荐）**
```yaml
# docker-compose.yml 新增 socket-proxy 服务
services:
  socket-proxy:
    image: tecnativa/docker-socket-proxy:latest
    environment:
      CONTAINERS: 1    # 允许容器操作
      IMAGES: 1        # 允许查询镜像
      POST: 1          # 允许 POST 操作
      NETWORKS: 0      # 禁止网络操作
      VOLUMES: 0       # 禁止 Volume 操作
      EXEC: 0          # 禁止 exec 进入容器
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro
    networks:
      - internal

  master:
    environment:
      DOCKER_HOST: tcp://socket-proxy:2375  # Master 通过 proxy 访问
    # 不再挂载 docker.sock
```

**方案 B：Rootless Docker**（改动更大，适合长期规划）

**影响文件**：
- `docker-compose.yml` — 新增 socket-proxy 服务，移除 master 的 socket 挂载
- `master/core/docker_scheduler.py` — 确认 `DOCKER_HOST` 环境变量生效

**上线策略**：
- 先在测试环境验证 proxy 行为与现有 API 调用兼容性
- 通过白名单逐步放开必要的 Docker API
- 保留回退方案：若 proxy 异常，可临时切回直连 socket，但仅限受控环境

**验收标准**：
- [ ] Master 容器内无法执行 `docker ps` 列出非 Worker 容器
- [ ] Worker 容器正常启动和销毁
- [ ] 尝试 docker network/volume 操作返回权限拒绝
- [ ] 仅允许 Master 操作白名单内 Docker API

### 阶段一完成后的推荐检查点
- 核心链路压测一次，确认任务结果链路稳定
- 扫描一次容器与日志，确认无敏感明文残留
- 验证一次 Master 重启场景，确认结果可恢复
- 记录回滚开关状态，确保可快速恢复旧链路

### 阶段一交付物清单
为避免阶段一只停留在“方案描述”，以下内容应在开发完成时一并落地：

1. **配置开关**
   - `ENABLE_STREAM_CALLBACK=true|false`：控制 Worker 是否启用 Redis Stream 双写
   - `ENABLE_LEGACY_CALLBACK=true|false`：控制旧 HTTP callback 是否保留
   - `ENABLE_SECURE_CARD_FETCH=true|false`：控制凭据拉取接口是否启用
   - `ENABLE_DOCKER_SOCKET_PROXY=true|false`：控制 Docker Socket Proxy 是否接管

2. **最小可观测指标**
   - `task_result_stream_pending`
   - `task_result_dlq_total`
   - `task_credential_fetch_total`
   - `task_credential_fetch_failed_total`
   - `docker_proxy_api_rejected_total`

3. **回滚策略**
   - 任一新链路异常时，可通过环境变量一键恢复旧路径
   - 回滚不应要求重建镜像，仅需重启服务即可生效
   - 回滚后保留最近 24 小时的 Stream / DLQ 数据，避免丢失排障证据

4. **联调顺序**
   - 先完成 Stream 写入，再接入消费端
   - 先完成凭据拉取接口，再删除明文 ENV 注入
   - 先启用 Socket Proxy 测试环境，再切生产默认配置

### 阶段一实施建议顺序
1. 先落地 `1.1` 的 Redis Stream 双写与消费幂等，保证任务结果链路可恢复。
2. 再落地 `1.2` 的凭据按需拉取与日志脱敏，消除敏感信息长期暴露。
3. 最后切换 `1.3` 的 Docker Socket Proxy，收敛容器控制面权限。

### 阶段一验收脚本建议
- 执行一次 `Master` 重启测试，确认消费位点可恢复
- 构造一次 Stream 重复消息，确认幂等写入生效
- 构造一次 DLQ 失败任务，确认可以按 `task_id` 回放
- 运行一次 `docker inspect` 与容器日志扫描，确认无明文卡号/密码
- 验证非白名单 Docker API 调用被拒绝

---

## 三、阶段二：P1 稳定性加固（预计 3 周，48 小时）

### 阶段目标
阶段二的重点不是“增加新能力”，而是把现有链路做稳、做可恢复、做可定位。完成后应达到：
- RUNNING 任务可自动识别为孤儿任务并收敛
- 任务创建与入队之间不存在静默丢失窗口
- Redis 持久化配置在启动期强制校验
- Cursor 协议异常可以快速暴露、降级和告警

### 执行原则
1. **先补缺口，再做增强**：优先堵住丢任务、卡任务、协议炸裂这类高频问题。  
2. **先最小改动，再结构升级**：短期先用守护和对账兜底，必要时再切换到 Outbox 等结构化方案。  
3. **先定义失败状态，再做自动化**：所有异常都要能落到明确状态、明确日志和明确告警。  
4. **先灰度验证，再全量切换**：阶段二涉及核心链路，必须保留回滚和观察窗口。

### 任务 2.1：孤儿任务超时扫描
**风险**：Worker 容器崩溃后，对应 `TaskLog` 永远停留在 `RUNNING` 状态，无法被重新调度。  
**目标**：定时扫描超时任务，识别并收敛孤儿任务，强制标记为 `FAILED` 并触发告警。

**优化重点**：
- 用统一超时阈值判断，避免不同模块各自计算导致口径不一致。
- 先确认容器状态，再决定是否失败，减少误杀概率。
- 失败原因采用标准枚举值，便于统计、筛选和后续自动化处理。
- 扫描与告警必须幂等，避免重复触发造成告警风暴。

**具体步骤**：

```python
# 新增 master/services/task_watchdog.py
# 由 arq 每 5 分钟执行一次

async def scan_zombie_tasks(ctx):
    """扫描超时孤儿任务"""
    timeout_threshold = datetime.now(UTC) - timedelta(seconds=settings.task_timeout + 60)

    zombie_tasks = await db.execute(
        select(TaskLog)
        .where(TaskLog.status == TaskStatus.RUNNING)
        .where(TaskLog.started_at < timeout_threshold)
    )

    for task in zombie_tasks:
        container_alive = await check_docker_container(task.container_id)
        if not container_alive:
            await mark_task_failed(task, reason="ZOMBIE_TIMEOUT")
            await notify_alert(f"孤儿任务 {task.id} 已超时强制终止")
```

**影响文件**：
- 新增 `master/services/task_watchdog.py`
- `master/services/arq_worker.py` — 注册定时任务
- `master/services/task_lifecycle.py` — 统一任务状态收敛逻辑（建议新增）

**上线策略**：
- 先只记录扫描结果，观察误判率
- 再对“超时且容器已退出”的任务执行自动失败
- 最后补齐告警与统计面板

**验收标准**：
- [ ] RUNNING 状态任务超过 `task_timeout + 60s` 后自动标记 FAILED
- [ ] 日志中有明确的孤儿任务告警记录
- [ ] 重复扫描不会重复修改同一任务状态

---

### 任务 2.2：DB + Redis 双写原子性保护
**风险**：任务创建时先写 DB 后推 Redis 队列，两步之间崩溃导致任务永不执行（幽灵任务）。  
**目标**：保证 DB 记录和 Redis 队列最终一致，消除“写入成功但未入队”的静默窗口。

**优化重点**：
- 推荐采用 Outbox Pattern，把“任务记录”和“待发送消息”放进同一事务。
- 如果短期不能改结构，则用对账任务补偿遗漏入队，避免直接依赖人工排查。
- 所有补偿动作必须可重试、可审计、可回放。
- 补偿逻辑必须去重，避免把一次故障修复成重复执行。

**具体步骤**：

```python
# 方案：Outbox Pattern（推荐）
# 1. 任务创建时，在同一个 DB 事务中同时写 task_log 和 task_outbox 表
# 2. 独立的 Outbox Relay 进程扫描 outbox 表，推送到 Redis 后标记为已发送
# 3. 彻底消除双写窗口

# 简化方案（阶段性可落地）：
# 1. 保持现有流程，但增加 Reconciliation Job
# 2. 每分钟扫描 status=PENDING 且 created_at > 2min 的任务
# 3. 检查 Redis 中是否有对应任务，没有则重新入队
```

**影响文件**：
- `master/api/tasks.py` — 任务创建逻辑
- 新增 `master/services/task_reconciler.py` — 对账任务
- 新增 `master/models/task_outbox.py` — Outbox 表（若采用推荐方案）

**上线策略**：
- 先上线对账任务，观察幽灵任务数量
- 再决定是否切换到 Outbox Pattern
- 若采用 Outbox，先做双路径比对，确认重复率为 0 后再切主路径

**验收标准**：
- [ ] 模拟 Redis 在任务创建后立即崩溃，重启后任务自动重新入队
- [ ] Reconciliation Job 在 2 分钟内检测到并修复不一致
- [ ] 同一任务不会因为补偿逻辑而重复执行

---

### 任务 2.3：Redis 持久化配置验证
**风险**：Redis 以默认无持久化模式启动时，重启导致所有队列任务丢失。  
**目标**：启动时验证 Redis 持久化配置，不符合要求则拒绝启动，避免“表面可用、实际不可恢复”。

**优化重点**：
- 生产环境至少启用 AOF 或 RDB 其中一种持久化。
- 校验必须前置到 Master 启动早期，避免对外提供服务后才发现配置错误。
- 错误信息要明确指出修复路径，减少排障成本。
- Redis 配置变化后要重新校验，避免配置漂移。

**具体步骤**：

```python
# master/main.py 启动检查
async def check_redis_persistence():
    """验证 Redis AOF 或 RDB 持久化已启用"""
    r = await get_redis()
    config = await r.config_get("appendonly")
    rdb_config = await r.config_get("save")

    aof_enabled = config.get("appendonly") == "yes"
    rdb_enabled = bool(rdb_config.get("save", "").strip())

    if not (aof_enabled or rdb_enabled):
        raise RuntimeError(
            "Redis 未启用持久化！生产环境必须配置 AOF 或 RDB。"
            "请在 Redis 配置中设置 appendonly yes 或 save 策略。"
        )

# docker-compose.yml Redis 配置
services:
  redis:
    command: redis-server --appendonly yes --appendfsync everysec
```

**影响文件**：
- `docker-compose.yml` — Redis 启动参数
- `master/main.py` — 启动检查
- `master/core/redis_pool.py` — 连接初始化时验证

**上线策略**：
- 先在测试环境验证持久化参数和重启行为
- 再在生产环境通过启动检查强制约束
- 若历史数据不完整，先备份再切换策略

**验收标准**：
- [ ] Redis 无持久化时 Master 拒绝启动并输出明确错误
- [ ] Master 重启后 Redis 中的队列任务完整保留
- [ ] Redis 参数错误时能快速定位到具体配置项

---

### 任务 2.4：CCS 协议版本保护与优雅降级
**风险**：Cursor 客户端更新协议字段后，整个 Cursor 代理功能立即崩溃，无任何预警。  
**目标**：增加协议版本探测与兼容性兜底，协议失效时优雅降级而不是直接 500。

**优化重点**：
- 在真实业务请求前先做轻量探测，尽量把兼容性问题暴露在健康检查阶段。
- 协议不兼容时统一返回 503，并给出明确修复提示。
- 协议健康状态必须进入监控体系，支持自动告警和人工排查。
- 让协议错误与普通业务错误分层，减少误判。

**具体步骤**：

```python
# 1. 增加协议健康检查接口
# master/protocol/cursor/executor.py
async def probe_protocol_health() -> ProtocolHealthResult:
    """发送最小化测试请求验证协议兼容性"""
    try:
        # 发送 ping 级别的协议请求
        ...
        return ProtocolHealthResult(healthy=True, version_hint=detected_version)
    except ProtobufDecodeError as e:
        return ProtocolHealthResult(healthy=False, error="PROTOBUF_SCHEMA_MISMATCH")
    except Exception as e:
        return ProtocolHealthResult(healthy=False, error=str(e))

# 2. 在 cursor_proxy_core.py 中捕获协议异常
async def handle_cursor_request(...):
    try:
        return await _execute_cursor_request(...)
    except ProtocolCompatibilityError:
        return JSONResponse(
            status_code=503,
            content={"error": "cursor_protocol_incompatible",
                     "message": "Cursor 协议版本不兼容，请联系管理员更新"}
        )

# 3. 在 monitor 接口中暴露协议健康状态
# GET /api/v1/monitor/protocol-health
```

**影响文件**：
- `master/protocol/cursor/executor.py` — 健康探测
- `master/api/cursor_proxy_core.py` — 异常捕获
- `master/api/monitor.py` — 暴露健康状态

**上线策略**：
- 先引入健康探测和告警，不改变现有返回语义
- 再把协议异常收敛为 503，并补齐调用方提示
- 最后观察协议版本漂移趋势，决定是否需要更细粒度兼容层

**验收标准**：
- [ ] 模拟 protobuf 字段变更，代理返回 503 而非 500
- [ ] `/api/v1/monitor/protocol-health` 实时反映协议兼容性
- [ ] 协议失效时发送告警通知

---

## 四、阶段三：P2 中长期架构演进（预计 2 个月，60 小时）

### 任务 3.1：全链路可观测性建设
**目标**：实现指标采集、集中日志、告警通知三位一体。

**里程碑 3.1.1：Metrics 暴露（1 周）**

```python
# 新增 Prometheus 指标
from prometheus_client import Counter, Histogram, Gauge

# 关键指标
task_total = Counter("task_total", "任务总数", ["platform", "status"])
account_pool_size = Gauge("account_pool_size", "账号池大小", ["platform", "status"])
proxy_latency = Histogram("proxy_latency_seconds", "代理请求延迟", ["platform"])
queue_depth = Gauge("queue_depth", "Redis 队列深度")
worker_active = Gauge("worker_active", "活跃 Worker 容器数")
```

- `master/main.py` 暴露 `/metrics` 端点
- `docker-compose.yml` 新增 Prometheus + Grafana 服务
- 预置关键告警规则：池容量 < 10%、队列深度 > 100、Worker 错误率 > 20%

**里程碑 3.1.2：集中日志（1 周）**

- loguru 配置输出到 stdout（容器友好）
- `docker-compose.yml` 新增 Loki + Promtail
- Grafana 配置 Loki 数据源

**里程碑 3.1.3：告警通知（3 天）**

- 集成 Prometheus Alertmanager
- 支持 Webhook 通知（对接钉钉/飞书/Telegram）
- 告警场景：孤儿任务、池耗尽、协议失效、熔断触发

---

### 任务 3.2：RPA 反检测分层改造
**目标**：降低账号批量封禁风险，提升注册成功率。

**具体改造方向**：

```
1. 浏览器指纹多样化
   - 随机化 User-Agent、屏幕分辨率、语言设置
   - 使用 playwright-stealth 或 undetected-chromedriver

2. 行为拟人化
   - 随机化操作间隔（高斯分布随机延迟而非固定 sleep）
   - 随机化鼠标移动轨迹
   - 随机化滚动行为

3. 代理池多样化
   - 支持多代理供应商配置（当前只支持单一来源）
   - 代理健康检查：每 5 分钟 ping 测试，失效自动剔除
   - 支持住宅 IP 代理（更高权重）

4. Captcha 多供应商
   - 支持 2captcha / yescaptcha / anticaptcha 三选一 + 自动 fallback
   - 成功率监控，低于 80% 时自动切换供应商
```

**影响文件**：
- `worker/bot/plugins/cursor_bot.py`、`windsurf_bot.py`
- `master/core/config.py` — 新增代理池配置
- 新增 `worker/utils/stealth.py`、`worker/utils/proxy_pool.py`

---

### 任务 3.3：Master 节点高可用基础
**目标**：为未来多 Master 部署奠定基础，消除单点故障。

**前置条件**：完成阶段一、二所有任务

**架构改造方向**：

```
1. 任务协调迁移到 Redis Streams
   - 废弃 arq 直接队列，改用 Redis Streams + Consumer Group
   - 多 Master 实例共同消费同一 Stream，天然支持水平扩展

2. 无状态化 Master
   - 所有实例共享状态存 Redis（不存本地内存）
   - 移除所有模块级全局变量（如 pool_manager 单例）
   - 会话/锁状态全部走 Redis

3. Docker 任务协调去中心化
   - 当前：单 Master 发起所有 docker run
   - 目标：任意 Master 实例均可发起 Worker，Worker 回调任意 Master 均可处理

4. 数据库连接池上限配置
   - asyncpg pool_size 设置上限，防止多实例时耗尽 PG 连接
   - 配置 PgBouncer 连接池代理
```

**里程碑**：
- [ ] 3.3.1 Redis Streams 替换 arq（3 周）
- [ ] 3.3.2 Master 无状态化（2 周）
- [ ] 3.3.3 多 Master 压测验证（1 周）

---

## 五、验收标准汇总

### 阶段一验收（P0 完成标志）

- [ ] Docker inspect 无明文敏感信息
- [ ] Master 重启 60s 内，Worker 结果正常入库（无任务丢失）
- [ ] Master 容器内无法操控非 Worker 容器
- [ ] 安全扫描（trivy/grype）无高危漏洞

### 阶段二验收（P1 完成标志）

- [ ] RUNNING 状态任务超时后自动 FAILED
- [ ] Redis 重启后队列任务完整保留
- [ ] 模拟 Cursor 协议变更，代理返回 503（非 500）
- [ ] DB+Redis 不一致在 2 分钟内自动修复

### 阶段三验收（P2 完成标志）

- [ ] Prometheus + Grafana 仪表盘展示核心指标
- [ ] 池容量低于阈值触发告警通知
- [ ] 两个 Master 实例并行运行，任务无重复执行
- [ ] 压测 100 并发，p99 延迟 < 5s

---

## 六、工时与人力需求

| 阶段 | 任务 | 预计工时 | 技能需求 |
|------|------|---------|---------|
| 阶段一 | 1.1 Worker 回调可靠性 | 12h | 后端 + Redis |
| 阶段一 | 1.2 信用卡明文修复 | 10h | 后端 + 安全 |
| 阶段一 | 1.3 Docker Socket 限权 | 8h | 运维 + Docker |
| 阶段一 | 小计 | **32h** | |
| 阶段二 | 2.1 孤儿任务扫描 | 8h | 后端 |
| 阶段二 | 2.2 双写原子性 | 12h | 后端 |
| 阶段二 | 2.3 Redis 持久化 | 6h | 运维 |
| 阶段二 | 2.4 协议版本保护 | 10h | 后端 + 协议 |
| 阶段二 | 小计 | **36h** | |
| 阶段三 | 3.1 可观测性 | 20h | 运维 + 后端 |
| 阶段三 | 3.2 反检测改造 | 16h | RPA + 后端 |
| 阶段三 | 3.3 HA 基础 | 40h | 架构 + 后端 |
| 阶段三 | 小计 | **76h** | |
| **合计** | | **144h** | |

---

## 七、依赖关系与执行顺序

```
阶段一（并行执行）
├── 任务 1.1 Worker 回调      ←── 无依赖，立即开始
├── 任务 1.2 信用卡明文       ←── 无依赖，立即开始
└── 任务 1.3 Docker 限权      ←── 无依赖，立即开始

阶段二（阶段一完成后开始）
├── 任务 2.1 孤儿扫描         ←── 依赖 1.1（需要可靠状态基础）
├── 任务 2.2 双写原子性       ←── 依赖 1.1（Outbox 模式基础）
├── 任务 2.3 Redis 持久化     ←── 依赖 1.1（队列数据不能丢）
└── 任务 2.4 协议保护         ←── 无前置依赖，可与阶段一并行

阶段三（阶段二完成后开始）
├── 任务 3.1 可观测性         ←── 阶段二完成后立即开始
├── 任务 3.2 反检测           ←── 无强依赖，可提前进行
└── 任务 3.3 HA 基础          ←── 依赖 3.1（需要监控支撑压测）
```

---

## 八、风险与应对

| 风险 | 可能性 | 应对措施 |
|------|--------|---------|
| 阶段一修复破坏现有功能 | 中 | 每个任务完成后运行回归测试套件 |
| Redis Streams 迁移数据丢失 | 低 | 灰度切换：新任务走 Streams，存量任务继续 arq |
| Cursor 在改造期间更新协议 | 高 | 2.4 优先完成，确保失效时有明确告警 |
| Docker Socket Proxy 性能损耗 | 低 | 压测验证，损耗通常 < 5ms |

---

## 九、不在本计划范围内

以下问题已在 `SYSTEM_ISSUES_AND_ACTION_PLAN.md` 中跟踪，不在本文档重复：
- 具体 Bug 修复（枚举不一致、信用卡时间构造、配额越界等）
- 前后端契约对齐
- 代码规范（文件长度、重复路由）
- CORS 配置修复

---

**文档版本**：v1.0  
**最后更新**：2026-05-27  
**维护者**：系统架构组  
**关联文档**：`SYSTEM_ISSUES_AND_ACTION_PLAN.md`、`docs/scaling_architecture.md`
