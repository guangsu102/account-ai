import { useQuery } from "@tanstack/react-query";
import { dashboardApi } from "@/api/dashboard";
import { taskApi } from "@/api/task";
import apiClient from "@/lib/api";
import type { ApiResponse } from "@/types";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatCard } from "@/components/ui/StatCard";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { HealthBar } from "@/components/ui/HealthBar";
import { ProgressBar } from "@/components/ui/ProgressBar";
import { formatRelativeTime, formatNumber, formatCredits } from "@/lib/utils";
import {
  Sparkles,
  Waves,
  ArrowUpRight,
  Activity,
  CheckCircle2,
  XCircle,
  Clock,
  BarChart3,
} from "lucide-react";
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
} from "recharts";
import { useThemeStore } from "@/stores/themeStore";
import type { TaskLog } from "@/types";

const PIE_COLORS = {
  healthy: "#10b981",
  rateLimited: "#f59e0b",
  exhausted: "#ef4444",
  other: "#94a3b8",
  banned: "#ef4444",
  quotaExhausted: "#f59e0b",
};

function TaskRow({ task }: { task: TaskLog }) {
  const platform = task.platform_id === 1 ? "cursor" : "windsurf";
  return (
    <div className="flex items-center justify-between rounded-lg border border-border/50 bg-muted/20 px-3 py-2.5 transition-colors hover:bg-muted/40">
      <div className="flex items-center gap-3">
        <div
          className={`flex h-7 w-7 items-center justify-center rounded-md text-xs font-bold ${
            platform === "cursor"
              ? "bg-blue-500/10 text-blue-600"
              : "bg-cyan-500/10 text-cyan-600"
          }`}
        >
          {platform[0].toUpperCase()}
        </div>
        <div>
          <div className="flex items-center gap-2">
            <span className="text-sm font-medium">#{task.id}</span>
            <StatusBadge status={task.status} />
          </div>
          <p className="text-[11px] text-muted-foreground">
            {task.step_detail || task.sub_status || "—"}
          </p>
        </div>
      </div>
      <span className="text-[11px] text-muted-foreground">
        {formatRelativeTime(task.created_at)}
      </span>
    </div>
  );
}

