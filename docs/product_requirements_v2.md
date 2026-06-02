# 产品需求文档 V2.0：多平台 AI 账号池中间层架构

> **架构变更**：从自建 Proxy 层改为 **账号池中间层 + New-API + 渠道服务** 三层架构  
> **核心价值**：账号池作为唯一凭据管理中心，支持多平台动态扩展，渠道服务零凭据持有  
> **初期支持**：Cursor + Windsurf 双平台，后续可扩展至 Kimi、Claude、GPT 等

---

## 一、产品定位与核心价值

### 1.1 产品定位

一个以 **多平台账号池运营** 为核心的 AI API 分发中台，提供：
- **账号自动注册**：RPA 机器人批量生产各平台账号
- **账号池管理**：健康检测、自动补充、指纹绑定、平台账号额度状态
- **API 分发服务**：由 New-API 对外提供统一的 OpenAI 兼容接口

### 1.2 新架构总览

```
┌─────────────────────────────────────────────────────────┐
│                    用户请求                              │
│          (OpenAI SDK / IDE 插件)                        │
└────────────────────┬────────────────────────────────────┘
                     │
                     ↓
┌─────────────────────────────────────────────────────────┐
│              New-API 面板                                │
│  - API Key 鉴权                                         │
│  - 配额管理                                             │
│  - 多渠道负载均衡                                        │
└────────────────────┬────────────────────────────────────┘
                     │
         ┌───────────┴───────────┐
         ↓                       ↓
┌──────────────────┐    ┌──────────────────┐
│ Cursor 渠道服务  │    │ Windsurf 渠道服务│
│ (开源项目改造)   │    │ (开源项目改造)   │
└────────┬─────────┘    └────────┬─────────┘
         │                       │
         │  checkout/checkin     │
         └───────────┬───────────┘
                     ↓
┌─────────────────────────────────────────────────────────┐
│           账号池服务 (本项目核心)                        │
│  - /internal/pool/checkout  (借出账号)                  │
│  - /internal/pool/checkin   (归还+上报健康)             │
│  - 账号选择策略 (健康分、会话亲和性)                     │
│  - 健康检测 (账号额度状态、Token刷新)                    │
│  - 自动补充 (账号不足时触发RPA)                          │
└────────────────────┬────────────────────────────────────┘
                     │
                     ↓
┌─────────────────────────────────────────────────────────┐
│              PostgreSQL + Redis                         │
│  - 账号凭据 (access_token + machine_id)                │
│  - 健康分、平台账号额度、租约管理                         │
└─────────────────────────────────────────────────────────┘
                     ↑
                     │ 账号不足时触发
┌─────────────────────────────────────────────────────────┐
│              RPA Worker (Docker)                        │
│  - Playwright 自动注册                                  │
│  - 提取凭据 + 指纹信息                                   │
│  - 回调写入账号池                                        │
└─────────────────────────────────────────────────────────┘
```

### 1.3 核心变更点

| 模块 | 旧架构 | 新架构 (方案A) |
|------|--------|---------------|
| 对外代理层 | 本项目自建 `/v1/*` | **New-API 负责** |
| API Key 管理 | 本项目自建 | **New-API 负责** |
| 配额管理 | QuotaMiddleware | **New-API 负责** |
| 协议转发 | 本项目内置 CCS/gRPC | **渠道服务负责** |
| 账号凭据持有 | 渠道服务启动时读取 | **零持有，动态 checkout** |
| 账号池管理 | 本项目核心 | **保留并增强** |
| RPA 注册 | 本项目核心 | **保留** |

---

## 二、多平台动态扩展设计

### 2.1 平台抽象层

每个平台需要实现三个核心接口：

