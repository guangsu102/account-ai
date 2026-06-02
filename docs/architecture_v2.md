# 技术架构文档 V2.0：账号池中间层架构

> **架构演进**：从自建 Proxy 层升级为账号池中间层架构  
> **核心理念**：账号池作为唯一凭据管理中心，渠道服务零凭据持有，动态 checkout/checkin  
> **设计目标**：多平台动态扩展、高可用、易维护

---

## 一、架构总览

### 1.1 三层架构

```
┌─────────────────────────────────────────────────────────┐
│                  Layer 1: 对外接入层                     │
│                                                         │
│  ┌─────────────────────────────────────────────────┐  │
│  │           New-API (Port 3000)                   │  │
│  │  - API Key 鉴权、客户配额与用量统计               │  │
│  │  - 多渠道负载均衡                                │  │
│  │  - OpenAI 兼容接口                              │  │
│  └─────────────────────────────────────────────────┘  │
└────────────────────┬────────────────────────────────────┘
                     │ HTTP (内网)
┌────────────────────┴────────────────────────────────────┐
│                  Layer 2: 渠道服务层                     │
│                                                         │
│  ┌──────────────────┐        ┌──────────────────┐     │
│  │ Cursor 渠道服务  │        │ Windsurf 渠道服务│     │
│  │ (Port 8001)      │        │ (Port 8002)      │     │
│  │ - CCS 协议转发   │        │ - gRPC 协议转发  │     │
│  │ - 零凭据持有     │        │ - 零凭据持有     │     │
│  └────────┬─────────┘        └────────┬─────────┘     │
│           │                           │               │
│           └───────────┬───────────────┘               │
└───────────────────────┼───────────────────────────────┘
                        │ X-Internal-Secret
┌───────────────────────┴───────────────────────────────┐
│                  Layer 3: 账号池服务层                  │
│                                                        │
│  ┌────────────────────────────────────────────────┐  │
│  │         账号池服务 (Port 8000)                  │  │
│  │  /internal/pool/checkout  - 借出账号           │  │
│  │  /internal/pool/checkin   - 归还账号           │  │
│  │  /internal/pool/stats     - 池状态             │  │
│  │                                                │  │
│  │  核心模块：                                     │  │
│  │  - 账号选择策略 (健康分、亲和性)               │  │
│  │  - 健康检测调度 (Token刷新、账号额度状态)       │  │
│  │  - 自动补充调度 (账号不足触发RPA)              │  │
│  │  - 租约管理 (Redis TTL + zombie cleaner)      │  │
│  └────────────────────────────────────────────────┘  │
└────────────────────┬───────────────────────────────────┘
                     │
┌────────────────────┴───────────────────────────────────┐
│              Layer 4: 数据持久层                        │
│                                                        │
│  ┌──────────────────┐        ┌──────────────────┐    │
│  │ PostgreSQL       │        │ Redis            │    │
│  │ - 账号凭据       │        │ - 租约管理       │    │
│  │ - 健康分/额度    │        │ - 分布式锁       │    │
│  │ - 任务日志       │        │ - 会话亲和性     │    │
│  └──────────────────┘        └──────────────────┘    │
└────────────────────────────────────────────────────────┘
                     ↑
┌────────────────────┴───────────────────────────────────┐
│              Layer 5: 账号生产层                        │
│                                                        │
│  ┌────────────────────────────────────────────────┐  │
│  │         RPA Worker Pool (Docker)               │  │
│  │  - Playwright 自动注册                         │  │
│  │  - 多平台插件化 (cursor_bot / windsurf_bot)   │  │
│  │  - 凭据提取 + 指纹记录                         │  │
│  └────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────┘
```

### 1.2 核心设计原则

| 原则 | 说明 |
|------|------|
| **零凭据持有** | 渠道服务不持有任何账号凭据，每次请求动态 checkout |
| **集中管控** | 所有账号状态、健康分、平台账号额度由账号池服务统一管理 |
| **插件化扩展** | 新增平台只需实现3个接口，无需修改核心代码 |
| **租约保护** | Redis TTL + zombie cleaner 防止账号永久锁死 |
| **指纹绑定** | 注册时的代理/UA 自动记录，checkout 时返回 |
| **会话亲和** | 同一用户尽量复用同一账号（Cursor） |

---

