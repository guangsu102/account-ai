# Cursor Account System — 双平台 AI 账号池运营中台

高并发、抗风控的 **Cursor + Windsurf 双平台**账号自动化注册与账号池管理系统。

## 核心能力

- **双平台支持**：Cursor + Windsurf (Codeium) 账号管理
- **自动化注册**：Playwright RPA 流程，包含邮箱验证、信用卡绑定、权益升级
- **账号池管理**：Checkout/Checkin API 供渠道服务按需借用账号凭证
- **会话亲和性**：同一用户尽量路由到同一账号，保证对话上下文稳定
- **账号健康治理**：健康分、限速、封禁、额度耗尽与 Token 过期状态追踪
- **自动补号**：池大小低于阈值时自动触发 RPA 注册任务
- **防风控**：拟人化操作、请求拦截、代理绑定、Card BIN 熔断器
- **契约治理**：路由快照与自动更新脚本，保障前后端 API 一致性

**架构边界**：OpenAI 兼容接口、客户 API Key、客户配额、客户用量统计由 **New-API** 负责；协议转发由渠道服务负责。本系统只管理账号凭证、账号池健康、任务生产和内部 checkout/checkin。

## 系统架构

```
用户 / OpenAI SDK / IDE 插件
        │
        ▼
New-API（客户 Key、配额、计费、OpenAI 兼容入口）
        │
        ▼
渠道服务（Cursor / Windsurf 协议转发，零凭据持有）
        │ checkout / checkin
        ▼
账号池服务（本项目：账号凭据、健康分、租约、补号、资产）
        │
        ├── PostgreSQL（账号、资产、任务、池状态）
        ├── Redis（队列、租约、缓存、调度状态）
        └── RPA Worker（Docker + Playwright 自动注册）
```

## 目录结构

```
cursor-account/
├── master/
│   ├── api/
│   │   ├── tasks.py                 # 任务管理
│   │   ├── accounts.py              # 成品账号查询/交付
│   │   ├── pool.py                  # 账号池列表与统计
│   │   ├── pool_checkout.py         # 内部账号借出/归还
│   │   ├── pool_config.py           # 池配置 CRUD
│   │   ├── cards.py                 # 信用卡资产
│   │   ├── email_assets.py          # 邮箱资产
│   │   ├── callback.py              # Worker 回调接口
│   │   ├── admin.py                 # 账号池监控
│   │   ├── monitor.py               # 队列与调度器监控
│   │   ├── platforms.py             # 平台查询/配置
│   │   └── dependencies.py          # 内部 API 鉴权、DB、Redis 依赖
│   ├── core/                        # 配置、数据库、Redis、Docker、日志
│   ├── models/                      # 账号、资产、任务、池、平台配置等 ORM
│   ├── services/                    # 池管理、补号、Token 刷新、队列、熔断等服务
│   └── alembic/                     # 数据库迁移
├── worker/                          # Playwright RPA Worker
├── frontend/                        # React 管理控制台
├── tests/                           # 单元与集成测试
├── docs/                            # V2 架构和平台调研文档
└── docker-compose.yml
```

## 快速开始

```bash
cp .env.example .env
# 编辑 .env，至少配置 API_KEY 和 ENCRYPTION_KEY

python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
docker-compose up -d
curl http://localhost:8000/health
```

手动启动：

```bash
docker-compose up -d postgres redis
pip install -r requirements.txt
python -m master.scripts.init_db
python -m master.main
```

API 文档：

- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

## API 端点

### 运行状态

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/health` | 健康检查，含双平台账号池统计 |

### 任务与队列

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/tasks` | 创建注册任务 |
| GET | `/api/v1/tasks` | 查询任务列表 |
| GET | `/api/v1/tasks/{task_id}` | 查询单个任务 |
| PATCH | `/api/v1/tasks/{task_id}` | 更新任务状态 |
| POST | `/api/v1/tasks/{task_id}/retry` | 重试任务 |
| GET | `/api/v1/tasks/queue/stats` | 任务队列统计 |