```python
# 1. 注册插件 (Worker 侧)
class BasePlatformBot(ABC):
    async def register(self, task) -> Dict  # 执行注册流程
    async def extract_credentials(self, page) -> Dict  # 提取凭据
    def get_required_assets(self) -> Dict  # 所需资产类型

# 2. 账号池管理器 (Master 侧)
class BasePoolManager(ABC):
    async def select_account(self, user_id) -> Tuple  # 选择账号
    async def report_success(self, pool_id) -> None  # 上报成功
    async def report_failure(self, pool_id, error) -> None  # 上报失败
    async def get_pool_stats(self) -> Dict  # 池统计

# 3. 协议处理器 (渠道服务侧)
class BaseProtocolHandler(ABC):
    async def forward_request(self, credentials, messages, model, stream)  # 转发请求
    def get_supported_models(self) -> List[str]  # 支持的模型
```

### 2.2 平台配置表

```sql
CREATE TABLE platform_configs (
    id SERIAL PRIMARY KEY,
    platform_key VARCHAR(20) UNIQUE NOT NULL,  -- 'cursor' | 'windsurf' | 'kimi'
    platform_name VARCHAR(64) NOT NULL,
    status VARCHAR(20) DEFAULT 'ENABLED',  -- ENABLED | DISABLED
    
    -- 协议配置
    protocol_type VARCHAR(20) NOT NULL,  -- 'ccs' | 'grpc' | 'rest'
    
    -- 注册配置
    registration_enabled BOOLEAN DEFAULT TRUE,
    registration_plugin VARCHAR(64),  -- 'cursor_bot' | 'windsurf_bot'
    
    -- 账号池配置
    pool_manager_class VARCHAR(64),  -- 'CursorPoolManager'
    pool_table_name VARCHAR(64),  -- 'cursor_account_pools'
    
    -- 平台特性 (JSONB)
    features JSONB,  -- {"supports_streaming": true, "requires_machine_id": true}
    
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

### 2.3 新增平台流程

**以 Kimi 为例：**

```sql
-- 1. 插入平台配置
INSERT INTO platform_configs (
    platform_key, platform_name, protocol_type,
    registration_plugin, pool_manager_class, pool_table_name
) VALUES (
    'kimi', 'Kimi AI', 'rest',
    'kimi_bot', 'KimiPoolManager', 'kimi_account_pools'
);

-- 2. 创建账号池表
CREATE TABLE kimi_account_pools (
    id SERIAL PRIMARY KEY,
    account_id INTEGER REFERENCES accounts(id),
    health_score INTEGER DEFAULT 100,
    platform_credit_remaining INTEGER,
    last_used_at TIMESTAMPTZ,
    registration_proxy_endpoint VARCHAR(512)
);
```

```python
# 3. 实现注册插件
# worker/bot/plugins/kimi_bot.py
class KimiBot(BasePlatformBot):
    async def register(self, task):
        # 打开 Kimi 注册页面
        # 填写邮箱、密码
        # 处理验证码
        # 提取平台账号凭据
        return {"credentials": {"access_token": "..."}}

# 4. 实现池管理器
# master/services/kimi_pool_manager.py
class KimiPoolManager(BasePoolManager):
    async def select_account(self, user_id):
        # 选择健康分最高的账号
        ...

# 5. 注册到工厂
# worker/bot/plugins/__init__.py
PLATFORM_BOTS = {
    "cursor_bot": CursorBot,
    "windsurf_bot": WindsurfBot,
    "kimi_bot": KimiBot,  # 新增
}
```

---

## 三、Cursor 平台详细设计

### 3.1 协议特点

| 维度 | 说明 |
|------|------|
| 协议类型 | ConnectRPC + Protobuf (二进制) |
| API 端点 | `https://api2.cursor.sh/aiserver.v1.AiService/StreamChat` |
| HTTP 版本 | HTTP/2 |
| 认证方式 | `Bearer {access_token}` + `x-cursor-checksum` |
| 机器标识 | `machine_id`（32位16进制，Master生成） |
| Token 过期 | 24小时，需自动刷新 |

### 3.2 账号池表结构

