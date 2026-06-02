import { useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { platformApi } from "@/api/platform";
import { poolApi } from "@/api/pool";
import { replenishApi } from "@/api/replenish";
import { taskApi } from "@/api/task";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatCard } from "@/components/ui/StatCard";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { DataTable } from "@/components/ui/DataTable";
import { cn, formatRelativeTime, formatDateTime } from "@/lib/utils";
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  Check,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Pencil,
  RefreshCw,
  Sparkles,
  Waves,
  Zap,
} from "lucide-react";
import { toast } from "sonner";
import type { ReplenishHistoryItem } from "@/api/replenish";

export default function PlatformDetailPage() {
  const { key } = useParams<{ key: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [editingPromoCode, setEditingPromoCode] = useState(false);
  const [promoCode, setPromoCode] = useState("");
  const [saving, setSaving] = useState(false);
  const [replenishPage, setReplenishPage] = useState(1);

  const { data: platform, isLoading: platformLoading } = useQuery({
    queryKey: ["platform", key],
    queryFn: () => platformApi.getByKey(key!),
    enabled: !!key,
  });

  const { data: cursorStats } = useQuery({
    queryKey: ["cursor-stats-for-platform"],
    queryFn: poolApi.getCursorStats,
    enabled: !!key && key === "cursor",
  });

  const { data: windsurfStats } = useQuery({
    queryKey: ["windsurf-stats-for-platform"],
    queryFn: poolApi.getWindsurfStats,
    enabled: !!key && key === "windsurf",
  });

  const { data: poolConfigsData } = useQuery({
    queryKey: ["pool-configs-for-platform", key],
    queryFn: poolApi.listPoolConfigs,
  });

  const { data: replenishHistoryData, isLoading: replenishLoading } = useQuery({
    queryKey: ["replenish-history", key, replenishPage],
    queryFn: () => {
      const cfg = poolConfigsData?.pool_configs?.find(
        (c: { platform_key: string }) => c.platform_key === key
      );
      return cfg
        ? replenishApi.getHistory(cfg.platform_id, {
            page: replenishPage,
            page_size: 10,
            source: "auto_replenish",
          })
        : Promise.resolve({ total: 0, items: [] });
    },
    enabled: !!poolConfigsData && !!key,
  });

  const poolConfig = poolConfigsData?.pool_configs?.find(
    (c: { platform_key: string }) => c.platform_key === key
  );

  const updateMutation = useMutation({
    mutationFn: (data: Parameters<typeof platformApi.update>[1]) =>
      platformApi.update(key!, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["platform", key] });
      toast.success("平台配置已更新");
      setEditingPromoCode(false);
    },
    onError: () => {
      toast.error("更新失败，请重试");
    },
    onSettled: () => setSaving(false),
  });

  const replenishMutation = useMutation({
    mutationFn: (platformId: number) => taskApi.triggerReplenish(platformId),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["replenish-history", key] });
      toast.success(`已分发 ${(data as unknown as { dispatched: number }).dispatched} 个任务`);
    },
    onError: () => toast.error("触发补号失败"),
  });

  const handleSavePromoCode = () => {
    setSaving(true);
    updateMutation.mutate({ promo_code: promoCode || null });
  };

  const handleToggleStatus = () => {
    if (!platform) return;
    setSaving(true);
    const newStatus = platform.status === "ENABLED" ? "DISABLED" : "ENABLED";
    updateMutation.mutate({ status: newStatus });
  };

  if (!key) {
    return (
      <div className="flex flex-col items-center justify-center py-16">
        <AlertTriangle className="mb-2 h-8 w-8 text-muted-foreground" />
        <p className="text-sm text-muted-foreground">无效的平台标识</p>
      </div>
    );
  }

  const isCursor = key === "cursor";
  const PlatformIcon = isCursor ? Sparkles : Waves;
  const platformColor = isCursor ? "blue" : "cyan";

  const platformColorMap = {
    blue: { bg: "bg-blue-500/10", text: "text-blue-500" },
    cyan: { bg: "bg-cyan-500/10", text: "text-cyan-500" },
  };
  const pColor = platformColorMap[platformColor as keyof typeof platformColorMap];

  const stats = isCursor ? cursorStats : windsurfStats;

  return (
    <div className="space-y-6">
      <PageHeader
        title={
          <div className="flex items-center gap-3">
            <button
              onClick={() => navigate(-1)}
              className="flex h-8 w-8 items-center justify-center rounded-lg border border-border hover:bg-accent"
            >
              <ArrowLeft className="h-4 w-4" />
            </button>
            <PlatformIcon className={cn("h-6 w-6", pColor.text)} />
            {platform?.name ?? key}
          </div>
        }
        description="平台配置详情、账号池统计与补号管理"
      />

      {platformLoading ? (
        <div className="flex items-center justify-center py-16">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
        </div>
      ) : !platform ? (
        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-border bg-card py-16">
          <AlertTriangle className="mb-2 h-8 w-8 text-muted-foreground" />
          <p className="text-sm text-muted-foreground">平台不存在</p>
        </div>
      ) : (
        <>
          {/* Platform Info Card */}
          <div className="rounded-xl border border-border bg-card p-6 shadow-sm">
            <div className="flex items-start justify-between">
              <div className="flex items-center gap-3">
                <div
                  className={cn(
                    "flex h-12 w-12 items-center justify-center rounded-xl",
                    pColor.bg
                  )}
                >
                  <PlatformIcon
                    className={cn("h-6 w-6", pColor.text)}
                  />
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-lg font-bold">{platform.name}</h2>
                    <span
                      className={cn(
                        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
                        platform.status === "ENABLED"
                          ? "bg-emerald-500/10 text-emerald-600"
                          : "bg-red-500/10 text-red-600"
                      )}
                    >
                      {platform.status === "ENABLED" ? "已启用" : "已禁用"}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground">
                    平台标识: <code className="font-mono">{platform.platform_key}</code>
                  </p>
                </div>
              </div>
              <button
                onClick={handleToggleStatus}
                disabled={saving}
                className={cn(
                  "rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors",
                  platform.status === "ENABLED"
                    ? "border-red-200 bg-red-50 text-red-600 hover:bg-red-100"
                    : "border-emerald-200 bg-emerald-50 text-emerald-600 hover:bg-emerald-100"
                )}
              >
                {platform.status === "ENABLED" ? "禁用" : "启用"}
              </button>
            </div>

            <div className="mt-5 grid gap-4 md:grid-cols-4">
              <div className="space-y-1">
                <p className="text-xs text-muted-foreground">验证码类型</p>
                <p className="text-sm font-medium">{platform.captcha_type || "—"}</p>
              </div>
              <div className="space-y-1">
                <p className="text-xs text-muted-foreground">升级策略</p>
                <p className="text-sm font-medium">{platform.upgrade_strategy || "—"}</p>
              </div>
              <div className="space-y-1">
                <p className="text-xs text-muted-foreground">优惠码</p>
                {editingPromoCode ? (
                  <div className="flex items-center gap-2">
                    <input
                      value={promoCode}
                      onChange={(e) => setPromoCode(e.target.value)}
                      placeholder="留空表示无"
                      className="w-full rounded-md border border-border bg-background px-2 py-1 text-sm"
                    />
                    <button
                      onClick={handleSavePromoCode}
                      disabled={saving}
                      className="flex h-7 w-7 items-center justify-center rounded-md bg-primary text-primary-foreground"
                    >
                      <Check className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ) : (
                  <div className="flex items-center gap-2">
                    <p className="text-sm font-medium">
                      {platform.promo_code || "—"}
                    </p>
                    <button
                      onClick={() => {
                        setPromoCode(platform.promo_code ?? "");
                        setEditingPromoCode(true);
                      }}
                      className="text-muted-foreground hover:text-foreground"
                    >
                      <Pencil className="h-3 w-3" />
                    </button>
                  </div>
                )}
              </div>
              <div className="space-y-1">
                <p className="text-xs text-muted-foreground">邮箱发件人</p>
                <p className="text-sm font-medium">{platform.mail_sender || "—"}</p>
              </div>
            </div>
          </div>

          {/* Pool Stats */}
          <div className="grid gap-4 md:grid-cols-3">
            <StatCard
              title="账号总数"
              value={stats?.total ?? 0}
              icon={<PlatformIcon className="h-5 w-5" />}
              accentColor={platformColor}
            />
            <StatCard
              title="健康账号"
              value={stats?.healthy ?? 0}
              icon={<Activity className="h-5 w-5" />}
              accentColor="emerald"
            />
            <StatCard
              title="平均健康分"
              value={
                stats?.avg_health_score
                  ? stats.avg_health_score.toFixed(1)
                  : "—"
              }
              icon={<Sparkles className="h-5 w-5" />}
              accentColor="violet"
            />
          </div>

          {/* Pool Config */}
          {poolConfig && (
            <div className="rounded-xl border border-border bg-card p-6 shadow-sm">
              <div className="mb-4 flex items-center justify-between">
                <h3 className="text-sm font-semibold">补号配置</h3>
                <button
                  onClick={() =>
                    poolConfig.platform_id &&
                    replenishMutation.mutate(poolConfig.platform_id)
                  }
                  disabled={replenishMutation.isPending}
                  className="flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium transition-colors hover:bg-accent disabled:opacity-50"
                >
                  <Zap className="h-3.5 w-3.5" />
                  {replenishMutation.isPending ? "触发中..." : "手动补号"}
                </button>
              </div>
              <div className="grid gap-4 md:grid-cols-5">
                <div className="rounded-lg bg-muted/50 p-3">
                  <p className="text-xs text-muted-foreground">最小池大小</p>
                  <p className="mt-1 text-lg font-bold tabular-nums">
                    {poolConfig.pool_min_size}
                  </p>
                </div>
                <div className="rounded-lg bg-muted/50 p-3">
                  <p className="text-xs text-muted-foreground">最大池容量</p>
                  <p className="mt-1 text-lg font-bold tabular-nums">
                    {poolConfig.pool_max_size}
                  </p>
                </div>
                <div className="rounded-lg bg-muted/50 p-3">
                  <p className="text-xs text-muted-foreground">批次量</p>
                  <p className="mt-1 text-lg font-bold tabular-nums">
                    {poolConfig.pool_batch_size}
                  </p>
                </div>
                <div className="rounded-lg bg-muted/50 p-3">
                  <p className="text-xs text-muted-foreground">补号间隔</p>
                  <p className="mt-1 text-lg font-bold tabular-nums">
                    {Math.round(poolConfig.pool_interval_seconds / 60)} 分钟
                  </p>
                </div>
                <div className="rounded-lg bg-muted/50 p-3">
                  <p className="text-xs text-muted-foreground">成功率</p>
                  <p className="mt-1 text-lg font-bold tabular-nums">
                    {poolConfig.replenish_success_count +
                      poolConfig.replenish_fail_count >
                    0
                      ? (
                          (poolConfig.replenish_success_count /
                            (poolConfig.replenish_success_count +
                              poolConfig.replenish_fail_count)) *
                          100
                        ).toFixed(0)
                      : "—"}{" "}
                    %
                  </p>
                </div>
              </div>

              <div className="mt-3 flex items-center gap-4 text-xs text-muted-foreground">
                <span>
                  上次补号:{" "}
                  {poolConfig.last_replenishment_at
                    ? formatRelativeTime(poolConfig.last_replenishment_at)
                    : "从未"}
                </span>
                <span>成功 {poolConfig.replenish_success_count} 次</span>
                <span>失败 {poolConfig.replenish_fail_count} 次</span>
                <span
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-full px-2 py-0.5",
                    poolConfig.pool_enabled
                      ? "bg-emerald-500/10 text-emerald-600"
                      : "bg-slate-500/10 text-slate-600"
                  )}
                >
                  <span
                    className={cn(
                      "h-1.5 w-1.5 rounded-full",
                      poolConfig.pool_enabled
                        ? "bg-emerald-500"
                        : "bg-slate-400"
                    )}
                  />
                  {poolConfig.pool_enabled ? "自动补号已启用" : "自动补号已禁用"}
                </span>
              </div>
            </div>
          )}

          {/* Replenish History */}
          <div className="rounded-xl border border-border bg-card p-6 shadow-sm">
            <h3 className="mb-4 text-sm font-semibold">补号历史</h3>
            <DataTable
              columns={[
                {
                  key: "task_id",
                  header: "任务 ID",
                  width: "5rem",
                  render: (row: ReplenishHistoryItem) => (
                    <span className="font-mono text-xs text-muted-foreground">
                      #{row.task_id}
                    </span>
                  ),
                },
                {
                  key: "status",
                  header: "状态",
                  render: (row: ReplenishHistoryItem) => (
                    <StatusBadge status={row.status} />
                  ),
                },
                {
                  key: "source",
                  header: "来源",
                  render: (row: ReplenishHistoryItem) => (
                    <span
                      className={cn(
                        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
                        row.source === "manual"
                          ? "bg-violet-500/10 text-violet-600"
                          : "bg-blue-500/10 text-blue-600"
                      )}
                    >
                      {row.source === "manual" ? "手动" : "自动"}
                    </span>
                  ),
                },
                {
                  key: "account_id",
                  header: "分发账号",
                  render: (row: ReplenishHistoryItem) => (
                    <span className="font-mono text-xs text-muted-foreground">
                      {row.account_id ? `#${row.account_id}` : "—"}
                    </span>
                  ),
                },
                {
                  key: "email_asset_id",
                  header: "使用邮箱",
                  render: (row: ReplenishHistoryItem) => (
                    <span className="font-mono text-xs text-muted-foreground">
                      {row.email_asset_id ? `#${row.email_asset_id}` : "—"}
                    </span>
                  ),
                },
                {
                  key: "created_at",
                  header: "创建时间",
                  render: (row: ReplenishHistoryItem) => (
                    <span className="text-xs text-muted-foreground">
                      {formatDateTime(row.created_at)}
                    </span>
                  ),
                },
                {
                  key: "finished_at",
                  header: "完成时间",
                  render: (row: ReplenishHistoryItem) => (
                    <span className="text-xs text-muted-foreground">
                      {row.finished_at ? formatDateTime(row.finished_at) : "—"}
                    </span>
                  ),
                },
                {
                  key: "error_message",
                  header: "备注",
                  render: (row: ReplenishHistoryItem) => (
                    <span
                      className="max-w-[12rem] truncate text-xs text-red-500"
                      title={row.error_message ?? undefined}
                    >
                      {row.error_message ?? "—"}
                    </span>
                  ),
                },
              ]}
              data={replenishHistoryData?.items ?? []}
              loading={replenishLoading}
              emptyText="暂无自动补号记录"
              currentPage={replenishPage}
              totalPages={Math.ceil((replenishHistoryData?.total ?? 0) / 10)}
              totalCount={replenishHistoryData?.total}
              pageSize={10}
              onPageChange={setReplenishPage}
            />
          </div>
        </>
      )}
    </div>
  );
}
