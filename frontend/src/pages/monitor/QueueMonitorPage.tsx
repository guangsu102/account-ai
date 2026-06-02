import { useQuery } from "@tanstack/react-query";
import { monitorApi } from "@/api/monitor";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatCard } from "@/components/ui/StatCard";
import { cn } from "@/lib/utils";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Server,
  Zap,
} from "lucide-react";

function HealthIndicator({
  status,
}: {
  status: "healthy" | "backlog_warning" | "critical";
}) {
  const configs = {
    healthy: {
      label: "队列正常",
      icon: CheckCircle2,
      color: "text-emerald-500",
      bg: "bg-emerald-500/10",
      dot: "bg-emerald-500",
    },
    backlog_warning: {
      label: "队列积压警告",
      icon: AlertTriangle,
      color: "text-amber-500",
      bg: "bg-amber-500/10",
      dot: "bg-amber-500",
    },
    critical: {
      label: "队列异常",
      icon: Zap,
      color: "text-red-500",
      bg: "bg-red-500/10",
      dot: "bg-red-500",
    },
  };
  const cfg = configs[status];
  const Icon = cfg.icon;

  return (
    <div
      className={cn(
        "flex items-center gap-3 rounded-xl border p-4",
        cfg.bg,
        status === "healthy"
          ? "border-emerald-200/50"
          : status === "backlog_warning"
          ? "border-amber-200/50"
          : "border-red-200/50"
      )}
    >
      <div
        className={cn(
          "flex h-10 w-10 items-center justify-center rounded-full",
          cfg.bg
        )}
      >
        <Icon className={cn("h-5 w-5", cfg.color)} />
      </div>
      <div>
        <p className={cn("text-lg font-bold", cfg.color)}>{cfg.label}</p>
        <p className="text-xs text-muted-foreground">
          {status === "healthy"
            ? "任务队列运行正常，无积压"
            : status === "backlog_warning"
            ? "任务队列存在积压，请关注"
            : "任务队列严重积压，请立即处理"}
        </p>
      </div>
      <div
        className={cn(
          "ml-auto flex h-3 w-3 rounded-full",
          cfg.dot
        )}
      />
    </div>
  );
}

function QueueCard({
  queue,
}: {
  queue: {
    queue_name: string;
    depth: number;
    worker_count: number;
    oldest_job_age_seconds: number | null;
  };
}) {
  const depthColor =
    queue.depth === 0
      ? "text-emerald-500"
      : queue.depth < 50
      ? "text-amber-500"
      : "text-red-500";

  const ageLabel = queue.oldest_job_age_seconds
    ? queue.oldest_job_age_seconds < 60
      ? `${queue.oldest_job_age_seconds}s`
      : queue.oldest_job_age_seconds < 3600
      ? `${Math.floor(queue.oldest_job_age_seconds / 60)}m ${queue.oldest_job_age_seconds % 60}s`
      : `${Math.floor(queue.oldest_job_age_seconds / 3600)}h ${Math.floor((queue.oldest_job_age_seconds % 3600) / 60)}m`
    : "—";

  return (
    <div className="rounded-xl border border-border bg-card p-5 shadow-sm">
      <div className="mb-4 flex items-center gap-2">
        <Server className="h-4 w-4 text-muted-foreground" />
        <h3 className="text-sm font-semibold">
          {queue.queue_name.replace("master:", "")}
        </h3>
      </div>

      <div className="grid gap-4 md:grid-cols-3">
        <div className="rounded-lg bg-muted/50 p-3">
          <p className="text-xs text-muted-foreground">队列深度</p>
          <p className={cn("mt-1 text-2xl font-bold tabular-nums", depthColor)}>
            {queue.depth}
          </p>
          <p className="mt-0.5 text-[10px] text-muted-foreground">待执行任务</p>
        </div>

        <div className="rounded-lg bg-muted/50 p-3">
          <p className="text-xs text-muted-foreground">Worker 数</p>
          <p className="mt-1 text-2xl font-bold tabular-nums text-blue-500">
            {queue.worker_count}
          </p>
          <p className="mt-0.5 text-[10px] text-muted-foreground">活跃 Worker</p>
        </div>

        <div className="rounded-lg bg-muted/50 p-3">
          <p className="text-xs text-muted-foreground">最老任务等待</p>
          <p className="mt-1 text-2xl font-bold tabular-nums text-muted-foreground">
            {ageLabel}
          </p>
          <p className="mt-0.5 text-[10px] text-muted-foreground">自入队至今</p>
        </div>
      </div>
    </div>
  );
}

export default function QueueMonitorPage() {
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ["queue-stats"],
    queryFn: monitorApi.getQueueStats,
    refetchInterval: 5000,
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="队列监控"
        description="实时监控 Redis 任务队列深度、Worker 进程状态与队列健康状态"
        actions={
          <button
            onClick={() => refetch()}
            className="flex items-center gap-2 rounded-lg border border-border bg-card px-4 py-2 text-sm font-medium transition-colors hover:bg-accent"
          >
            <Activity className="h-4 w-4" />
            刷新
          </button>
        }
      />

      {/* Health indicator */}
      <HealthIndicator status={data?.health_status ?? "healthy"} />

      {/* Stats overview */}
      <div className="grid gap-4 md:grid-cols-3">
        <StatCard
          title="总队列深度"
          value={data?.total_depth ?? 0}
          icon={<Activity className="h-5 w-5" />}
          accentColor="blue"
        />
        <StatCard
          title="活跃 Worker"
          value={data?.total_workers ?? 0}
          icon={<Server className="h-5 w-5" />}
          accentColor="emerald"
        />
        <StatCard
          title="最老任务等待"
          value={
            data?.queues?.[0]?.oldest_job_age_seconds
              ? data.queues[0].oldest_job_age_seconds < 60
                ? `${data.queues[0].oldest_job_age_seconds}s`
                : `${Math.floor(data.queues[0].oldest_job_age_seconds / 60)}m`
              : "—"
          }
          icon={<Clock className="h-5 w-5" />}
          accentColor={
            (data?.queues?.[0]?.oldest_job_age_seconds ?? 0) > 300
              ? "red"
              : (data?.queues?.[0]?.oldest_job_age_seconds ?? 0) > 60
              ? "amber"
              : "blue"
          }
        />
      </div>

      {/* Queue detail cards */}
      {isLoading ? (
        <div className="flex items-center justify-center py-16">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
        </div>
      ) : isError ? (
        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-border bg-card py-16">
          <AlertTriangle className="mb-2 h-8 w-8 text-muted-foreground" />
          <p className="text-sm text-muted-foreground">
            无法连接队列服务，请检查 Redis 连接
          </p>
        </div>
      ) : data?.queues && data.queues.length > 0 ? (
        <div className="space-y-4">
          <h2 className="text-sm font-semibold text-muted-foreground">队列详情</h2>
          {data.queues.map((q) => (
            <QueueCard key={q.queue_name} queue={q} />
          ))}
        </div>
      ) : (
        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-border bg-card py-16">
          <Server className="mb-2 h-8 w-8 text-muted-foreground" />
          <p className="text-sm text-muted-foreground">暂无队列数据</p>
        </div>
      )}

      {/* Auto-refresh note */}
      <p className="text-center text-xs text-muted-foreground">
        每 5 秒自动刷新 | 实时监控任务队列状态
      </p>
    </div>
  );
}