### 账号与平台

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/v1/accounts/available` | 查询可用账号 |
| POST | `/api/v1/accounts/deliver` | 交付账号 |
| GET | `/api/v1/accounts` | 账号列表 |
| GET | `/api/v1/accounts/{id}` | 账号详情 |
| POST | `/api/v1/accounts/{id}/disable` | 禁用账号 |
| POST | `/api/v1/accounts/{id}/enable` | 启用账号 |
| GET | `/api/v1/platforms` | 平台列表 |
| GET | `/api/v1/platforms/{platform_key}` | 平台详情 |
| PATCH | `/api/v1/platforms/{platform_key}` | 更新平台配置 |

### 账号池

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/v1/pools/cursor` | Cursor 账号池列表 |
| GET | `/api/v1/pools/cursor/stats` | Cursor 池统计 |
| POST | `/api/v1/pools/cursor/{id}/refresh` | 刷新 Cursor 池账号 |
| GET | `/api/v1/pools/windsurf` | Windsurf 账号池列表 |
| GET | `/api/v1/pools/windsurf/stats` | Windsurf 池统计 |
| GET | `/api/v1/pool-config` | 池配置查询 |
| PUT | `/api/v1/pool-config/{platform_id}` | 更新池配置 |
| POST | `/api/v1/pool-config/{platform_id}/trigger` | 手动触发补号 |
| GET | `/api/v1/pool-config/{platform_id}/replenish/history` | 补号历史 |

### 资产管理

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/v1/cards` | 信用卡列表 |
| POST | `/api/v1/cards` | 导入信用卡 |
| GET | `/api/v1/cards/{card_id}` | 信用卡详情 |
| POST | `/api/v1/cards/{card_id}/disable` | 禁用信用卡 |
| POST | `/api/v1/cards/{card_id}/enable` | 启用信用卡 |
| GET | `/api/v1/email-assets` | 邮箱资产列表 |
| POST | `/api/v1/email-assets` | 新增邮箱资产 |
| GET | `/api/v1/email-assets/{email_id}` | 邮箱资产详情 |
| POST | `/api/v1/email-assets/{email_id}/test` | 测试 IMAP 连接 |
| POST | `/api/v1/email-assets/{email_id}/disable` | 禁用邮箱资产 |
| POST | `/api/v1/email-assets/{email_id}/enable` | 启用邮箱资产 |

### 监控

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/v1/admin/pool-health-trend` | 账号池健康趋势 |
| GET | `/api/v1/card-breaker/status` | Card BIN 熔断状态 |
| POST | `/api/v1/card-breaker/reset` | 重置 BIN 熔断 |
| GET | `/api/v1/monitor/schedulers` | Token 刷新、僵尸清理调度器状态 |

### 内部接口

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/internal/pool/checkout` | 渠道服务借出账号凭证 |
| POST | `/internal/pool/checkin` | 渠道服务归还账号并上报结果 |
| GET | `/internal/pool/stats` | 内部池统计 |
| POST | `/internal/task/{task_id}/callback` | Worker 注册结果回调 |
| GET | `/internal/task/{task_id}/progress` | Worker 任务进度 |

## 前端模块

| 模块 | 主要职责 |
|------|----------|
| `frontend/src/api/task.ts` | 任务列表、重试、进度、补号触发 |
| `frontend/src/api/account.ts` | 成品账号列表、交付、启停 |
| `frontend/src/api/asset.ts` | 信用卡与邮箱资产 |
| `frontend/src/api/pool.ts` | 池统计、池列表、池配置 |
| `frontend/src/api/monitor.ts` | 队列、调度器、熔断状态 |
| `frontend/src/api/dashboard.ts` | 首页账号池聚合数据 |

## 认证说明

`API_KEY` 是账号池服务的内部管理密钥，用于保护 Master API、Worker 回调和渠道服务调用。它不是客户调用模型时使用的 API Key。客户 API Key、配额和用量统计在 New-API 中配置和查看。

## 双平台技术路线

| 平台 | 协议类型 | 凭证 | Token 刷新 |
|------|----------|------|-----------|
| Cursor | CCS 私有 ConnectRPC+Protobuf | `access_token` + `machine_id` | 24h 过期，需 Worker 重新登录 |
| Windsurf | Codeium/gRPC/REST 相关接口 | `access_token` | 无固定过期 |

## 文档

- [V2 产品需求](docs/product_requirements_v2.md)
- [V2 技术架构](docs/architecture_v2.md)
- [文档索引](docs/README.md)
- [任务状态机](docs/task_status_machine_guide.md)

## License

MIT
