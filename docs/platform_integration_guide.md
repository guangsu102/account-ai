# 平台接入指南

> 如何在 **10 分钟内** 为系统新增一个 AI 工具平台的注册与 API 分发支持。

## 前置概念

在开始之前，理解系统的两套模式：

| 模式 | 说明 | 是否需要协议移植 |
|------|------|----------------|
| **纯 RPA 注册** | 仅 Worker RPA 注册入池，无 API 转发 | 否 |
| **RPA + API Proxy** | 注册入池 + API 转发（OpenAI 兼容接口） | **是**（需协议实现） |

本文档覆盖两种模式。

---

## Step 1: 创建 Worker Bot 插件

参考现有插件：`worker/bot/plugins/cursor_bot.py`、`worker/bot/plugins/windsurf_bot.py`。

### 1.1 创建插件文件

在 `worker/bot/plugins/` 下创建 `{platform}_bot.py`：

```python
from worker.bot.base_bot import BaseBot

class NewPlatformBot(BaseBot):
    """新平台 RPA 自动化插件."""

    platform_key = "newplatform"

    async def _execute_flow(self) -> dict:
        # 1. 启动浏览器 / 指纹浏览器
        # 2. 打开注册页面
        # 3. 填写邮箱 + 密码
        # 4. 读取验证码（可复用 IMAP 客户端）
        # 5. 填写验证码
        # 6. 可选：绑卡 / 升级
        # 7. 提取凭证（access_token 等）
        # 8. 返回凭证
        return {
            "access_token": "...",
            "account_email": self.settings.email,
        }
```

### 1.2 插件发现机制

`bot_loader.py` 通过自动扫描 `worker/bot/plugins/` 下所有 `{platform}_bot.py` 文件来发现插件。**无需手动注册**，只需确保文件存在且类名正确。

### 1.3 凭证提取

```python
async def _extract_credentials(self) -> dict:
    return {
        "access_token": self.settings.access_token,
        # 如果平台需要 machine_id:
        "machine_id": self.settings.machine_id,
    }
```

---

## Step 2: 创建数据库 PlatformConfig 记录

通过 SQL 或 API 创建平台配置：

```sql
INSERT INTO platform_configs (
    platform_key,
    name,
    captcha_type,
    upgrade_strategy,
    mail_sender,
    mail_keyword,
    promo_code,
    rpa_script_path,
    pool_min_size,
    pool_max_size,
    pool_batch_size,
    pool_interval_seconds,
    pool_enabled
) VALUES (
    'newplatform',
    'New Platform',
    'turnstile',
    'optional',
    'noreply@newplatform.com',
    'verification code',
    NULL,
    'newplatform_bot.py',
    3,
    20,
    2,
    1800,
    true
);
```

### 关键字段说明

| 字段 | 说明 |
|------|------|
| `platform_key` | 全局唯一标识，用于路由和关联 |
| `upgrade_strategy` | `none` / `optional` / `require_card` |
| `captcha_type` | `none` / `turnstile` / `recaptcha` / `hcaptcha` |
| `mail_sender` | 平台发送验证码的邮箱域名 |
| `mail_keyword` | 邮件正文中验证码的特征关键词 |
| `pool_min_size` | 低于此值触发自动补号 |
| `pool_batch_size` | 每次补号数量 |

---

## Step 3: 创建数据库账号池表（可选，API Proxy 场景需要）

如果需要 API 转发，在 `master/models/` 下创建账号池模型：

```python
# master/models/newplatform_account_pool.py
from sqlalchemy import Column, Integer, String, DateTime, Numeric, Boolean
from master.models.base import Base

class NewPlatformAccountPool(Base):
    __tablename__ = "newplatform_account_pools"

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, unique=True, nullable=False)
    health_score = Column(Integer, default=100)
    consecutive_failures = Column(Integer, default=0)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default="now()")
```

执行迁移：

```bash
alembic revision --autogenerate -m "add newplatform_account_pool"
alembic upgrade head
```

---

## Step 4: 创建 PoolManager（可选，API Proxy 场景需要）

在 `master/services/` 下创建账号池调度器：

```python
# master/services/newplatform_pool_manager.py
class NewPlatformPoolManager:
    def __init__(self, session, redis_client):
        self.session = session
        self.redis = redis_client

    async def select_account(self) -> dict | None:
        # 1. 查询健康账号（健康分 > 0，失败次数 < 阈值）
        # 2. 实现选号策略（推荐：健康分降序 + LRU）
        # 3. 获取 Redis 分布式锁
        # 4. 返回账号凭证
        ...

    async def mark_success(self, account_id: int) -> None:
        # 健康分 +5，重置失败计数
        ...

    async def mark_failed(self, account_id: int, error_type: str) -> None:
        # 健康分 -15，失败计数 +1
        # 超过阈值（5次）标记为 BANNED
        ...

    async def get_pool_stats(self) -> dict:
        return {"total": 0, "healthy": 0, "banned": 0, "avg_health_score": 0.0}
```