```sql
CREATE TABLE cursor_account_pools (
    id SERIAL PRIMARY KEY,
    account_id INTEGER REFERENCES accounts(id),
    machine_id VARCHAR(64) UNIQUE NOT NULL,
    
    -- Token 生命周期
    token_imported_at TIMESTAMPTZ NOT NULL,
    token_expires_at TIMESTAMPTZ NOT NULL,
    
    -- 额度体系 (美分)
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
```

### 3.3 Checkout 返回结构

```json
{
  "lease_id": "uuid",
  "platform": "cursor",
  "account_id": 123,
  "pool_id": 456,
  "credentials": {
    "access_token": "eyJ...",
    "machine_id": "a1b2c3d4..."
  },
  "proxy_endpoint": "socks5://user:pass@proxy-host:1080",
  "expires_in": 300
}
```

### 3.4 健康检测与 Token 刷新

```python
# 每小时定时任务
async def sync_cursor_account_state():
    # 调用平台账号状态接口
    # 同步 credit_remaining / trial_end_at
    # 检测即将到期账号

# 每日定时任务
async def refresh_cursor_tokens():
    # 扫描 token_imported_at 超过 20h 的账号
    # 分配 Worker 容器重新登录
    # 提取新 access_token (machine_id 不变)
    # 更新账号池
```

---

## 四、Windsurf 平台详细设计

### 4.1 协议特点

| 维度 | 说明 |
|------|------|
| 协议类型 | gRPC/Protobuf + 部分 REST |
| API 端点 | `https://server.codeium.com/exa.language_server_pb.*` |
| 认证方式 | `Bearer {api_key}` |
| 机器标识 | 无需 machine_id |
| Token 过期 | 通常无固定过期 |

### 4.2 账号池表结构

```sql
CREATE TABLE windsurf_account_pools (
    id SERIAL PRIMARY KEY,
    account_id INTEGER REFERENCES accounts(id),
    
    -- 健康管理
    health_score INTEGER DEFAULT 100,
    consecutive_failures INTEGER DEFAULT 0,
    
    -- 指纹绑定
    registration_proxy_endpoint VARCHAR(512),
    
    last_used_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

### 4.3 Checkout 返回结构

```json
{
  "lease_id": "uuid",
  "platform": "windsurf",
  "account_id": 789,
  "pool_id": 101,
  "credentials": {
    "access_token": "..."
  },
  "proxy_endpoint": null,
  "expires_in": 300
}
```

---

## 五、核心业务流程

### 5.1 账号注册流程

```
[用户触发 / 自动补充]
    ↓
[创建任务 TaskLog]
    ↓
[分配 Worker 容器]
    ↓
[Worker 执行注册]
    ├─ 打开浏览器 (Playwright)
    ├─ 填写邮箱、密码
    ├─ 处理验证码
    ├─ 提取凭据 (access_token + machine_id)
    └─ 记录注册代理 (proxy_endpoint)
    ↓
[回调 Master: POST /internal/task/{task_id}/callback]
    ├─ 写入 accounts 表
    ├─ 写入 cursor_account_pools 表
    └─ 标记任务 SUCCESS
    ↓
[账号进入可用池]
```

### 5.2 API 请求流程

```
[用户请求]
    ↓
[New-API]
    ├─ 验证 API Key
    ├─ 检查配额
    └─ 选择渠道 (Cursor / Windsurf)
    ↓
[渠道服务]
    ├─ POST /internal/pool/checkout
    │   └─ 返回 {lease_id, credentials, proxy_endpoint}
    ├─ 用凭据 + 代理转发请求
    │   ├─ Cursor: CCS 协议 + machine_id checksum
    │   └─ Windsurf: gRPC/Protobuf
    ├─ 得到响应
    └─ POST /internal/pool/checkin
        └─ {lease_id, status: "success", tokens_used: 1500}
    ↓
[账号池服务]
    ├─ 更新 health_score
    ├─ 更新 credit_remaining (Cursor)
    └─ 删除租约
    ↓
