import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { monitorApi } from "@/api/monitor";
import { PageHeader } from "@/components/ui/PageHeader";
import { cn, formatRelativeTime } from "@/lib/utils";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  RefreshCw,
  Skull,
  Timer,
  Zap,
} from "lucide-react";
import { toast } from "sonner";

interface SchedulerItem {
  name: string;
  last_run_at: string | null;
  next_run_at: string | null;
  this_cycle_success: number;
  this_cycle_fail: number;
  is_running: boolean;
  pending_count?: number;
}

const ACCENT_COLORS = ["blue", "violet", "red"] as const;
type AccentColor = (typeof ACCENT_COLORS)[number];

const accentColorMap: Record<AccentColor, { bg: string; text: string }> = {
  blue: { bg: "bg-blue-500/10", text: "text-blue-500" },
  violet: { bg: "bg-violet-500/10", text: "text-violet-500" },
  red: { bg: "bg-red-500/10", text: "text-red-500" },
};

function SchedulerCard({
  item,
  description,
  icon: Icon,
  accentColor,
  manualTrigger,
}: {
  item: SchedulerItem;
  description: string;
  icon: React.ElementType;
  accentColor: AccentColor;
  manualTrigger?: () => void;
}) {
  const colors = accentColorMap[accentColor];
  const hasRun = item.last_run_at !== null;
  const lastRunLabel = item.last_run_at
    ? formatRelativeTime(item.last_run_at)
    : "从未运行";
  const nextRunLabel = item.next_run_at
    ? formatRelativeTime(item.next_run_at)
    : "—";
  const total = item.this_cycle_success + item.this_cycle_fail;
  const successRate =
    total > 0
      ? ((item.this_cycle_success / total) * 100).toFixed(0)
      : "—";

  return (
    <div className="rounded-xl border border-border bg-card p-5 shadow-sm">
      <div className="mb-4 flex items-start justify-between">
        <div className="flex items-center gap-3">
          <div
            className={cn(
              "flex h-10 w-10 items-center justify-center rounded-xl",
              colors.bg
            )}
          >
            <Icon
              className={cn("h-5 w-5", colors.text)}
            />
          </div>
          <div>
            <h3 className="text-sm font-semibold">{item.name}</h3>
            <p className="text-xs text-muted-foreground">{description}</p>
          </div>
        </div>

        {/* Status dot */}
        <div
          className={cn(
            "flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium",
            hasRun
              ? "bg-emerald-500/10 text-emerald-600"
              : "bg-slate-500/10 text-slate-600"
          )}
        >
          <span
            className={cn(
              "h-1.5 w-1.5 rounded-full",
              hasRun ? "bg-emerald-500" : "bg-slate-400"
            )}
          />
          {hasRun ? "已运行" : "待运行"}
        </div>
      </div>

      {/* Stats grid */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <div className="rounded-lg bg-muted/50 p-3">
          <div className="flex items-center gap-1.5">
            <Clock className="h-3 w-3 text-muted-foreground" />
            <p className="text-[10px] text-muted-foreground">上次运行</p>
          </div>
          <p className="mt-1 text-sm font-semibold">{lastRunLabel}</p>
        </div>

        <div className="rounded-lg bg-muted/50 p-3">
          <div className="flex items-center gap-1.5">
            <Timer className="h-3 w-3 text-muted-foreground" />
            <p className="text-[10px] text-muted-foreground">下次运行</p>
          </div>
          <p className="mt-1 text-sm font-semibold">{nextRunLabel}</p>
        </div>

        <div className="rounded-lg bg-muted/50 p-3">
          <div className="flex items-center gap-1.5">
            <CheckCircle2 className="h-3 w-3 text-emerald-500" />
            <p className="text-[10px] text-muted-foreground">本周期成功</p>
          </div>
          <p className="mt-1 text-sm font-semibold text-emerald-600">
            {item.this_cycle_success}
          </p>
        </div>

        <div className="rounded-lg bg-muted/50 p-3">
          <div className="flex items-center gap-1.5">
            <AlertTriangle className="h-3 w-3 text-amber-500" />
            <p className="text-[10px] text-muted-foreground">本周期失败</p>
          </div>
          <p className="mt-1 text-sm font-semibold text-amber-600">
            {item.this_cycle_fail}
          </p>
        </div>
      </div>

      {/* Extra info */}
      <div className="mt-3 flex items-center justify-between">
        {successRate !== "—" ? (
          <div className="flex items-center gap-2">
            <div className="h-1.5 w-24 overflow-hidden rounded-full bg-muted">
              <div
                className="h-full rounded-full bg-emerald-500 transition-all"
                style={{
                  width: `${successRate}%`,
                }}
              />
            </div>
            <span className="text-xs text-muted-foreground">
              {successRate}% 成功率
            </span>
          </div>
        ) : (
          <div />
        )}

        {manualTrigger && (
          <button
            onClick={manualTrigger}
            className="flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
          >
            <Zap className="h-3 w-3" />
            手动触发
          </button>
        )}
      </div>
    </div>
  );
}

export default function SchedulersPage() {
  const queryClient = useQueryClient();
  const [triggering, setTriggering] = useState<string | null>(null);

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ["scheduler-status"],
    queryFn: monitorApi.getSchedulerStatus,
    refetchInterval: 30000,
  });

  const handleManualTrigger = (schedulerName: string) => {
    toast.info(`调度器「${schedulerName}」手动触发功能开发中`);
    setTriggering(schedulerName);
    setTimeout(() => setTriggering(null), 2000);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="调度器状态"
        description="查看 Token 刷新与僵尸清理后台调度器的运行状态"
        actions={
          <button
            onClick={() => refetch()}
            className="flex items-center gap-2 rounded-lg border border-border bg-card px-4 py-2 text-sm font-medium transition-colors hover:bg-accent"
          >
            <RefreshCw className="h-4 w-4" />
            刷新
          </button>
        }
      />

      {isLoading ? (
        <div className="flex items-center justify-center py-16">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
        </div>
      ) : isError ? (
        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-border bg-card py-16">
          <AlertTriangle className="mb-2 h-8 w-8 text-muted-foreground" />
          <p className="text-sm text-muted-foreground">
            无法连接调度器服务，请检查 Redis 连接
          </p>
        </div>
      ) : (
        <>
          {/* Token Refresh Scheduler */}
          <div>
            <div className="mb-2 flex items-center gap-2">
              <h2 className="text-sm font-semibold text-muted-foreground">
                Token 刷新调度器
              </h2>
              <span className="rounded-full bg-blue-500/10 px-2 py-0.5 text-[10px] font-medium text-blue-600">
                每小时
              </span>
              {data?.token_refresh?.pending_count !== undefined && (
                <span className="rounded-full bg-amber-500/10 px-2 py-0.5 text-[10px] font-medium text-amber-600">
                  {data.token_refresh.pending_count} 个待刷新
                </span>
              )}
            </div>
            <SchedulerCard
              item={
                data?.token_refresh ?? {
                  name: "Token 刷新",
                  last_run_at: null,
                  next_run_at: null,
                  this_cycle_success: 0,
                  this_cycle_fail: 0,
                  pending_count: 0,
                  is_running: false,
                }
              }
              description="自动刷新即将过期的 Cursor Token，同步账号额度"
              icon={Zap}
              accentColor="blue"
              manualTrigger={() => handleManualTrigger("Token 刷新")}
            />
          </div>

          {/* Zombie Cleaner Scheduler */}
          <div>
            <div className="mb-2 flex items-center gap-2">
              <h2 className="text-sm font-semibold text-muted-foreground">
                僵尸清理调度器
              </h2>
              <span className="rounded-full bg-red-500/10 px-2 py-0.5 text-[10px] font-medium text-red-600">
                每分钟
              </span>
            </div>
            <SchedulerCard
              item={
                data?.zombie_cleaner ?? {
                  name: "僵尸清理",
                  last_run_at: null,
                  next_run_at: null,
                  this_cycle_success: 0,
                  this_cycle_fail: 0,
                  is_running: false,
                }
              }
              description="扫描运行超时的 Worker 容器并强制销毁，防止资源泄漏"
              icon={Skull}
              accentColor="red"
              manualTrigger={() => handleManualTrigger("僵尸清理")}
            />
          </div>
        </>
      )}

      <p className="text-center text-xs text-muted-foreground">
        每 30 秒自动刷新 | 调度器状态由 Redis 统计 key 实时更新
      </p>
    </div>
  );
}
