# 水平扩容与负载均衡架构（支撑 1000 并发）

> **设计目标**：在单机基础设施（PostgreSQL + Redis）不变的前提下，通过 Master 水平扩展 + Nginx 负载均衡，支撑 **1000 用户同时在线**场景。
>
> 📌 **数据库说明**：本系统使用 **PostgreSQL** 作为主数据库（`docker-compose` 启动，`asyncpg` 异步驱动）。`machine_id` 由 **Master 在任务创建时随机生成**（`secrets.token_hex(16)`），无需读取 Cursor 本地文件。

## 目标架构图

```
                         ┌──────────────┐
                         │   Clients    │
                         │  (~1000 用户) │
                         └──────┬───────┘
                                │ HTTP/HTTPS
                                ▼
                     ┌────────────────────┐
                     │   Nginx (1-2 台)   │
                     │  限流 + SSL 终结    │
                     │  upstream least_conn│
                     └─────────┬──────────┘
                               │ upstream (least_conn)
              ┌────────────────┼────────────────┐
              ▼                ▼                ▼
       ┌──────────┐    ┌──────────┐    ┌──────────┐
       │ Master 1  │    │ Master 2  │    │ Master N  │
       │ FastAPI   │    │ FastAPI   │    │ FastAPI   │
       └────┬─────┘    └────┬─────┘    └────┬─────┘
             │               │               │
             └───────┬───────┴───────────────┘
                     │ Redis 分布式锁（账号互斥）
                     ▼
          ┌─────────────────────────┐
          │   PostgreSQL (单机)     │
          └─────────────────────────┘
                     │
                     ▼
          ┌─────────────────────────┐
          │     Redis (单机)        │
          │  分布式锁 + 队列 + 缓存  │
          └─────────────────────────┘

Worker 调度（Master 内）：
  Redis 队列 → Worker 池（账号亲和性调度）
  → 同一账号绑定固定 Worker，减少异地登录风控
```

## 关键设计决策

### Nginx 负载均衡（必须）

| 配置项 | 推荐值 | 说明 |
|--------|--------|------|
| `upstream` 负载策略 | `least_conn` | 最少连接优先，比轮询更适配账号池场景 |
| `limit_req` 限流 | `rate=10r/s, burst=50` | 保护后端不过载 |
| SSE 流式响应 | `proxy_buffering off` | 必须关闭，否则流式输出被截断 |
| 流式超时 | `proxy_read_timeout 300s` | 流式请求可能很长 |
| 健康检查 | `max_fails=3, fail_timeout=30s` | 故障节点自动摘除 |

### Master 水平扩展

- 多个 FastAPI 实例共用同一个 PostgreSQL + Redis
- Redis 分布式锁跨实例生效，保证同一账号同一时间只被一个实例处理
- 新增实例只需在 Nginx upstream 中追加一行配置

### Worker 池化与账号亲和性调度

> **设备指纹兼容性**：Cursor 的 `machine_id` 由 Master 在任务创建时统一生成（与容器 IP 无关），因此 Worker 池化对 fingerprint 无影响。

**API 层会话亲和性（Session Affinity）**：
- 外部用户 `user_id` → `cursor_account_pool.id` 亲和性绑定
- 同一 `user_id` 的请求优先打到绑定账号，除非账号被禁用/过期
- 绑定关系存储在 `cursor_user_binding` 表，`is_active = TRUE` 时唯一生效
- 绑定账号变为不可用时（EXHAUSTED / EXPIRED / BANNED），自动解绑并重新选号

**Worker 层账号亲和性调度**：
- Redis Key: `cursor:lock:{account_id}` / `windsurf:lock:{account_id}`
- 同一账号的请求尽量路由到同一个 Worker 容器
- 优势：减少 Cursor 检测到账号"异地登录"的概率

**无状态池化（备选）**：每次请求随机分配 Worker，依赖 Cursor 对 IP 变化容忍度高。不推荐。

### 单机 PostgreSQL + 单机 Redis（够用）

| 资源 | 1000 并发压力估算 | 结论 |
|------|-------------------|------|
| PostgreSQL QPS | ~100 TPS（1000用户 × 1req/10s） | 轻松应对 |
| PostgreSQL 连接 | asyncpg 连接池 20-50 条 | 无连接风暴风险 |
| Redis QPS | 主要是锁操作，< 1k/s | 单机绰绰有余 |
| 账号规模 | 10 万级账号 | 毫秒级查询 |