[返回用户]
```

### 5.3 自动补充流程

```
[定时任务: 每5分钟]
    ↓
[查询各平台可用账号数]
    ↓
[可用数 < pool_min_size?]
    ├─ 否 → 无操作
    └─ 是 → 计算需补充数量
        ├─ 检查 pool_max_size 限制
        ├─ 生成 N 个注册任务
        └─ 入队 Redis
    ↓
[Worker 消费任务]
    ↓
[注册成功 → 自动入池]
```

---

## 六、核心数据模型

### 6.1 Account 表（通用）

```sql
CREATE TABLE accounts (
    id SERIAL PRIMARY KEY,
    platform_id INTEGER REFERENCES platform_configs(id),
    email VARCHAR(255) NOT NULL,
    password_encrypted TEXT NOT NULL,
    access_token TEXT,  -- 主凭据
    status VARCHAR(32) DEFAULT 'AVAILABLE',
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

### 6.2 AccountLease 表（租约管理）

```sql
CREATE TABLE account_leases (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pool_id INTEGER NOT NULL,
    platform VARCHAR(32) NOT NULL,
    channel_id VARCHAR(64) NOT NULL,
    request_id VARCHAR(128) UNIQUE NOT NULL,
    status VARCHAR(32) DEFAULT 'active',
    checked_out_at TIMESTAMPTZ DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    checked_in_at TIMESTAMPTZ,
    result VARCHAR(32)
);
```

### 6.3 PlatformPoolConfig 表（自动补充配置）

```sql
CREATE TABLE platform_pool_config (
    id SERIAL PRIMARY KEY,
    platform_id VARCHAR(20) UNIQUE NOT NULL,
    pool_min_size INTEGER DEFAULT 5,
    pool_max_size INTEGER DEFAULT 100,
    replenish_batch_size INTEGER DEFAULT 3,
    check_interval_secs INTEGER DEFAULT 300,
    is_enabled BOOLEAN DEFAULT TRUE,
    last_check_at TIMESTAMPTZ,
    last_replenish_at TIMESTAMPTZ
);
```

---

## 七、API 接口清单

### 7.1 内部接口（渠道服务调用）

| 接口 | 方法 | 说明 |
|------|------|------|
| `/internal/pool/checkout` | POST | 借出账号 |
| `/internal/pool/checkin` | POST | 归还账号 |
| `/internal/pool/stats` | GET | 池状态统计 |
| `/internal/task/{task_id}/callback` | POST | Worker 回调 |

### 7.2 管理接口（运维使用）

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/v1/platforms` | GET | 列出所有平台 |
| `/api/v1/platforms/{key}/status` | PATCH | 启用/停用平台 |
| `/api/v1/accounts` | GET | 查询账号列表 |
| `/api/v1/pool/{platform}/stats` | GET | 平台池统计 |
| `/api/v1/pool-config/{platform}` | GET/PUT | 池配置管理 |
| `/api/v1/tasks` | GET/POST | 任务管理 |

---

## 八、部署架构

### 8.1 服务组件

```
┌─────────────────────────────────────────────────────────┐
│  Nginx (Port 80/443)                                    │
│  - SSL 终止                                             │
│  - 反向代理                                             │
└────────────────────┬────────────────────────────────────┘
                     │
         ┌───────────┴───────────┐
         ↓                       ↓
┌──────────────────┐    ┌──────────────────┐
│ New-API          │    │ 账号池服务        │
│ (Port 3000)      │    │ (Port 8000)      │
│ - 对外暴露       │    │ - 内网访问       │
└────────┬─────────┘    └────────┬─────────┘
         │                       ↑
         ↓                       │
┌──────────────────┐    ┌────────┴─────────┐
│ 渠道服务集群      │────│ X-Internal-Secret│
│ - Cursor (8001)  │    └──────────────────┘
│ - Windsurf (8002)│
└──────────────────┘
         │
         ↓
┌─────────────────────────────────────────────────────────┐
│  PostgreSQL (Port 5432) + Redis (Port 6379)             │
└─────────────────────────────────────────────────────────┘
         ↑
         │
┌─────────────────────────────────────────────────────────┐
│  RPA Worker Pool (Docker)                               │
└─────────────────────────────────────────────────────────┘
```

### 8.2 安全边界

| 服务 | 端口 | 对外暴露 | 认证方式 |
|------|------|---------|----------|
| New-API | 3000 | ✅ 是 | New-API Key |
| 账号池服务 | 8000 | ❌ 否 | X-Internal-Secret |
| 渠道服务 | 8001/8002 | ❌ 否 | 无（内网） |
| PostgreSQL | 5432 | ❌ 否 | 密码 |
| Redis | 6379 | ❌ 否 | 密码 |

---

## 九、一期交付范围

### 9.1 功能清单

| 功能 | Cursor | Windsurf |
|------|:------:|:--------:|
| RPA 自动注册 | ✅ | ✅ |
| 账号池管理 | ✅ | ✅ |
| Checkout/Checkin API | ✅ | ✅ |
| 健康检测 | ✅ | ✅ |
| 自动补充 | ✅ | ✅ |
| Token 刷新 | ✅ | ❌ |
| 会话亲和性 | ✅ | ❌ |
| 动态超额容忍 | ✅ | ❌ |
| 指纹绑定 (代理) | ✅ | ✅ |

### 9.2 技术栈

| 组件 | 技术选型 |
|------|----------|
| 账号池服务 | FastAPI + SQLAlchemy + asyncpg |
| 数据库 | PostgreSQL 15+ |
| 缓存 | Redis 7+ |
| RPA | Playwright + Python |
| 渠道服务 | 基于开源项目改造 (kaitranntt/ccs) |
| 对外代理 | New-API |
| 容器编排 | Docker + docker-compose |

---

## 十、后续扩展方向

### 10.1 新平台接入

- Kimi (月之暗面)
- Claude (Anthropic)
- GPT (OpenAI)
- Gemini (Google)

### 10.2 功能增强

- 账号分级管理（免费/试用/付费）
- 多地域代理池
- 账号成本核算
- 账号池成本与平台账号额度分析报表
- Webhook 通知

### 10.3 性能优化

- 账号池读写分离
- Redis Cluster
- 渠道服务水平扩展
- CDN 加速

---

## 十一、与旧 PRD 的差异

| 维度 | 旧 PRD | 新 PRD (V2.0) |
|------|--------|---------------|
| 架构模式 | 自建 Proxy 层 | **账号池中间层** |
| 凭据管理 | 渠道服务持有 | **零持有，动态 checkout** |
| API Key 管理 | 自建 | **New-API 负责** |
| 平台扩展 | 硬编码 | **插件化，零侵入** |
| 指纹绑定 | 无 | **注册代理自动绑定** |
| 租约管理 | 无 | **Redis TTL + zombie cleaner** |
| 协议处理 | 本项目内置 | **渠道服务负责** |

---

## 附录：术语表

| 术语 | 说明 |
|------|------|
| Checkout | 从账号池借出一个账号，返回凭据和租约ID |
| Checkin | 归还账号，上报使用结果（成功/失败/限流） |
| Lease | 租约，记录账号被借出的时间和状态 |
| Pool Manager | 账号池管理器，负责账号选择和健康管理 |
| Platform Bot | 平台注册插件，负责自动化注册流程 |
| Protocol Handler | 协议处理器，负责转发请求到平台 |
| Machine ID | Cursor 专属机器标识，用于 CCS 协议 checksum |
| Health Score | 健康分，0-100，低于阈值账号被禁用 |
| Credit | Cursor 账号配额，按美分计费 |
| Session Affinity | 会话亲和性，同一用户复用同一账号 |
