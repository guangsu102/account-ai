import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { poolApi } from "@/api/pool";
import { PageHeader } from "@/components/ui/PageHeader";
import { DataTable } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { StatCard } from "@/components/ui/StatCard";
import { formatRelativeTime, formatNumber, cn } from "@/lib/utils";
import { Waves, RefreshCw, Ban } from "lucide-react";
import type { Account } from "@/types";

const TIER_LABELS: Record<string, { label: string; color: string }> = {
  free: { label: "Free", color: "bg-slate-500/10 text-slate-600" },
  pro: { label: "Pro", color: "bg-violet-500/10 text-violet-600" },
  max: { label: "Max", color: "bg-amber-500/10 text-amber-600" },
  teams: { label: "Teams", color: "bg-blue-500/10 text-blue-600" },
};

export default function WindsurfAvailableAccountsPage() {
  const [page, setPage] = useState(1);

  const { data, isLoading, refetch } = useQuery({
    queryKey: ["windsurf-available-accounts", page],
    queryFn: () => poolApi.listWindsurfAvailableAccounts({ page, limit: 20 }),
  });

  const { data: stats } = useQuery({
    queryKey: ["windsurf-available-account-stats"],
    queryFn: poolApi.getWindsurfAvailableStats,
  });

  const columns = [
    {
      key: "id",
      header: "ID",
      width: "4rem",
      render: (row: Account) => <span className="font-mono text-xs text-muted-foreground">#{row.id}</span>,
    },
    {
      key: "email",
      header: "邮箱",
      render: (row: Account) => (
        <span className="font-mono text-xs text-muted-foreground">{row.email}</span>
      ),
    },
    {
      key: "status",
      header: "状态",
      render: (row: Account) => <StatusBadge status={row.status} />,
    },
    {
      key: "created_at",
      header: "创建时间",
      render: (row: Account) => (
        <span className="text-xs text-muted-foreground">{formatRelativeTime(row.created_at)}</span>
      ),
    },
    {
      key: "actions",
      header: "操作",
      render: () => (
        <div className="flex items-center gap-1">
          <button
            className="flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground transition-colors opacity-50"
            title="当前后端未提供禁用接口"
            disabled
          >
            <Ban className="h-3.5 w-3.5" />
          </button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Windsurf 可用账号"
        description={`当前可用 ${stats?.total ?? 0} 个 · 平均健康分 ${stats?.avg_health_score?.toFixed(1) ?? "—"}`}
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

      <div className="grid gap-4 md:grid-cols-4">
        <StatCard
          title="当前可用"
          value={formatNumber(stats?.total ?? 0)}
          icon={<Waves className="h-5 w-5" />}
          accentColor="cyan"
        />
        <StatCard
          title="健康可用"
          value={formatNumber(stats?.healthy ?? 0)}
          accentColor="emerald"
        />
        <StatCard
          title="平均健康分"
          value={(stats?.avg_health_score ?? 0).toFixed(1)}
          accentColor="violet"
        />
        <StatCard
          title="配额耗尽 / 封禁"
          value={`${formatNumber(stats?.quota_exhausted ?? 0)} / ${formatNumber(stats?.banned ?? 0)}`}
          accentColor="amber"
        />
      </div>

      <DataTable
        columns={columns}
        data={data?.accounts ?? []}
        loading={isLoading}
        emptyText="暂无 Windsurf 账号池数据"
        currentPage={page}
        totalPages={Math.ceil((data?.total ?? 0) / 20)}
        totalCount={data?.total}
        pageSize={20}
        onPageChange={setPage}
      />
    </div>
  );
}