## 二、核心模块设计

### 2.1 Checkout/Checkin 机制

#### 2.1.1 Checkout 流程

```python
# 渠道服务请求
POST /internal/pool/checkout
Header: X-Internal-Secret: <共享密钥>
Body: {
    "platform": "cursor",
    "request_id": "uuid",  # 幂等键
    "user_hint": "user-hash-xxx"  # 可选，用于会话亲和性
}

# 账号池服务处理
1. 验证 X-Internal-Secret
2. 幂等检查 (Redis: pool:checkout:idempotent:{request_id})
3. 查询平台配置 (platform_configs 表)
4. 动态加载池管理器 (get_pool_manager(config.pool_manager_class))
5. 选择账号 (pool_manager.select_account(user_hint))
6. 生成租约 (lease_id, TTL=5分钟)
7. 写入 Redis (pool:lease:{lease_id})
8. 返回凭据 + 指纹信息

# 响应
{
    "lease_id": "uuid",
    "platform": "cursor",
    "account_id": 123,
    "pool_id": 456,
    "credentials": {
        "access_token": "...",
        "machine_id": "..."  # Cursor 专有
    },
    "proxy_endpoint": "socks5://...",  # 注册时绑定的代理
    "expires_in": 300
}
```

#### 2.1.2 Checkin 流程

```python
# 渠道服务请求
POST /internal/pool/checkin
Header: X-Internal-Secret: <共享密钥>
Body: {
    "lease_id": "uuid",
    "pool_id": 456,
    "platform": "cursor",
    "status": "success" | "failure" | "rate_limit" | "token_expired",
    "error_message": "optional",
    "tokens_used": 1500  # 可选
}

# 账号池服务处理
1. 验证 X-Internal-Secret
2. 读取租约 (Redis: pool:lease:{lease_id})
3. 验证 pool_id 匹配
4. 调用 pool_manager.report_success/failure/rate_limit
5. 更新账号健康分、配额、last_used_at
6. 删除租约 (Redis DEL)
7. 返回确认
```

### 2.2 租约管理

#### 2.2.1 租约数据结构

```python
# Redis Key: pool:lease:{lease_id}
# TTL: 300 秒 (5分钟)
{
    "lease_id": "uuid",
    "platform": "cursor",
    "pool_id": 456,
    "account_id": 123,
    "checked_out_at": "2026-05-28T12:00:00Z"
}
```

#### 2.2.2 租约清理机制

```python
# 1. Redis TTL 自动过期 (5分钟)
# 2. Zombie Cleaner 定时扫描 (每分钟)
async def clean_expired_leases():
    # 扫描所有租约
    lease_keys = await redis.keys("pool:lease:*")
    for key in lease_keys:
        lease = await redis.get(key)
        if datetime.now(UTC) > lease["checked_out_at"] + timedelta(minutes=5):
            # 强制归还
            await redis.delete(key)
            log.warning(f"Force released expired lease: {lease['lease_id']}")
```

### 2.3 多平台插件化设计

#### 2.3.1 平台抽象接口

```python
# 注册插件接口 (Worker 侧)
class BasePlatformBot(ABC):
    @abstractmethod
    async def register(self, task: TaskLog) -> Dict[str, Any]:
        """执行注册流程，返回凭据和元数据."""
        pass
    
    @abstractmethod
    async def extract_credentials(self, page) -> Dict[str, Any]:
        """从浏览器提取凭据."""
        pass
    
    @abstractmethod
    def get_required_assets(self) -> Dict[str, bool]:
        """返回所需资产类型."""
        pass

# 池管理器接口 (Master 侧)
class BasePoolManager(ABC):
    @abstractmethod
    async def select_account(self, user_id: str | None) -> Tuple[Any, Any]:
        """选择可用账号."""
        pass
    
    @abstractmethod
    async def report_success(self, pool_id: int) -> None:
        """上报成功调用."""
        pass
    
    @abstractmethod
    async def report_failure(self, pool_id: int, error: str) -> None:
        """上报失败调用."""
        pass
```

#### 2.3.2 平台注册流程

