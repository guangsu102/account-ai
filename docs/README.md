# 项目文档索引 (V2.0)

> **架构版本**：V2.0 - 账号池中间层架构  
> **更新时间**：2026-06-02  
> **重大变更**：从自建 Proxy 层升级为 New-API + 渠道服务 + 账号池 三层架构

---

## 一、核心文档（V2.0 新架构）

| 文档 | 说明 | 受众 |
|------|------|------|
| [product_requirements_v2.md](./product_requirements_v2.md) | **V2.0 产品需求文档** | 产品/开发 |
| [architecture_v2.md](./architecture_v2.md) | **V2.0 技术架构文档** | 开发/运维 |
| [task_status_machine_guide.md](./task_status_machine_guide.md) | 任务状态机 | 开发/运维 |

---

## 二、V2.0 架构核心要点

### 2.1 三层架构

```
用户 → New-API → 渠道服务 → 账号池服务 → PostgreSQL/Redis
                              ↑
                          RPA Worker
```

### 2.2 关键变更

| 模块 | 旧架构 | 新架构 (V2.0) |
|------|--------|---------------|
| 对外代理 | 自建 `/v1/*` | **New-API 负责** |
| API Key 管理 | 自建 | **New-API 负责** |
| 协议转发 | 内置 CCS/gRPC | **渠道服务负责** |
| 账号凭据 | 渠道持有 | **零持有，动态 checkout** |
| 平台扩展 | 硬编码 | **插件化，零侵入** |
| 账号池管理 | 已有 | **保留并增强** |
| RPA 注册 | 已有 | **保留并增强** |

### 2.3 核心 API

| 接口 | 用途 |
|------|------|
| `POST /internal/pool/checkout` | 渠道服务借出账号 |
| `POST /internal/pool/checkin` | 渠道服务归还账号 |
| `GET /internal/pool/stats` | 池状态查询 |
| `POST /internal/task/{id}/callback` | Worker 注册回调 |

---

## 三、多平台扩展

### 3.1 已支持平台

| 平台 | 协议类型 | 状态 |
|------|---------|------|
| Cursor | CCS (Protobuf) | ✅ 一期支持 |
| Windsurf | gRPC/Protobuf | ✅ 一期支持 |

### 3.2 待扩展平台

| 平台 | 协议类型 | 计划 |
|------|---------|------|
| Kimi | REST | 二期 |
| Claude | REST | 二期 |
| GPT | REST | 二期 |
| Gemini | REST | 三期 |

### 3.3 新平台接入步骤

1. 在 `platform_configs` 表插入配置
2. 创建平台账号池表（如 `kimi_account_pools`）
3. 实现 `BasePlatformBot` 子类（注册逻辑）
4. 实现 `BasePoolManager` 子类（账号管理）
5. 实现 `BaseProtocolHandler` 子类（协议转发，在渠道服务侧）
6. 注册到工厂 (`PLATFORM_BOTS` / `POOL_MANAGERS`)
7. 配置 New-API 渠道

详见 [architecture_v2.md](./architecture_v2.md) 的多平台插件化设计章节。

---

## 四、实施路径

### Phase 1：账号池 Checkout/Checkin API（1-2天）
- 新增 `master/api/pool_checkout.py`
- 新增 `master/models/account_lease.py`
- 实现租约管理

### Phase 2：账号模型补充（0.5天）
- 新增 `registration_proxy_endpoint` 字段
- 修改 Worker 回调写入指纹信息

### Phase 3：清理旧模块（已执行）
- 删除自建客户 API Key 管理
- 删除自建配额计划和调用用量统计
- 删除 QuotaMiddleware / 配额重置调度器
- 客户 Key、配额和用量统一交给 New-API

### Phase 4：渠道服务改造（2-3天）
- Cursor 渠道服务接入 checkout API
- Windsurf 渠道服务接入 checkout API

### Phase 5：New-API 配置（0.5天）
- 部署 New-API
- 配置渠道指向渠道服务

### Phase 6：Worker 回调完善（0.5天）
- 上报代理信息
- 上报指纹信息

**总工期：5.5-7.5天**

---

## 五、历史文档（V1.0，已废弃）

以下文档对应旧架构（自建 Proxy 层），仅供参考，**不再维护**：

| 文档 | 状态 |
|------|------|
| [product_requirements.md](./product_requirements.md) | ⚠️ 已废弃 |
| [phase3_design.md](./phase3_design.md) | ⚠️ 已废弃 |
| [scaling_architecture.md](./scaling_architecture.md) | ⚠️ 已废弃 |
| [SYSTEM_ISSUES_AND_ACTION_PLAN.md](./SYSTEM_ISSUES_AND_ACTION_PLAN.md) | ⚠️ 已废弃 |
| [ARCHITECTURE_RISK_ACTION_PLAN.md](./ARCHITECTURE_RISK_ACTION_PLAN.md) | ⚠️ 已废弃 |
| [execution_plan.md](./execution_plan.md) | ⚠️ 已废弃 |
| `ui_development_plan.md` | ⚠️ 已废弃（当前仓库未保留） |

---

## 六、保留的文档（仍有价值）

| 文档 | 说明 |
|------|------|
| [platform_integration_guide.md](./platform_integration_guide.md) | 平台集成指南（参考） |
| [task_status_machine_guide.md](./task_status_machine_guide.md) | 任务状态机（保留） |
| [deployment_guide.md](./deployment_guide.md) | 部署指南（需更新） |
| [migrations.md](./migrations.md) | 数据库迁移（保留） |
| [windsurf_api_discovery.md](./windsurf_api_discovery.md) | Windsurf API 调研 |
| [windsurf_cdp_capture.md](./windsurf_cdp_capture.md) | Windsurf 抓包记录 |

---

## 七、抓包/逆向资料

详见 [docs/capture/](./capture/) 目录：
- `windsurf_protocol_analysis.md` - Windsurf 协议分析
- `WINDSURF_API_SPEC.md` - Windsurf API 规范
- `CAPTURE_RESEARCH.md` - 抓包研究记录

---

## 八、快速开始

### 8.1 阅读顺序（新人）

1. [product_requirements_v2.md](./product_requirements_v2.md) - 了解产品定位
2. [architecture_v2.md](./architecture_v2.md) - 理解技术架构
3. [task_status_machine_guide.md](./task_status_machine_guide.md) - 理解任务状态流转

### 8.2 阅读顺序（实施者）

1. [architecture_v2.md](./architecture_v2.md) - 技术细节
2. [deployment_guide.md](./deployment_guide.md) - 部署参考
3. [migrations.md](./migrations.md) - 数据库迁移约定

---

## 九、变更日志

### V2.0 (2026-05-28)
- ✨ 引入账号池中间层架构
- ✨ 支持多平台动态扩展（插件化）
- ✨ 引入 New-API 替代自建对外代理
- ✨ 引入 checkout/checkin 机制
- ✨ 引入租约管理（Redis TTL）
- ✨ 支持代理指纹绑定
- 🗑️ 移除自建 API Key 管理
- 🗑️ 移除 QuotaMiddleware
- 🗑️ 移除自建 Proxy 层

### V2.1 (2026-06-02)
- 🗑️ 移除旧客户 API Key / 配额计划 / 用量统计运行模块
- 🗑️ 移除 QuotaMiddleware 和配额重置调度器
- ✨ 管理控制台聚焦账号池、资产、任务、监控
- ✨ 新增迁移清理旧 API Key / quota 残表

### V1.0 (历史)
- 自建 Proxy 层 + API Key 管理
- Cursor + Windsurf 双平台支持
- RPA 自动注册
- 账号池基础管理