## 关键索引（必须创建）

```sql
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

-- 账号 Redis 锁快速查找
CREATE INDEX idx_account_platform_status
  ON account(platform_id, status)
  WHERE status = 'AVAILABLE';
```

## 数据库连接池配置

```python
# PostgreSQL（异步）
async_engine = create_async_engine(
    "postgresql+asyncpg://user:pass@localhost:5432/db",
    pool_size=20,
    max_overflow=10,
    pool_timeout=30,
    pool_recycle=3600,
)

# Redis（异步）
redis = aioredis.from_url(
    "redis://localhost:6379/0",
    max_connections=50,
    decode_responses=True,
)
```

## 扩容路径

| 阶段 | 动作 | 并发承载 |
|------|------|----------|
| 当前 | 单 Master | ~100-200 |
| Phase B（最小改动） | Master + Nginx upstream 水平扩展 | ~500-800 |
| Phase C（可选） | Worker 池化 + 账号亲和性调度 | 1000+ |
| 触发升级条件 | PG CPU > 70% 持续 / 账号规模 > 50 万 | — |

> **结论**：单机 PG + 单机 Redis 完全够用，无需过早引入集群复杂度。Master 水平扩展 + Nginx 是最轻量的扩容路径，后续按需演进即可。

---

## 六、自动账号池补充与 API-Key 配额模块对扩容架构的影响

### 6.1 自动补号对系统负载的影响

自动补充账号池的调度器按 `check_interval_secs`（默认 5 分钟）触发，检查各平台可用账号数。负载估算：

| 操作 | 频率 | 数据库压力 |
|------|------|-----------|
| 检查可用账号数 (`SELECT COUNT WHERE status='AVAILABLE'`) | 每 5 分钟 / 平台 | 极低（约 1-2 次/分钟，跨 2 个平台共 ~24 次/小时） |
| 写入 RPA 任务到 Redis 队列 | 仅低于阈值时 | 低 |
| **结论** | — | **对现有扩容架构无额外压力**，继续沿用单机 PG + Redis 即可 |

### 6.2 API-Key 配额模块对系统负载的影响

配额中间件在每次 API 请求时执行 Key 验证和配额检查，负载主要来自：

| 操作 | 负载说明 |
|------|---------|
| Key 哈希验证 (`SHA-256` 比对) | O(1)，内存操作，无 DB 压力 |
| 配额记录查询 (`SELECT used_count`) | 每请求 1 次，随读写分离做读写分离可应对 |
| 用量增量写入 | 可异步批量合并写（每 100ms 或每 N 个请求批量一次），避免惊群 |
| 用量日志写入 | 可选关闭（`is_enabled=True` 时才写），关闭后不影响配额核心功能 |

**扩容决策**：

- 初期（< 100 并发）：配额模块直接读库即可，无需额外缓存
- 中期（100-500 并发）：在 Redis 中缓存 `api_key_id → used_count`，异步批量写回 DB
- 后期（> 500 并发）：配额模块独立为 Sidecar 服务或单独的 Master 实例

### 6.3 多 Master 场景下的分布式配额一致性

多 Master 部署时（Phase B 扩容路径），配额计数存在并发写入一致性风险。解决方案：

| 方案 | 说明 |
|------|------|
| **Redis 原子增量 + 定期批量写 DB**（推荐） | `INCRBY` 原子操作保证计数准确，每秒或每 100 次请求批量写回 DB |
| **数据库行锁 (`SELECT FOR UPDATE`)** | 简单可靠，但高并发下有锁竞争，500+ 并发不推荐 |
| **去中心化：配额完全由 Redis 管理** | DB 仅作为持久化快照，Redis 故障时从 DB 恢复并补差额 |

推荐采用 **Redis 原子增量 + 定期批量写 DB** 方案，兼顾准确性和性能。

### 6.4 更新后的扩容路径