```python
# 1. 数据库配置
INSERT INTO platform_configs (
    platform_key, platform_name, protocol_type,
    registration_plugin, pool_manager_class, pool_table_name
) VALUES (
    'kimi', 'Kimi AI', 'rest',
    'kimi_bot', 'KimiPoolManager', 'kimi_account_pools'
);

# 2. 实现注册插件
class KimiBot(BasePlatformBot):
    async def register(self, task):
        # 打开注册页面
        # 填写表单
        # 提取凭据
        return {"credentials": {"api_key": "..."}}

# 3. 实现池管理器
class KimiPoolManager(BasePoolManager):
    async def select_account(self, user_id):
        # 选择健康分最高的账号
        ...

# 4. 注册到工厂
PLATFORM_BOTS = {"kimi_bot": KimiBot}
POOL_MANAGERS = {"KimiPoolManager": KimiPoolManager}
```

### 2.4 健康检测与自动补充

#### 2.4.1 健康检测调度

```python
# Cursor: 每小时同步账号额度状态
async def sync_cursor_account_state():
    pools = await db.execute(
        select(CursorAccountPool).where(
            CursorAccountPool.health_score > 0
        )
    )
    for pool in pools:
        # 调用平台账号状态接口
        usage = await cursor_api.get_usage(pool.account.access_token)
        pool.credit_remaining = usage["credit_remaining"]
        pool.trial_end_at = usage["trial_end_at"]

# Cursor: 每日刷新 Token
async def refresh_cursor_tokens():
    pools = await db.execute(
        select(CursorAccountPool).where(
            CursorAccountPool.token_imported_at < datetime.now(UTC) - timedelta(hours=20)
        )
    )
    for pool in pools:
        # 分配 Worker 重新登录
        task = await create_refresh_task(pool)
        await enqueue_task(task)
```

#### 2.4.2 自动补充调度

```python
# 每5分钟检查一次
async def check_pool_replenishment():
    configs = await db.execute(
        select(PlatformPoolConfig).where(
            PlatformPoolConfig.is_enabled == True
        )
    )
    for config in configs:
        # 查询可用账号数
        available = await db.execute(
            select(func.count()).select_from(
                get_pool_table(config.platform_id)
            ).where(
                health_score > 0
            )
        )
        count = available.scalar()
        
        # 低于阈值触发补充
        if count < config.pool_min_size:
            needed = config.replenish_batch_size
            if count + needed > config.pool_max_size:
                needed = config.pool_max_size - count
            
            # 生成注册任务
            for _ in range(needed):
                task = await create_registration_task(
                    platform=config.platform_id,
                    source="auto_replenish"
                )
                await enqueue_task(task)
```

---

## 三、数据模型设计

### 3.1 核心表结构

#### 3.1.1 平台配置表

