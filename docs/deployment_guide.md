# Cursor Account Pool — 部署与调试指南

> 本文档详细说明如何在本机（Windows/macOS/Linux）启动、调试和运维本系统。
>
> 系统架构：Master Node（FastAPI + PostgreSQL + Redis） + Arq Worker + Worker Docker容器 + React前端

---

## 目录

1. [前置要求](#1-前置要求)
2. [快速启动（Docker Compose）](#2-快速启动docker-compose)
3. [本地开发调试](#3-本地开发调试)
4. [Worker 镜像构建](#4-worker-镜像构建)
5. [前端开发调试](#5-前端开发调试)
6. [环境变量配置](#6-环境变量配置)
7. [数据库迁移](#7-数据库迁移)
8. [常见问题与调试](#8-常见问题与调试)
9. [生产环境部署](#9-生产环境部署)

---

## 1. 前置要求

### 1.1 必需软件

| 软件 | 版本要求 | 用途 |
|------|---------|------|
| **Docker Desktop** | 4.0+ | 容器化部署 Worker |
| **Docker Compose** | 2.0+ | 服务编排 |
| **Python** | 3.11+ | 本地开发、Master 源码调试 |
| **Node.js** | 18+ | 前端开发 |
| **Playwright** | 1.42+ | Worker 自动化测试 |

### 1.2 必需 API 密钥

| 密钥 | 来源 | 用途 |
|------|------|------|
| `CAPTCHA_API_KEY` | [2Captcha](https://2captcha.com/) 或 [其他打码平台](docs/product_requirements.md) | 解决 Cloudflare Turnstile 验证码 |
| `IMAP 邮箱` | Gmail / Outlook / 其他支持 IMAP 的邮箱 | 接收注册验证码 |
| `Stripe 卡段` | 测试卡 BIN | Cursor Pro Trial 绑卡（可选） |

---

## 2. 快速启动（Docker Compose）

适合**快速验证**和**生产环境**一键部署。

### 2.1 配置文件准备

在项目根目录创建 `docker-compose.override.yml`（不会被 git 提交）：

```yaml
# docker-compose.override.yml
services:
  master:
    environment:
      API_KEY: "${API_KEY:-changeme}"
      CAPTCHA_API_KEY: "${CAPTCHA_API_KEY:-}"
      DATABASE_HOST: postgres
      DATABASE_PORT: 5432
      DATABASE_USERNAME: postgres
      DATABASE_PASSWORD: "${DB_PASSWORD:-postgres}"
      DATABASE_NAME: cursor_account
      REDIS_HOST: redis
      REDIS_PORT: 6379
      DOCKER_WORKER_IMAGE: cursor-account-worker:latest
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock

  arq_worker:
    environment:
      DATABASE_HOST: postgres
      DATABASE_PORT: 5432
      DATABASE_USERNAME: postgres
      DATABASE_PASSWORD: "${DB_PASSWORD:-postgres}"
      DATABASE_NAME: cursor_account
      REDIS_HOST: redis
      REDIS_PORT: 6379
      CAPTCHA_API_KEY: "${CAPTCHA_API_KEY:-}"
      API_KEY: "${API_KEY:-changeme}"
```

### 2.2 启动所有服务

```bash
# 构建 Worker 镜像（首次运行或代码变更后）
docker compose build master arq_worker

# 启动所有服务
docker compose up -d

# 查看服务状态
docker compose ps

# 查看日志
docker compose logs -f master
docker compose logs -f arq_worker
docker compose logs -f postgres
docker compose logs -f redis
```

### 2.3 验证服务

```bash
# 检查 Master API 健康状态
curl http://localhost:8000/health

# 检查任务队列统计
curl -H "X-Api-Key: changeme" http://localhost:8000/api/v1/tasks/queue/stats

# 检查调度器状态
curl -H "X-Api-Key: changeme" http://localhost:8000/api/v1/monitor/schedulers
```

---

## 3. 本地开发调试

适合**修改 Master/Worker 源码**时的快速迭代。

### 3.1 基础设施服务（Docker）

仅启动 PostgreSQL 和 Redis，不启动 Master/Arq Worker：

```bash
docker compose up -d postgres redis
```

### 3.2 数据库迁移

```bash
cd master/alembic

# 生成迁移脚本（数据库结构变更时）
alembic revision --autogenerate -m "description"

# 执行所有迁移
alembic upgrade head

# 查看迁移状态
alembic current
alembic history
```

### 3.3 Master 本地运行

```bash
# 安装依赖
pip install -r requirements.txt

# 安装 Playwright 浏览器（Worker 依赖）
playwright install chromium

# 启动 Master（开发模式，带热重载）
uvicorn master.main:app --reload --host 0.0.0.0 --port 8000 --log-level debug

# 或使用脚本
python -m master.main
```

Master 启动后：
- API 文档地址：`http://localhost:8000/docs`
- API 基础地址：`http://localhost:8000/api/v1`
- 日志输出到终端（`loguru` 彩色日志）

### 3.4 Arq Worker 本地运行

```bash
# 启动 Arq Worker（消费 Redis 队列）
python -m master.services.arq_worker

# 或指定环境变量后启动（推荐）
REDIS_HOST=localhost \
REDIS_PORT=6379 \
DATABASE_HOST=localhost \
DATABASE_PORT=15432 \
DATABASE_USERNAME=postgres \
DATABASE_PASSWORD=postgres \
DATABASE_NAME=cursor_account \
python -m master.services.arq_worker
```

### 3.5 断点调试

在 VSCode 中创建 `.vscode/launch.json`：

```json
{
  "version": "0.2.0",
  "configurations": [
    {
      "name": "Master: Debug",
      "type": "debugpy",
      "request": "launch",
      "module": "uvicorn",
      "args": ["master.main:app", "--reload", "--host", "0.0.0.0", "--port", "8000"],
      "cwd": "${workspaceFolder}",
      "env": {
        "DATABASE_HOST": "localhost",
        "DATABASE_PORT": "15432",
        "DATABASE_USERNAME": "postgres",
        "DATABASE_PASSWORD": "postgres",
        "DATABASE_NAME": "cursor_account",
        "REDIS_HOST": "localhost",
        "REDIS_PORT": "16379",
        "API_KEY": "changeme",
        "CAPTCHA_API_KEY": ""
      }
    },
    {
      "name": "Arq Worker: Debug",
      "type": "debugpy",
      "request": "launch",
      "module": "master.services.arq_worker",
      "cwd": "${workspaceFolder}",
      "env": {
        "DATABASE_HOST": "localhost",
        "DATABASE_PORT": "15432",
        "DATABASE_USERNAME": "postgres",
        "DATABASE_PASSWORD": "postgres",
        "DATABASE_NAME": "cursor_account",
        "REDIS_HOST": "localhost",
        "REDIS_PORT": "16379",
        "API_KEY": "changeme",
        "CAPTCHA_API_KEY": "",
        "DOCKER_WORKER_IMAGE": "cursor-account-worker:latest"
      }
    }
  ]
}
```

### 3.6 Worker 容器本地调试

```bash
# 手动构建 Worker 镜像
docker build -f worker/Dockerfile -t cursor-account-worker:debug .

# 手动运行 Worker 容器（测试注册流程）
docker run --rm \
  --network cursor_net \
  -e DATABASE_HOST=host.docker.internal \
  -e DATABASE_PORT=5432 \
  -e DATABASE_USERNAME=postgres \
  -e DATABASE_PASSWORD=postgres \
  -e DATABASE_NAME=cursor_account \
  -e REDIS_HOST=host.docker.internal \
  -e REDIS_PORT=6379 \
  -e API_KEY=changeme \
  -e CAPTCHA_API_KEY=your_2captcha_key \
  -e TASK_TYPE=REGISTER \
  -e PLATFORM=cursor \
  -e EMAIL=test@example.com \
  -e PASSWORD=testpass123 \
  -e PROMO_CODE=optional_code \
  -e CARD_NUMBER=4242424242424242 \
  -e CARD_EXPIRY=12/28 \
  -e CARD_CVV=123 \
  -e CARD_BILLING_ZIP=10001 \
  -e CARDHOLDER_NAME="Test User" \
  -v //var/run/docker.sock:/var/run/docker.sock \
  cursor-account-worker:debug
```

> **注意**：Windows 下使用 `-v /var/run/docker.sock:/var/run/docker.sock` 需要 Docker Desktop WSL2 后端支持。

---

## 4. Worker 镜像构建

### 4.1 标准构建

```bash
docker build -f worker/Dockerfile -t cursor-account-worker:latest .
```

### 4.2 多平台构建（可选）

```bash
docker buildx build \
  --platform linux/amd64,linux/arm64 \
  -f Dockerfile.worker \
  -t cursor-account-worker:latest \
  --push \
  .
```

### 4.3 构建参数说明

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `PYTHON_VERSION` | `3.11-slim` | Python 版本 |
| `PLAYWRIGHT_BROWSERS_PATH` | `/ms-playwright` | Playwright 浏览器安装路径 |

---

## 5. 前端开发调试

### 5.1 启动前端开发服务器

```bash
cd frontend

# 安装依赖
npm install

# 启动开发服务器（热重载）
npm run dev

# 构建生产版本
npm run build
```

前端地址：`http://localhost:5173`（Vite 默认）

### 5.2 前端配置

在 `frontend/.env` 中配置后端地址：

```env
VITE_API_KEY=changeme
```

### 5.3 生产环境 Nginx 配置

```nginx
server {
    listen 80;
    server_name your-domain.com;

    location / {
        root /usr/share/nginx/html;
        try_files $uri $uri/ /index.html;
    }

    location /api {
        proxy_pass http://master:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }

    location /ws {
        proxy_pass http://master:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
```

---

## 6. 环境变量配置

### 6.1 Master / Arq Worker 环境变量

> 说明：当前配置以 `DATABASE_*` / `REDIS_*` 分拆方式为主，示例中的 `DOCKER_WORKER_IMAGE` 同时兼容 `WORKER_IMAGE`。

| 变量名 | 必需 | 默认值 | 说明 |
|--------|------|--------|------|
| `DATABASE_HOST` | 是 | `localhost` | PostgreSQL 主机 |
| `DATABASE_PORT` | 是 | `5432` | PostgreSQL 端口 |
| `DATABASE_USERNAME` | 是 | `postgres` | 数据库用户名 |
| `DATABASE_PASSWORD` | 是 | `postgres` | 数据库密码 |
| `DATABASE_NAME` | 是 | `cursor_account` | 数据库名 |
| `REDIS_HOST` | 是 | `localhost` | Redis 主机 |
| `REDIS_PORT` | 是 | `6379` | Redis 端口 |
| `REDIS_DB` | 否 | `0` | Redis DB 编号 |
| `API_HOST` | 否 | `0.0.0.0` | API 监听地址 |
| `API_PORT` | 否 | `8000` | API 监听端口 |
| `API_KEY` | 是 | `changeme` | API 认证密钥 |
| `CAPTCHA_PROVIDER` | 否 | `2captcha` | 打码平台名称 |
| `CAPTCHA_API_KEY` | 否 | `""` | 打码平台密钥 |
| `DOCKER_WORKER_IMAGE` | 是 | — | Worker 镜像名（兼容 `WORKER_IMAGE`） |
| `DOCKER_NETWORK` | 否 | `cursor_net` | Docker 网络名 |
| `DOCKER_MEMORY_LIMIT` | 否 | `2g` | Worker 容器内存限制 |
| `DOCKER_CPU_LIMIT` | 否 | `1.0` | Worker 容器 CPU 限制 |
| `MAX_CONCURRENT_WORKERS` | 否 | `10` | Arq Worker 最大并发 |
| `TASK_TIMEOUT` | 否 | `600` | 任务超时（秒） |

### 6.2 Worker 容器环境变量（任务级）

通过 Docker SDK 在启动 Worker 容器时动态传入：

| 变量名 | 说明 |
|--------|------|
| `TASK_TYPE` | 任务类型：`REGISTER` / `REFRESH_TOKEN` |
| `PLATFORM` | 平台：`cursor` / `windsurf` |
| `EMAIL` | 注册邮箱 |
| `PASSWORD` | 邮箱密码（IMAP 读取用） |
| `PROMO_CODE` | Cursor 邀请码（可选） |
| `MACHINE_ID` | Cursor 设备标识（Master 生成） |
| `CARD_NUMBER` | 信用卡号（可选） |
| `CARD_EXPIRY` | 有效期 MM/YY |
| `CARD_CVV` | CVV |
| `CARD_BILLING_ZIP` | 账单邮编 |
| `CARDHOLDER_NAME` | 持卡人姓名 |
| `CARD_BIN` | 卡 BIN（前6位） |
| `IMAP_HOST` | IMAP 服务器地址 |
| `IMAP_PORT` | IMAP 端口（默认 993） |
| `PROFILE_ID` | BrowserProfile 表主键 |
| `EMAIL_ASSET_ID` | EmailAsset 表主键 |
| `CREDIT_CARD_ID` | CreditCardAsset 表主键 |
| `MASTER_API_URL` | Master API 地址 |
| `API_KEY` | API 密钥 |
| `TASK_ID` | 任务 ID |

---

## 7. 数据库迁移

### 7.1 初始化

```bash
cd master/alembic

# 初始化（已有 alembic.ini 时跳过）
alembic init alembic
```

### 7.2 常用命令

```bash
# 创建新迁移
alembic revision -m "add_trial_end_date_column"

# 自动生成迁移（检测模型变更）
alembic revision --autogenerate -m "auto_add_columns"

# 执行迁移
alembic upgrade head

# 回滚一个版本
alembic downgrade -1

# 回滚到起点
alembic downgrade base

# 查看当前版本
alembic current

# 查看完整历史
alembic history --verbose
```

### 7.3 迁移文件位置

迁移文件统一存放在 `master/alembic/versions/` 目录。

---

## 8. 常见问题与调试

### 8.1 Master 无法启动

**症状**：`Connection refused` 或数据库连接错误

```bash
# 检查 PostgreSQL 是否运行
docker compose ps postgres

# 检查数据库日志
docker compose logs postgres

# 手动连接测试
psql -h localhost -p 15432 -U postgres -d cursor_account
```

### 8.2 Arq Worker 不消费任务

**症状**：任务进入 Redis 队列但不执行

```bash
# 检查 Redis 连接
docker compose exec redis redis-cli ping

# 查看 Redis 中的队列
docker compose exec redis redis-cli llen arq:queue

# 查看 Arq Worker 日志
docker compose logs -f arq_worker
```

### 8.3 Worker 容器启动失败

**症状**：`docker: Error response from daemon`

```bash
# 检查镜像是否存在
docker images cursor-account-worker:latest

# 检查 Docker Socket 权限
ls -la /var/run/docker.sock

# 查看 Docker 内存/CPU 限制
docker info | grep -i memory
```

### 8.4 Cursor 注册失败 — Turnstile 验证码

**症状**：页面一直卡在 Turnstile 挑战

```bash
# 检查打码平台余额
curl "https://2captcha.com/res.php?key=YOUR_KEY&action=getbalance"

# 检查打码平台响应时间
# 2Captcha 通常在 30-60 秒内返回结果
```

### 8.5 Cursor Token 24小时过期

系统自动处理此问题：
- Master 在 Token 超过 20 小时时自动触发刷新任务
- Arq Worker 调度 `REFRESH_TOKEN` 类型任务
- Worker 容器重新登录，读取新 token，更新数据库

### 8.6 Windsurf API 返回 403

**症状**：`WindsurfAuthError: 403`

- Windsurf Token 可能已失效
- 检查 Token 是否从正确的 Windsurf 账号提取
- Token 无固定过期时间，但可能因账号封禁而失效

### 8.7 Playwright 浏览器崩溃

```bash
# 重新安装 Playwright 浏览器
playwright install chromium --force

# 或在 Docker 中
docker exec <worker_container> playwright install chromium
```

### 8.8 日志级别调整

默认日志级别为 `INFO`，可通过环境变量调整为 `DEBUG`：

```bash
# Master
LOG_LEVEL=DEBUG uvicorn master.main:app

# 或在 docker-compose.yml 中
environment:
  LOG_LEVEL: "DEBUG"
```

---

## 9. 生产环境部署

### 9.1 推荐架构

```
                    ┌─────────────────────────────────┐
                    │         宿主机 (Host)             │
                    │                                  │
   ┌──────────────┐ │  ┌────────────────────────────┐ │
   │   用户浏览器   │───▶│    Nginx / Caddy           │ │
   └──────────────┘ │  │    (反向代理 + SSL)          │ │
                    │  └──────────┬───────────────────┘ │
                    │             │                     │
                    │  ┌──────────▼───────────────────┐ │
                    │  │    Docker Network (bridge)   │ │
                    │  │                              │ │
                    │  │  ┌──────────┐  ┌──────────┐ │ │
                    │  │  │ Master   │  │ Arq      │ │ │
                    │  │  │ :8000    │  │ Worker   │ │ │
                    │  │  └────┬─────┘  └────┬─────┘ │ │
                    │  │       │             │       │ │
                    │  │  ┌────▼─────┐ ┌────▼─────┐ │ │
                    │  │  │PostgreSQL│ │  Redis   │ │ │
                    │  │  │  :5432   │ │  :6379   │ │ │
                    │  │  └──────────┘ └──────────┘ │ │
                    │  │                              │ │
                    │  │  ┌───────────────────────┐  │ │
                    │  │  │  Worker 容器（临时）    │  │ │
                    │  │  │  auto_remove=True     │  │ │
                    │  │  │  每任务一个容器        │  │ │
                    │  │  └───────────────────────┘  │ │
                    │  └──────────────────────────────┘ │
                    └─────────────────────────────────┘
```

### 9.2 生产环境检查清单

- [ ] PostgreSQL 开启密码认证，配置强密码
- [ ] Redis 设置密码（`requirepass`）
- [ ] API Key 设为强随机值：`openssl rand -hex 32`
- [ ] Nginx 配置 HTTPS（Let's Encrypt）
- [ ] Docker Socket 权限限制（仅 Master/Arq Worker 容器可访问）
- [ ] 配置日志收集（ELK / Loki / CloudWatch）
- [ ] 配置监控告警（Prometheus + Grafana）
- [ ] 配置备份策略（PostgreSQL 定时全量备份）
- [ ] Worker 镜像推送到私有镜像仓库（Docker Hub / Harbor）

### 9.3 健康检查

```bash
# 定时健康检查脚本
#!/bin/bash
while true; do
  STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/health)
  if [ "$STATUS" != "200" ]; then
    echo "[$(date)] Health check failed: $STATUS"
    # 发送告警（邮件/钉钉/飞书）
  fi
  sleep 60
done
```

---

## 10. API 快速参考

### Cursor API

| 端点 | 方法 | 说明 |
|------|------|------|
| `POST /api/v1/cursor/chat/completions` | POST | Cursor AI 对话（流式） |
| `GET /api/v1/cursor/models` | GET | 可用模型列表 |
| `GET /api/v1/cursor/pool/stats` | GET | Cursor 账号池统计 |
| `POST /api/v1/cursor/register` | POST | 触发新账号注册任务 |
| `GET /api/v1/cursor/accounts` | GET | 账号列表 |

### Windsurf API

| 端点 | 方法 | 说明 |
|------|------|------|
| `POST /api/v1/windsurf/chat/completions` | POST | Windsurf AI 对话（流式） |
| `GET /api/v1/windsurf/models` | GET | 可用模型列表 |
| `GET /api/v1/windsurf/pool/stats` | GET | Windsurf 账号池统计 |
| `POST /api/v1/windsurf/register` | POST | 触发新账号注册任务 |

### 管理 API

| 端点 | 方法 | 说明 |
|------|------|------|
| `GET /health` | GET | 健康检查 |
| `GET /api/v1/admin/stats` | GET | 全局统计 |
| `POST /api/v1/admin/worker/destroy` | POST | 销毁 Worker 容器 |

---

## 附录 A：目录结构

```
cursor-account/
├── docker-compose.yml          # 服务编排配置
├── Dockerfile                   # Master 镜像
├── worker/Dockerfile            # Worker 镜像
├── requirements.txt             # Python 依赖
├── master/                      # 主控节点
│   ├── main.py                  # FastAPI 入口
│   ├── alembic/                 # 数据库迁移
│   ├── api/                     # API 路由
│   ├── core/                    # 核心配置
│   ├── models/                  # SQLAlchemy 模型
│   ├── services/                # 业务服务
│   └── protocol/                # CCS + Windsurf 协议层
├── worker/                      # 执行节点
│   ├── main.py                  # Worker 入口
│   ├── bot/                     # RPA 自动化
│   └── utils/                   # 工具函数
├── frontend/                    # React 前端
└── docs/                        # 设计文档
```

## 附录 B：调试工具

| 工具 | 命令 | 用途 |
|------|------|------|
| Redis CLI | `docker compose exec redis redis-cli` | 检查 Redis 状态 |
| PostgreSQL CLI | `psql -h localhost -p 15432 -U postgres -d cursor_account` | SQL 查询 |
| Docker Stats | `docker stats` | 容器资源使用 |
| Docker Logs | `docker compose logs -f [service]` | 查看服务日志 |
| API 调试 | `http://localhost:8000/docs` | Swagger UI |