| 阶段 | 动作 | 并发承载 | 配额模块状态 |
|------|------|---------|------------|
| 当前 | 单 Master | ~100-200 | 直接读库 |
| Phase B | Master + Nginx upstream 水平扩展 | ~500-800 | Redis 缓存 + 批量写 DB |
| Phase C | Worker 池化 + 账号亲和性调度 | 1000+ | Redis 原子计数 + 批量写 DB |
| Phase D（可选） | 配额模块独立 Sidecar | 5000+ | 完全去中心化，Redis 主权威 |

> **结论**：Phase 6 的两个模块（自动补号 + API 配额）对扩容架构的影响均在可控范围内。IDE 三路路由劫持（Phase 2.75.5）对 Master 负载的影响极小（仅增加少量路由分发逻辑），与 Phase 6 模块共用同一 Master 实例，无需额外扩容。
---

---

## 附录 A：CCS 源码关键文件映射 (Python 移植参考)

| CCS 文件 (TypeScript) | Python 实现文件 | 主要功能 |
|-----------------------|---------------------|----------|
| `src/cursor/cursor-protobuf-schema.ts` | `master/protocol/cursor/schema.py` | Protobuf 字段常量与类型定义 |
| `src/cursor/cursor-protobuf-encoder.ts` | `master/protocol/cursor/encoder.py` | Protobuf 编码器 |
| `src/cursor/cursor-protobuf-decoder.ts` | `master/protocol/cursor/decoder.py` | Protobuf 解码器 |
| `src/cursor/cursor-stream-parser.ts` | `master/protocol/cursor/stream_parser.py` | 流式帧解析器 |
| `src/cursor/cursor-client-policy.ts` | `master/protocol/cursor/checksum.py` | Jyh Checksum + 请求头构建 |
| `src/cursor/cursor-translator.ts` | `master/protocol/cursor/translator.py` | OpenAI → Cursor 消息转换 |
| `src/cursor/cursor-executor.ts` | `master/protocol/cursor/executor.py` | HTTP/2 执行器 (核心) |
| `src/cursor/cursor-daemon-entry.ts` | `master/api/routes/cursor_proxy.py` | HTTP Server + API 路由 |
| `src/cursor/cursor-auth.ts` | `master/core/docker_scheduler.py` | `launch_cursor_task()` 生成 `machine_id`，`WorkerEnv` 注入环境变量 |
| — (新增) | `master/protocol/cursor/credential_replacer.py` | IDE 插件凭证替换层：替换 Authorization + x-cursor-checksum headers，body 原样透传 |
| — (新增) | `master/api/routes/ide_plugin_proxy.py` | IDE 插件协议路由：接收插件转发的 CCS 请求，调用 credential_replacer + executor 转发 |

### Windsurf API 参考文档

| 文档 | 地址 |
|------|------|
| `Exafunction/codeium.el` | https://github.com/Exafunction/codeium.el | **首选参考**：Emacs 客户端，包含完整 gRPC/Protobuf API 定义 |
| `Exafunction/codeium-sublime` | https://github.com/Exafunction/codeium-sublime | Sublime Text 插件源码 |
| Windsurf Enterprise API | https://docs.windsurf.com/plugins/accounts/api-reference/api-introduction | 仅 Analytics/Config，**无聊天 API** |
| Windsurf Cascade 产品 | https://windsurf.com/cascade | 产品介绍，需逆向 |

### Windsurf Protocol 源码映射（Phase 2.8 参考）

| codeium.el 中的实现 | Python 目标文件 | 说明 |
|---------------------|-----------------|------|
| `codeium.el` protobuf definitions | `master/protocol/windsurf/schema.py` | `GetCompletionsRequest`, `GetChatMessageRequest` 等 |
| `codeium.el` socket → gRPC framing | `master/protocol/windsurf/encoder.py` | Varint 编码 + gRPC 帧封装 |
| `codeium.el` response parsing | `master/protocol/windsurf/decoder.py` | gRPC 帧解析 + protobuf 解码 |
| `codeium.el` API calls | `master/protocol/windsurf/client.py` | `WindsurfClient` + `WindsurfTranslator` |

> ⚠️ **AI 聊天（Cascade）端点确认**：需在 Phase 2.8 Task 1 中通过抓包 Windsurf IDE 插件实际验证 `GetChatMessage` 的 protobuf 结构。 Windsurf 与 Codeium 共用同一后端 `server.codeium.com`，区别仅在于插件客户端不同。