```sql
CREATE TABLE platform_configs (
    id SERIAL PRIMARY KEY,
    platform_key VARCHAR(20) UNIQUE NOT NULL,
    platform_name VARCHAR(64) NOT NULL,
    status VARCHAR(20) DEFAULT 'ENABLED',
    
    -- 协议配置
    protocol_type VARCHAR(20) NOT NULL,  -- 'ccs' | 'grpc' | 'rest'
    
    -- 注册配置
    registration_enabled BOOLEAN DEFAULT TRUE,
    registration_plugin VARCHAR(64),
    
    -- 账号池配置
    pool_manager_class VARCHAR(64),
    pool_table_name VARCHAR(64),
    
    -- 平台特性
    features JSONB,
    
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

#### 3.1.2 账号主表

```sql
CREATE TABLE accounts (
    id SERIAL PRIMARY KEY,
    platform_id INTEGER REFERENCES platform_configs(id),
    email VARCHAR(255) NOT NULL,
    password_encrypted TEXT NOT NULL,
    access_token TEXT,
    status VARCHAR(32) DEFAULT 'AVAILABLE',
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

#### 3.1.3 Cursor 账号池表

```sql
CREATE TABLE cursor_account_pools (
    id SERIAL PRIMARY KEY,
    account_id INTEGER REFERENCES accounts(id),
    machine_id VARCHAR(64) UNIQUE NOT NULL,
    
    -- Token 生命周期
    token_imported_at TIMESTAMPTZ NOT NULL,
    token_expires_at TIMESTAMPTZ NOT NULL,
    
    -- 额度体系
    credit_base INTEGER DEFAULT 2000,
    credit_remaining INTEGER DEFAULT 2000,
    credit_total_spent INTEGER DEFAULT 0,
    credit_overage_pct NUMERIC(3,2) DEFAULT 0.5,
    
    -- 健康管理
    health_score INTEGER DEFAULT 100,
    consecutive_failures INTEGER DEFAULT 0,
    rate_limit_until TIMESTAMPTZ,
    
    -- 指纹绑定
    registration_proxy_endpoint VARCHAR(512),
    registration_user_agent VARCHAR(512),
    
    last_used_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX ix_cursor_pools_health ON cursor_account_pools(health_score DESC, rate_limit_until)
  WHERE health_score > 0;
```

#### 3.1.4 会话亲和性表

```sql
CREATE TABLE cursor_user_bindings (
    id SERIAL PRIMARY KEY,
    user_id VARCHAR(128) NOT NULL,
    account_pool_id INTEGER REFERENCES cursor_account_pools(id),
    bound_at TIMESTAMPTZ DEFAULT NOW(),
    request_count INTEGER DEFAULT 0,
    is_active BOOLEAN DEFAULT TRUE,
    UNIQUE(user_id) WHERE is_active = TRUE
);
```

### 3.2 Redis 数据结构

```python
# 租约
pool:lease:{lease_id} = {pool_id, platform, checked_out_at}
TTL: 300秒

# 幂等缓存
pool:checkout:idempotent:{request_id} = {lease_id, credentials, ...}
TTL: 360秒

# 分布式锁
pool:lock:account:{pool_id} = 1
TTL: 10秒

# 会话亲和性缓存
pool:affinity:{user_id} = pool_id
TTL: 3600秒
```

---

## 四、安全设计

### 4.1 认证体系

| 层级 | 认证方式 | 说明 |
|------|---------|------|
| New-API → 用户 | API Key | New-API 自带 |
| New-API → 渠道服务 | 无 | 内网信任 |
| 渠道服务 → 账号池 | X-Internal-Secret | 共享密钥 |
| 账号池 → DB/Redis | 密码 | 配置文件 |

### 4.2 网络隔离

```
┌─────────────────────────────────────────────────────────┐
│  公网                                                   │
│  ├─ New-API (Port 3000)  ✅ 对外暴露                   │
│  └─ Nginx (Port 80/443)  ✅ 对外暴露                   │
└─────────────────────────────────────────────────────────┘
                     │
┌─────────────────────┴───────────────────────────────────┐
│  内网                                                   │
│  ├─ 账号池服务 (Port 8000)  ❌ 不对外                  │
│  ├─ 渠道服务 (Port 8001/8002)  ❌ 不对外               │
│  ├─ PostgreSQL (Port 5432)  ❌ 不对外                  │
│  └─ Redis (Port 6379)  ❌ 不对外                       │
└─────────────────────────────────────────────────────────┘
```

### 4.3 凭据保护

```python
# 1. 数据库加密存储
from cryptography.fernet import Fernet
password_encrypted = fernet.encrypt(password.encode())

# 2. 日志脱敏
log.info(f"Checkout: pool_id={pool_id}, token={token[:8]}***")

# 3. 租约自动过期
Redis TTL = 300秒，防止凭据泄露

# 4. X-Internal-Secret 环境变量
INTERNAL_SECRET=<随机生成的64位密钥>
```

---

## 五、性能优化

### 5.1 数据库优化

```sql
-- 高频查询索引
CREATE INDEX ix_cursor_pools_health ON cursor_account_pools(health_score DESC)
  WHERE health_score > 0 AND (rate_limit_until IS NULL OR rate_limit_until < NOW());

-- 分区表 (可选，账号数 > 100万时)
CREATE TABLE cursor_account_pools_2026 PARTITION OF cursor_account_pools
  FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
```

### 5.2 Redis 缓存

```python
# 会话亲和性缓存
user_pool_id = await redis.get(f"pool:affinity:{user_id}")
if user_pool_id:
    pool = await db.get(CursorAccountPool, user_pool_id)
    if pool.is_healthy():
        return pool  # 命中缓存，跳过 DB 查询

# 池统计缓存
stats = await redis.get(f"pool:stats:{platform}")
if not stats:
    stats = await pool_manager.get_pool_stats()
    await redis.setex(f"pool:stats:{platform}", 60, json.dumps(stats))
```

### 5.3 连接池配置

```python
# PostgreSQL 连接池
engine = create_async_engine(
    DATABASE_URL,
    pool_size=20,  # 核心连接数
    max_overflow=10,  # 溢出连接数
    pool_pre_ping=True,  # 连接健康检查
)

# Redis 连接池
redis_pool = redis.ConnectionPool(
    host=REDIS_HOST,
    port=REDIS_PORT,
    max_connections=50,
)
```

---

## 六、监控与告警

### 6.1 关键指标

| 指标 | 说明 | 告警阈值 |
|------|------|----------|
| 可用账号数 | 各平台健康账号数量 | < pool_min_size |
| 租约超时率 | 未 checkin 的租约比例 | > 5% |
| 账号健康分 | 平均健康分 | < 60 |
| Checkout 延迟 | P99 延迟 | > 500ms |
| Token 刷新失败率 | Cursor Token 刷新失败比例 | > 10% |

### 6.2 日志规范

```python
# 结构化日志
log.info(
    "Checkout success",
    extra={
        "platform": "cursor",
        "pool_id": 456,
        "lease_id": "uuid",
        "user_id": "hash",
        "latency_ms": 120,
    }
)
```

---

## 七、部署清单

### 7.1 环境变量

```bash
# 数据库
DATABASE_HOST=localhost
DATABASE_PORT=5432
DATABASE_NAME=cursor_account
DATABASE_USER=postgres
DATABASE_PASSWORD=<密码>

# Redis
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_PASSWORD=<密码>

# 内部认证
INTERNAL_SECRET=<随机64位密钥>

# 租约配置
LEASE_TTL_SECONDS=300

# New-API (可选)
NEWAPI_BASE_URL=http://new-api:3000
NEWAPI_ADMIN_TOKEN=<管理员Token>
```

### 7.2 Docker Compose

```yaml
version: '3.8'
services:
  postgres:
    image: postgres:15
    environment:
      POSTGRES_DB: cursor_account
      POSTGRES_PASSWORD: ${DATABASE_PASSWORD}
    volumes:
      - postgres_data:/var/lib/postgresql/data
  
  redis:
    image: redis:7-alpine
    command: redis-server --requirepass ${REDIS_PASSWORD}
  
  account-pool:
    build: ./master
    ports:
      - "8000:8000"
    environment:
      DATABASE_HOST: postgres
      REDIS_HOST: redis
      INTERNAL_SECRET: ${INTERNAL_SECRET}
    depends_on:
      - postgres
      - redis
  
  new-api:
    image: calciumion/new-api:latest
    ports:
      - "3000:3000"
    environment:
      SQL_DSN: postgres://...
```

---

## 八、与旧架构对比

| 维度 | 旧架构 | 新架构 (V2.0) |
|------|--------|---------------|
| 凭据管理 | 渠道服务持有 | **零持有，动态 checkout** |
| 账号状态感知 | 延迟（需轮询） | **实时（checkin 上报）** |
| Token 刷新 | 渠道服务负责 | **账号池统一刷新** |
| 平台扩展 | 硬编码 | **插件化，零侵入** |
| 代理绑定 | 无 | **注册时自动记录** |
| 会话亲和性 | 无 | **支持（Cursor）** |
| 租约保护 | 无 | **Redis TTL + cleaner** |
| 并发控制 | 无 | **Redis 分布式锁** |

---

## 附录：关键代码路径

```
master/
├── api/
│   ├── pool_checkout.py          ← Checkout/Checkin API
│   ├── callback.py               ← Worker 回调
│   └── platforms.py              ← 平台管理
├── services/
│   ├── base_pool_manager.py      ← 池管理器基类
│   ├── cursor_pool_manager.py    ← Cursor 池管理器
│   ├── cursor_select_strategy.py ← 账号选择策略
│   └── pool_replenishment_scheduler.py ← 自动补充
├── models/
│   ├── platform_config.py        ← 平台配置
│   ├── account.py                ← 账号主表
│   └── cursor_account_pool.py    ← Cursor 池表
└── core/
    ├── config.py                 ← 配置管理
    └── redis_pool.py             ← Redis 连接池

worker/bot/plugins/
├── base_platform_bot.py          ← 注册插件基类
├── cursor_bot.py                 ← Cursor 注册插件
└── windsurf_bot.py               ← Windsurf 注册插件
```
