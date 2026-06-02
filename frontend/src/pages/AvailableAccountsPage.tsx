import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { poolApi } from "@/api/pool";
import { PageHeader } from "@/components/ui/PageHeader";
import { DataTable } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { StatCard } from "@/components/ui/StatCard";
import { formatRelativeTime, formatNumber } from "@/lib/utils";
import { Sparkles, RefreshCw, Ban } from "lucide-react";
import { toast } from "sonner";
import type { Account } from "@/types";

export default function CursorAvailableAccountsPage() {
  const [page, setPage] = useState(1);

  const { data, isLoading, refetch } = useQuery({
    queryKey: ["cursor-available-accounts", page],
    queryFn: () => poolApi.listCursorAvailableAccounts({ page, limit: 20 }),
  });

  const { data: stats } = useQuery({
    queryKey: ["cursor-available-account-stats"],
    queryFn: poolApi.getCursorAvailableStats,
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
        <span className="max-w-[12rem] truncate font-mono text-xs" title={row.email}>
          {row.email}
        </span>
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
            title="当前后端未提供刷新接口"
            disabled
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </button>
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
        title="Cursor 可用账号"
        description={`当前可用 ${stats?.total ?? 0} 个 · 平均健康分 ${stats?.avg_health_score?.toFixed(1) ?? "—"}`}
        actions={
          <button
            onClick={() => refetch()}
            className="flex items-center gap-2 rounded-lg border border-border bg-card px-4 py-2 text-sm font-medium transition-colors hover:bg-accent"
          >
            <RefreshCw className="h-4 w-4" />
            刷新列表
          </button>
        }
      />

      <div className="grid gap-4 md:grid-cols-4">
        <StatCard title="当前可用" value={formatNumber(stats?.total ?? 0)} icon={<Sparkles className="h-5 w-5" />} accentColor="blue" />
        <StatCard title="健康可用" value={formatNumber(stats?.healthy ?? 0)} accentColor="emerald" />
        <StatCard title="平均健康分" value={(stats?.avg_health_score ?? 0).toFixed(1)} accentColor="violet" />
        <StatCard title="限速中" value={formatNumber(stats?.rate_limited ?? 0)} accentColor="amber" />
      </div>

      <DataTable
        columns={columns}
        data={data?.accounts ?? []}
        loading={isLoading}
        emptyText="当前没有可用的 Cursor 账号"
        currentPage={page}
        totalPages={Math.ceil((data?.total ?? 0) / 20)}
        totalCount={data?.total}
        pageSize={20}
        onPageChange={setPage}
      />
    </div>
  );
}
