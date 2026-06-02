# Cursor Account Pool UI

现代化管理控制台，基于 React + TypeScript + TailwindCSS 构建。

## 技术栈

| 技术 | 版本 | 用途 |
|------|------|------|
| React | 18.x | UI 框架 |
| Vite | 6.x | 构建工具 |
| TypeScript | 5.x | 类型安全 |
| TailwindCSS | 3.4 | 原子化 CSS |
| shadcn/ui | - | 组件库 (基于 Radix) |
| Tremor | 3.x | 仪表盘专用图表 |
| TanStack Query | 5.x | 异步数据获取 |
| Zustand | 5.x | 全局状态管理 |
| React Router | 7.x | 页面路由 |
| Recharts | 2.x | 图表库 |
| Sonner | 1.x | 通知提示 |

## 快速开始

### 安装依赖

```bash
cd frontend
npm install
```

### 开发模式

```bash
npm run dev
# 访问 http://localhost:5173
```

前端会自动代理 `/api`, `/v1`, `/internal` 请求到 `http://localhost:8000`（后端 Master 服务）。

### 构建生产版本

```bash
npm run build
npm run preview
```

## 项目结构

```
frontend/
├── src/
│   ├── api/           # API 调用层（对应后端路由）
│   ├── components/
│   │   ├── layout/   # Sidebar, Header, AppLayout
│   │   └── ui/        # 通用 UI 组件 (StatCard, DataTable, HealthBar...)
│   ├── lib/           # 工具函数 (utils, api client)
│   ├── pages/        # 页面组件
│   ├── stores/        # Zustand 全局状态
│   └── types/         # TypeScript 类型定义
├── public/
├── tailwind.config.js # Tailwind + Tremor 主题配置
└── vite.config.ts     # Vite 配置（含 API 代理）
```

## 页面路由

| 路径 | 页面 | 描述 |
|------|------|------|
| `/dashboard` | Dashboard | 概览仪表盘 |
| `/accounts` | Accounts | 成品账号管理 |
| `/available-accounts/cursor` | Cursor Accounts | Cursor 可用账号 |
| `/available-accounts/windsurf` | Windsurf Accounts | Windsurf 可用账号 |
| `/cards` | Cards | 信用卡管理 |
| `/emails` | Emails | 邮箱资产管理 |
| `/tasks` | Tasks | 任务中心 |
| `/settings` | Settings | 系统配置 |
| `/monitor/queue` | Queue Monitor | 队列监控 |
| `/monitor/schedulers` | Schedulers | Token 刷新与清理调度器 |
| `/monitor/breaker` | Card Breaker | BIN 熔断管理 |

## 设计规范

### 色彩系统

使用 CSS 变量，亮/暗模式自动切换：

```css
--background: hsl(210 20% 98%)
--foreground: hsl(222 47% 11%)
--primary: hsl(221 83% 53%)
--destructive: hsl(0 84% 60%)
--border: hsl(214 32% 91%)
```

### 组件

- `StatCard` — KPI 指标卡片，带图标和趋势指示
- `DataTable` — 支持分页、排序、加载状态的数据表格
- `HealthBar` — 健康分进度条，颜色随分数变化
- `ProgressBar` — 通用进度条，支持多色
- `StatusBadge` — 状态徽章，自动颜色映射

### API 数据流

所有数据通过 TanStack Query 获取，支持：
- 自动轮询（30 秒刷新）
- 错误重试
- 加载状态骨架屏

## 注意事项

1. **后端依赖**：部分页面（如 Cards、Emails）需要后端对应的 API 路由完成后才能接入真实数据
2. **认证**：当前未实现登录页面，可通过 `localStorage.setItem('api_key', 'Master API Key')` 设置内部管理密钥
3. **API 代理**：开发环境下 Vite 会自动将 `/api/*` 代理到后端，生产环境需 Nginx 配置
4. **New-API 分工**：客户 API Key、配额和模型调用用量由 New-API 面板维护，不在本控制台展示