参考实现：
- Cursor: `master/services/cursor_pool_manager.py`
- Windsurf: `master/services/windsurf_pool_manager.py`

---

## Step 5: 实现协议客户端（如需要 API Proxy）

如果目标平台有私有协议（如 Cursor CCS），需要移植协议层：

### 5.1 创建协议目录

```
master/protocol/newplatform/
    schema.py          # Protobuf 字段常量 + TypedDict
    encoder.py         # Varint 编码
    decoder.py         # Varint 解码
    stream_parser.py   # 流式帧解析
    translator.py      # OpenAI ↔ NewPlatform 消息转换
    executor.py        # HTTP/2 请求执行器（如果需要）
    client.py          # API 客户端
```

### 5.2 协议移植参考

对于私有协议（如 CCS），参考 `master/protocol/cursor/` 下的实现：

1. **Schema**: 从官方 SDK/抓包中提取 Protobuf 字段编号，定义 `TypedDict`
2. **Encoder/Decoder**: 实现 Varint 编解码和帧封装
3. **Translator**: OpenAI 请求格式 → 平台请求格式，平台响应格式 → OpenAI SSE
4. **Executor**: HTTP/2 请求执行，流式 SSE 输出

### 5.3 Windsurf 公开 API 参考

对于 Windsurf 这类公开 REST API，参考 `master/protocol/windsurf/`：

1. **Client**: 直接用 `httpx.AsyncClient` 调用官方 API
2. **Translator**: OpenAI ↔ 平台消息格式转换
3. **无需协议移植**，直接对接官方端点

---

## Step 6: 创建 API 路由（可选，API Proxy 场景需要）

### 6.1 创建路由文件

```python
# master/api/routes/newplatform_proxy.py
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from master.api.dependencies import get_db, verify_api_key

router = APIRouter()

@router.post("/v1/chat/completions")
async def chat_completions(request: Request, api_key: str = Depends(verify_api_key)):
    # 1. 验证配额（QuotaMiddleware 已拦截 /v1/* 请求）
    # 2. 从 body 提取 messages / model / stream
    # 3. 调用 PoolManager 选号
    # 4. 调用 Client 执行请求
    # 5. 返回流式/非流式响应
    ...

@router.get("/v1/models")
async def list_models(api_key: str = Depends(verify_api_key)):
    return {
        "data": [
            {"id": "claude-3-5-sonnet-20241022", "object": "model"},
        ]
    }
```

### 6.2 注册路由

在 `master/main.py` 中挂载路由：

```python
from master.api.routes.newplatform_proxy import router as newplatform_proxy_router

app.include_router(newplatform_proxy_router, prefix="/v1", tags=["NewPlatform Proxy"])
```

---

## Step 7: 添加 IDE 插件劫持支持（可选）

如需支持 IDE 插件路由劫持（Phase 8），参考 `master/api/ide_plugin_proxy.py`：

```python
# Route A: IDE → NewPlatform 云端
@router.post("/v1/ide/chat/completions?target=newplatform")
async def ide_proxy_newplatform(request: Request):
    # 接收插件转发请求，替换凭证，转发到 NewPlatform
    ...
```

---

## Step 8: 启动并验证

### 8.1 启动 Master

```bash
python -m master.main
```

### 8.2 创建注册任务

```bash
curl -X POST http://localhost:8000/api/v1/tasks \
  -H "X-Api-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{"platform": "newplatform", "quantity": 1}'
```

### 8.3 验证 API 转发（如已实现）

```bash
curl -X POST http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer your-api-key" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "claude-3-5-sonnet-20241022",
    "messages": [{"role": "user", "content": "Hello"}],
    "stream": false
  }'
```

---

## 快速检查清单

- [ ] `worker/bot/plugins/{platform}_bot.py` 已创建
- [ ] `platform_configs` 表有对应记录
- [ ] Worker 容器能成功启动并执行注册流程
- [ ] 凭证正确写入 `accounts` 表
- [ ] 凭证正确写入 `{platform}_account_pools` 表（API Proxy 场景）
- [ ] API 路由正确挂载并返回 OpenAI 兼容响应（API Proxy 场景）
- [ ] `/health` 端点包含新平台统计

---

## 扩展阅读

- 完整开发计划：[docs/execution_plan.md](../execution_plan.md)
- CCS 协议移植参考：[master/protocol/cursor/](../master/protocol/cursor/)
- Windsurf API 逆向文档：[docs/windsurf_api_discovery.md](../docs/windsurf_api_discovery.md)