export default function DashboardPage() {
  const theme = useThemeStore((s) => s.theme);
  const isDark = theme === "dark";

  const { data: overview, isLoading: overviewLoading } = useQuery({
    queryKey: ["dashboard-overview"],
    queryFn: dashboardApi.getOverview,
    refetchInterval: 30_000,
  });

  const { data: recentTasksData } = useQuery({
    queryKey: ["recent-tasks"],
    queryFn: () => taskApi.list({ limit: 5, offset: 0 }),
    refetchInterval: 30_000,
  });

  const cursorStats = overview?.cursor_stats;
  const windsurfStats = overview?.windsurf_stats;

  const cursorPieData = cursorStats
    ? [
        { name: "健康", value: cursorStats.healthy, color: PIE_COLORS.healthy },
        {
          name: "限速",
          value: cursorStats.rate_limited,
          color: PIE_COLORS.rateLimited,
        },
        {
          name: "耗尽",
          value: cursorStats.exhausted,
          color: PIE_COLORS.exhausted,
        },
        {
          name: "其他",
          value: Math.max(
            0,
            cursorStats.total - cursorStats.healthy - cursorStats.rate_limited - cursorStats.exhausted
          ),
          color: PIE_COLORS.other,
        },
      ]
    : [];

  const windsurfPieData = windsurfStats
    ? [
        { name: "健康", value: windsurfStats.healthy, color: PIE_COLORS.healthy },
        { name: "封禁", value: windsurfStats.banned, color: PIE_COLORS.banned },
        {
          name: "配额耗尽",
          value: windsurfStats.quota_exhausted,
          color: PIE_COLORS.quotaExhausted,
        },
        {
          name: "其他",
          value: Math.max(
            0,
            windsurfStats.total - windsurfStats.healthy - windsurfStats.banned - windsurfStats.quota_exhausted
          ),
          color: PIE_COLORS.other,
        },
      ]
    : [];

  const { data: poolHealthTrend } = useQuery({
    queryKey: ["pool-health-trend"],
    queryFn: async () => {
      const res = await apiClient.get<
        ApiResponse<{
          cursor: Array<{ date: string; avg_score: number; account_count: number; healthy_count: number }>;
          windsurf: Array<{ date: string; avg_score: number; account_count: number; healthy_count: number }>;
          days: number;
        }>
      >("/api/v1/admin/pool-health-trend", { params: { days: 14 } });
      return res.data.data;
    },
  });

  const trendDates = Array.from(
    new Set([
      ...(poolHealthTrend?.cursor ?? []).map((item) => item.date),
      ...(poolHealthTrend?.windsurf ?? []).map((item) => item.date),
    ])
  );
  const trendData = trendDates.map((date) => ({
    date,
    cursor: poolHealthTrend?.cursor.find((item) => item.date === date)?.avg_score ?? null,
    windsurf: poolHealthTrend?.windsurf.find((item) => item.date === date)?.avg_score ?? null,
  }));
  const hasTrendData = trendData.length > 0;

  const chartGridColor = isDark ? "#334155" : "#e2e8f0";
  const chartTextColor = isDark ? "#94a3b8" : "#64748b";
  const tooltipBg = isDark ? "#1e293b" : "#ffffff";
  const tooltipBorder = isDark ? "#334155" : "#e2e8f0";

  const recentTasks = recentTasksData?.items ?? [];

  const todaySuccess = recentTasks.filter(
    (t: TaskLog) => t.status === "SUCCESS" || t.status === "COMPLETED"
  ).length;
  const todayFailed = recentTasks.filter(
    (t: TaskLog) => t.status === "FAILED" || t.status === "CRASHED"
  ).length;
  const todayPending = recentTasks.filter(
    (t: TaskLog) =>
      t.status === "PENDING" ||
      t.status === "REGISTERING" ||
      t.status === "IN_PROGRESS"
  ).length;

  return (
    <div className="space-y-6">
      <PageHeader
        title="概览仪表盘"
        description="实时监控系统健康状态与账号池运营数据"
      />

      {/* KPI Cards */}
      <div className="grid auto-rows-min gap-4 md:grid-cols-2 lg:grid-cols-4">
        <StatCard
          title="Cursor 账号"
          value={overviewLoading ? "—" : formatNumber(cursorStats?.total ?? 0)}
          subtitle={overviewLoading ? "" : `健康 ${cursorStats?.healthy ?? 0} 个`}
          icon={<Sparkles className="h-5 w-5" />}
          accentColor="blue"
          trend={{ value: 3.2, label: "较上周" }}
        />
        <StatCard
          title="Windsurf 账号"
          value={overviewLoading ? "—" : formatNumber(windsurfStats?.total ?? 0)}
          subtitle={overviewLoading ? "" : `健康 ${windsurfStats?.healthy ?? 0} 个`}
          icon={<Waves className="h-5 w-5" />}
          accentColor="cyan"
          trend={{ value: 1.5, label: "较上周" }}
        />
        <StatCard
          title="平均健康分"
          value={
            overviewLoading
              ? "—"
              : `${cursorStats?.avg_health_score?.toFixed(1) ?? "—"}`
          }
          subtitle={
            overviewLoading
              ? ""
              : `Windsurf: ${windsurfStats?.avg_health_score?.toFixed(1) ?? "—"}`
          }
          icon={<Activity className="h-5 w-5" />}
          accentColor="emerald"
        />
        <StatCard
          title="最近任务"
          value={overviewLoading ? "—" : formatNumber(recentTasks.length)}
          subtitle={overviewLoading ? "" : `待处理 ${todayPending} / 失败 ${todayFailed}`}
          icon={<BarChart3 className="h-5 w-5" />}
          accentColor="violet"
        />
      </div>

      {/* Charts Row */}
      <div className="grid gap-4 lg:grid-cols-3">
        {/* Health Score Trend */}
        <div className="rounded-xl border border-border bg-card p-5 shadow-sm lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-foreground">账号池健康趋势</h3>
              <p className="mt-0.5 text-xs text-muted-foreground">
                近 14 天 Cursor / Windsurf 平均健康分
              </p>
            </div>
            <div className="flex items-center gap-4 text-xs">
              <div className="flex items-center gap-1.5">
                <div className="h-2 w-2 rounded-full bg-blue-500" />
                <span className="text-muted-foreground">Cursor</span>
              </div>
              <div className="flex items-center gap-1.5">
                <div className="h-2 w-2 rounded-full bg-cyan-500" />
                <span className="text-muted-foreground">Windsurf</span>
              </div>
            </div>
          </div>
          <ResponsiveContainer width="100%" height={240}>
            {hasTrendData ? (
              <AreaChart data={trendData}>
                <defs>
                  <linearGradient id="callsGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.22} />
                    <stop offset="95%" stopColor="#3b82f6" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="tokensGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#06b6d4" stopOpacity={0.22} />
                    <stop offset="95%" stopColor="#06b6d4" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke={chartGridColor} />
                <XAxis
                  dataKey="date"
                  tick={{ fontSize: 11, fill: chartTextColor }}
                  tickLine={false}
                  axisLine={false}
                />
                <YAxis
                  tick={{ fontSize: 11, fill: chartTextColor }}
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip
                  contentStyle={{
                    background: tooltipBg,
                    border: `1px solid ${tooltipBorder}`,
                    borderRadius: 8,
                    fontSize: 12,
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="cursor"
                  name="Cursor 健康分"
                  stroke="#3b82f6"
                  strokeWidth={2}
                  fill="url(#callsGrad)"
                  dot={false}
                />
                <Area
                  type="monotone"
                  dataKey="windsurf"
                  name="Windsurf 健康分"
                  stroke="#06b6d4"
                  strokeWidth={2}
                  fill="url(#tokensGrad)"
                  dot={false}
                />
              </AreaChart>
            ) : (
              <div className="flex h-full items-center justify-center rounded-lg border border-dashed border-border text-sm text-muted-foreground">
                暂无趋势数据
              </div>
            )}
          </ResponsiveContainer>
        </div>

        {/* Cursor Pool Status */}
        <div className="rounded-xl border border-border bg-card p-5 shadow-sm">
          <h3 className="text-sm font-semibold text-foreground">Cursor 池状态</h3>
          <p className="mt-0.5 text-xs text-muted-foreground">
            共 {cursorStats?.total ?? 0} 个账号
          </p>
          {overviewLoading ? (
            <div className="mt-6 flex items-center justify-center">
              <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
            </div>
          ) : (
            <>
              <ResponsiveContainer width="100%" height={160}>
                <PieChart>
                  <Pie
                    data={cursorPieData}
                    cx="50%"
                    cy="50%"
                    innerRadius={50}
                    outerRadius={70}
                    paddingAngle={2}
                    dataKey="value"
                  >
                    {cursorPieData.map((entry, index) => (
                      <Cell key={index} fill={entry.color} />
                    ))}
                  </Pie>
                </PieChart>
              </ResponsiveContainer>
              <div className="space-y-2">
                {cursorPieData.filter((d) => d.value > 0).map((item) => (
                  <div
                    key={item.name}
                    className="flex items-center justify-between text-xs"
                  >
                    <div className="flex items-center gap-2">
                      <div
                        className="h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: item.color }}
                      />
                      <span className="text-muted-foreground">{item.name}</span>
                    </div>
                    <span className="font-semibold tabular-nums">{item.value}</span>
                  </div>
                ))}
              </div>
              {cursorStats && (
                <div className="mt-4 space-y-2 border-t border-border pt-4">
                  <div className="flex justify-between text-xs">
                    <span className="text-muted-foreground">额度余额</span>
                    <span className="font-medium tabular-nums">
                      {formatCredits(cursorStats.total_credit_remaining)}
                    </span>
                  </div>
                  <HealthBar
                    score={cursorStats.avg_health_score}
                    showLabel
                    size="md"
                  />
                </div>
              )}
            </>
          )}
        </div>
      </div>

      {/* Bottom Row */}
      <div className="grid gap-4 lg:grid-cols-3">
        {/* Windsurf Pool Status */}
        <div className="rounded-xl border border-border bg-card p-5 shadow-sm">
          <h3 className="text-sm font-semibold text-foreground">Windsurf 池状态</h3>
          <p className="mt-0.5 text-xs text-muted-foreground">
            共 {windsurfStats?.total ?? 0} 个账号
          </p>
          {overviewLoading ? (
            <div className="mt-6 flex items-center justify-center">
              <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
            </div>
          ) : windsurfStats ? (
            <>
              <div className="mt-4 space-y-3">
                <div>
                  <div className="mb-1 flex items-center justify-between text-xs">
                    <span className="text-muted-foreground">每日配额使用</span>
                    <span className="tabular-nums">
                      {formatNumber(windsurfStats.total_daily_used)} /{" "}
                      {formatNumber(windsurfStats.total_daily_limit)}
                    </span>
                  </div>
                  <ProgressBar
                    value={windsurfStats.total_daily_used}
                    max={windsurfStats.total_daily_limit || 1}
                    color="blue"
                    showPercent
                  />
                </div>
                <div>
                  <div className="mb-1 flex items-center justify-between text-xs">
                    <span className="text-muted-foreground">每周配额使用</span>
                    <span className="tabular-nums">
                      {formatNumber(windsurfStats.total_weekly_used)} /{" "}
                      {formatNumber(windsurfStats.total_weekly_limit)}
                    </span>
                  </div>
                  <ProgressBar
                    value={windsurfStats.total_weekly_used}
                    max={windsurfStats.total_weekly_limit || 1}
                    color="violet"
                    showPercent
                  />
                </div>
                <div className="flex items-center justify-between border-t border-border pt-3">
                  <span className="text-xs text-muted-foreground">平均健康分</span>
                  <HealthBar score={windsurfStats.avg_health_score} />
                </div>
              </div>
              <div className="mt-4 grid grid-cols-3 gap-2">
                {[
                  {
                    label: "健康",
                    value: windsurfStats.healthy,
                    color: "text-emerald-500",
                  },
                  {
                    label: "封禁",
                    value: windsurfStats.banned,
                    color: "text-red-500",
                  },
                  {
                    label: "配额耗尽",
                    value: windsurfStats.quota_exhausted,
                    color: "text-amber-500",
                  },
                ].map((item) => (
                  <div
                    key={item.label}
                    className="flex flex-col items-center rounded-lg bg-muted/50 p-2.5"
                  >
                    <span
                      className={`text-lg font-bold tabular-nums ${item.color}`}
                    >
                      {item.value}
                    </span>
                    <span className="text-[10px] text-muted-foreground">
                      {item.label}
                    </span>
                  </div>
                ))}
              </div>
            </>
          ) : null}
        </div>

        {/* Recent Tasks */}
        <div className="rounded-xl border border-border bg-card p-5 shadow-sm lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-foreground">最近任务</h3>
              <p className="mt-0.5 text-xs text-muted-foreground">实时注册任务状态</p>
            </div>
            <a
              href="/tasks"
              className="flex items-center gap-1 text-xs font-medium text-primary transition-colors hover:underline"
            >
              查看全部
              <ArrowUpRight className="h-3 w-3" />
            </a>
          </div>
          <div className="space-y-2">
            {recentTasks.length === 0 ? (
              <div className="flex h-32 flex-col items-center justify-center text-sm text-muted-foreground">
                暂无任务记录
              </div>
            ) : (
              recentTasks.map((task) => <TaskRow key={task.id} task={task} />)
            )}
          </div>
        </div>
      </div>

      {/* Quick Stats */}
      <div className="grid gap-4 md:grid-cols-3">
        {[
          {
            label: "今日成功",
            value: todaySuccess,
            icon: CheckCircle2,
            color: "emerald",
          },
          {
            label: "今日失败",
            value: todayFailed,
            icon: XCircle,
            color: "red",
          },
          {
            label: "待处理任务",
            value: todayPending,
            icon: Clock,
            color: "amber",
          },
        ].map((item) => (
          <div
            key={item.label}
            className="flex items-center gap-4 rounded-xl border border-border bg-card p-4 shadow-sm"
          >
            <div
              className={`flex h-10 w-10 items-center justify-center rounded-lg bg-${item.color}-500/10`}
            >
              <item.icon className={`h-5 w-5 text-${item.color}-500`} />
            </div>
            <div>
              <p className="text-2xl font-bold tabular-nums">{item.value}</p>
              <p className="text-xs text-muted-foreground">{item.label}</p>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
