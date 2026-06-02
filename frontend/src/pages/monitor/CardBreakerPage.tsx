import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { monitorApi } from "@/api/monitor";
import { PageHeader } from "@/components/ui/PageHeader";
import { DataTable } from "@/components/ui/DataTable";
import { cn, formatDateTime } from "@/lib/utils";
import {
  AlertTriangle,
  Ban,
  RefreshCw,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";

interface BreakerBin {
  bin: string;
  triggered_at: string;
  fail_count: number;
  affected_card_count: number;
}

interface BreakerEvent {
  id: number;
  bin: string;
  card_id: number;
  fail_reason: string;
  timestamp: string;
}

function BinCard({
  bin,
  onReset,
  resetting,
}: {
  bin: BreakerBin;
  onReset: () => void;
  resetting: boolean;
}) {
  return (
    <div className="rounded-xl border border-red-200 bg-red-50/50 p-4 shadow-sm">
      <div className="flex items-start justify-between">
        <div className="flex items-center gap-2">
          <Ban className="h-4 w-4 text-red-500" />
          <span className="font-mono text-sm font-bold text-red-600">
            {bin.bin}
          </span>
        </div>
        <button
          onClick={onReset}
          disabled={resetting}
          className="flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-accent hover:text-foreground disabled:opacity-50"
        >
          <RefreshCw className="h-3 w-3" />
          {resetting ? "重置中..." : "解除封锁"}
        </button>
      </div>
      <div className="mt-3 grid grid-cols-3 gap-3">
        <div>
          <p className="text-[10px] text-muted-foreground">触发时间</p>
          <p className="mt-0.5 text-xs font-medium">
            {bin.triggered_at ? formatDateTime(bin.triggered_at) : "—"}
          </p>
        </div>
        <div>
          <p className="text-[10px] text-muted-foreground">失败次数</p>
          <p className="mt-0.5 text-xs font-medium text-red-600">
            {bin.fail_count} 次
          </p>
        </div>
        <div>
          <p className="text-[10px] text-muted-foreground">影响卡数</p>
          <p className="mt-0.5 text-xs font-medium text-red-600">
            {bin.affected_card_count} 张
          </p>
        </div>
      </div>
    </div>
  );
}

function EventRow({ event }: { event: BreakerEvent }) {
  return (
    <div className="flex items-center gap-3 border-b border-border/50 py-2.5 last:border-0">
      <div className="flex h-6 w-6 items-center justify-center rounded-full bg-red-500/10">
        <AlertTriangle className="h-3 w-3 text-red-500" />
      </div>
      <div className="flex-1">
        <div className="flex items-center gap-2">
          <span className="font-mono text-xs font-medium">{event.bin}</span>
        </div>
        <p className="text-[10px] text-muted-foreground">
          {event.fail_reason}
        </p>
      </div>
      <div className="text-right">
        <p className="text-[10px] text-muted-foreground">
          {event.timestamp ? formatDateTime(event.timestamp) : "—"}
        </p>
        <p className="text-[10px] text-muted-foreground">#{event.card_id}</p>
      </div>
    </div>
  );
}

export default function CardBreakerPage() {
  const queryClient = useQueryClient();
  const [resettingBin, setResettingBin] = useState<string | null>(null);
  const [resetAllLoading, setResetAllLoading] = useState(false);

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ["card-breaker-status"],
    queryFn: monitorApi.getCardBreakerStatus,
    refetchInterval: 30000,
  });

  const resetBinMutation = useMutation({
    mutationFn: (bin: string) => monitorApi.resetCardBreaker(bin),
    onSuccess: (_, bin) => {
      toast.success(`BIN ${bin} 封锁已解除`);
      queryClient.invalidateQueries({ queryKey: ["card-breaker-status"] });
    },
    onError: () => {
      toast.error("重置失败，请重试");
    },
    onSettled: () => {
      setResettingBin(null);
    },
  });

  const resetAllMutation = useMutation({
    mutationFn: () => monitorApi.resetCardBreaker("*"),
    onSuccess: () => {
      toast.success("所有熔断封锁已解除");
      queryClient.invalidateQueries({ queryKey: ["card-breaker-status"] });
    },
    onError: () => {
      toast.error("批量重置失败，请重试");
    },
    onSettled: () => {
      setResetAllLoading(false);
    },
  });

  const handleResetBin = (bin: string) => {
    setResettingBin(bin);
    resetBinMutation.mutate(bin);
  };

  const handleResetAll = () => {
    if (!confirm("确定要解除所有 BIN 的熔断封锁吗？")) return;
    setResetAllLoading(true);
    resetAllMutation.mutate();
  };

  const blockedBins: BreakerBin[] = data?.blocked_bins ?? [];
  const recentEvents: BreakerEvent[] = data?.recent_events ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Card 熔断管理"
        description="监控被封锁的信用卡 BIN，支持手动解除熔断封锁"
        actions={
          <div className="flex items-center gap-2">
            <button
              onClick={() => refetch()}
              className="flex items-center gap-2 rounded-lg border border-border bg-card px-4 py-2 text-sm font-medium transition-colors hover:bg-accent"
            >
              <RefreshCw className="h-4 w-4" />
              刷新
            </button>
            {blockedBins.length > 0 && (
              <button
                onClick={handleResetAll}
                disabled={resetAllLoading}
                className="flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-2 text-sm font-medium text-red-600 transition-colors hover:bg-red-100 disabled:opacity-50"
              >
                <Trash2 className="h-4 w-4" />
                {resetAllLoading ? "重置中..." : "一键解除全部"}
              </button>
            )}
          </div>
        }
      />

      {/* Stats */}
      <div className="grid gap-4 md:grid-cols-3">
        <div className="rounded-xl border border-border bg-card p-5 shadow-sm">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-red-500/10">
              <ShieldAlert className="h-5 w-5 text-red-500" />
            </div>
            <div>
              <p className="text-xs text-muted-foreground">封锁 BIN 数</p>
              <p className="text-2xl font-bold text-red-600">
                {data?.total_blocked ?? 0}
              </p>
            </div>
          </div>
        </div>

        <div className="rounded-xl border border-border bg-card p-5 shadow-sm">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-amber-500/10">
              <Ban className="h-5 w-5 text-amber-500" />
            </div>
            <div>
              <p className="text-xs text-muted-foreground">受影响卡数</p>
              <p className="text-2xl font-bold text-amber-600">
                {blockedBins.reduce(
                  (sum, b) => sum + b.affected_card_count,
                  0
                )}
              </p>
            </div>
          </div>
        </div>

        <div className="rounded-xl border border-border bg-card p-5 shadow-sm">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-500/10">
              <AlertTriangle className="h-5 w-5 text-blue-500" />
            </div>
            <div>
              <p className="text-xs text-muted-foreground">最近事件数</p>
              <p className="text-2xl font-bold text-blue-600">
                {recentEvents.length}
              </p>
            </div>
          </div>
        </div>
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center py-16">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
        </div>
      ) : isError ? (
        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-border bg-card py-16">
          <AlertTriangle className="mb-2 h-8 w-8 text-muted-foreground" />
          <p className="text-sm text-muted-foreground">
            无法连接服务，请检查数据库连接
          </p>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          {/* Blocked BINs */}
          <div className="space-y-3">
            <h2 className="text-sm font-semibold text-muted-foreground">
              封锁的 BIN 列表
            </h2>
            {blockedBins.length === 0 ? (
              <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-border bg-card py-12">
                <ShieldAlert className="mb-2 h-8 w-8 text-emerald-500" />
                <p className="text-sm font-medium text-emerald-600">
                  当前无 BIN 被封锁
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  所有信用卡均正常运行
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {blockedBins.map((bin) => (
                  <BinCard
                    key={bin.bin}
                    bin={bin}
                    onReset={() => handleResetBin(bin.bin)}
                    resetting={resettingBin === bin.bin}
                  />
                ))}
              </div>
            )}
          </div>

          {/* Recent events */}
          <div className="space-y-3">
            <h2 className="text-sm font-semibold text-muted-foreground">
              最近失败事件（最近 20 条）
            </h2>
            <div className="rounded-xl border border-border bg-card p-4 shadow-sm">
              {recentEvents.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-8">
                  <p className="text-xs text-muted-foreground">暂无失败事件</p>
                </div>
              ) : (
                <div>
                  {recentEvents.map((event) => (
                    <EventRow key={event.id} event={event} />
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
