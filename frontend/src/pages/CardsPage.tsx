import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { assetApi } from "@/api/asset";
import { PageHeader } from "@/components/ui/PageHeader";
import { DataTable } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { StatCard } from "@/components/ui/StatCard";
import { formatRelativeTime, cn } from "@/lib/utils";
import {
  CreditCard,
  Plus,
  RefreshCw,
  Ban,
  CheckCircle,
} from "lucide-react";
import { CardFormModal } from "@/pages/cards/CardFormModal";
import type { CreditCard as CreditCardType } from "@/types";

const STATUS_OPTIONS = [
  { value: "all", label: "全部" },
  { value: "AVAILABLE", label: "可用" },
  { value: "IN_USE", label: "使用中" },
  { value: "USED", label: "已用" },
  { value: "BLOCKED", label: "已封禁" },
];

export default function CardsPage() {
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState("all");
  const [showAddModal, setShowAddModal] = useState(false);
  const queryClient = useQueryClient();
  const pageSize = 20;

  const { data, isLoading, refetch, isFetching } = useQuery({
    queryKey: ["cards", page, statusFilter],
    queryFn: () =>
      assetApi.listCards({
        status: statusFilter !== "all" ? statusFilter : undefined,
        page,
        page_size: pageSize,
      }),
  });

  const disableMutation = useMutation({
    mutationFn: assetApi.disableCard,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["cards"] }),
  });

  const enableMutation = useMutation({
    mutationFn: assetApi.enableCard,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["cards"] }),
  });

  const columns = [
    {
      key: "id",
      header: "ID",
      width: "4rem",
      render: (row: CreditCardType) => (
        <span className="font-mono text-xs text-muted-foreground">
          #{row.id}
        </span>
      ),
    },
    {
      key: "card_bin",
      header: "BIN / 卡号",
      render: (row: CreditCardType) => (
        <div>
          <span className="font-mono text-sm font-medium">
            {row.card_bin}****
          </span>
          <p className="font-mono text-xs text-muted-foreground">
            ****{row.last_four}
          </p>
        </div>
      ),
    },
    {
      key: "expiry",
      header: "有效期",
      render: (row: CreditCardType) => (
        <span className="text-sm tabular-nums">
          {String(row.expiry_month).padStart(2, "0")}/{row.expiry_year}
        </span>
      ),
    },
    {
      key: "cardholder_name",
      header: "持卡人",
      render: (row: CreditCardType) => (
        <span className="text-sm">{row.cardholder_name}</span>
      ),
    },
    {
      key: "billing_country",
      header: "国家",
      render: (row: CreditCardType) => (
        <span className="text-xs font-mono text-muted-foreground">
          {row.billing_country}
        </span>
      ),
    },
    {
      key: "status",
      header: "状态",
      render: (row: CreditCardType) => <StatusBadge status={row.status} />,
    },
    {
      key: "fail_count",
      header: "失败次数",
      render: (row: CreditCardType) => (
        <span
          className={cn(
            "text-sm tabular-nums",
            row.fail_count > 0 ? "text-red-500" : "text-muted-foreground"
          )}
        >
          {row.fail_count}
        </span>
      ),
    },
    {
      key: "source",
      header: "来源",
      render: (row: CreditCardType) => (
        <span
          className={cn(
            "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
            row.source === "VIRTUAL_CARD_API"
              ? "bg-blue-500/10 text-blue-600"
              : "bg-slate-500/10 text-slate-600"
          )}
        >
          {row.source === "VIRTUAL_CARD_API" ? "虚拟卡" : "手动"}
        </span>
      ),
    },
    {
      key: "created_at",
      header: "创建时间",
      render: (row: CreditCardType) => (
        <span className="text-xs text-muted-foreground">
          {formatRelativeTime(row.created_at)}
        </span>
      ),
    },
    {
      key: "actions",
      header: "操作",
      width: "6rem",
      render: (row: CreditCardType) => {
        const isBlocking =
          disableMutation.isPending || enableMutation.isPending;
        if (row.status === "BLOCKED" || row.status === "EXHAUSTED") {
          return (
            <button
              onClick={() => enableMutation.mutate(row.id)}
              disabled={isBlocking}
              className="flex items-center gap-1 rounded-lg border border-emerald-500/20 bg-emerald-500/10 px-2.5 py-1 text-xs font-medium text-emerald-600 transition-colors hover:bg-emerald-500/20 disabled:opacity-50"
            >
              <CheckCircle className="h-3.5 w-3.5" />
              启用
            </button>
          );
        }
        return (
          <button
            onClick={() => disableMutation.mutate(row.id)}
            disabled={isBlocking}
            className="flex items-center gap-1 rounded-lg border border-red-500/20 bg-red-500/10 px-2.5 py-1 text-xs font-medium text-red-600 transition-colors hover:bg-red-500/20 disabled:opacity-50"
          >
            <Ban className="h-3.5 w-3.5" />
            禁用
          </button>
        );
      },
    },
  ];

  const stats = data
    ? {
        available: data.available_count,
        inUse: data.in_use_count,
        used: data.used_count,
        blocked: data.blocked_count,
      }
    : null;

  return (
    <div className="space-y-6">
      <PageHeader
        title="信用卡管理"
        description="管理绑卡资产与 BIN 熔断状态"
        actions={
          <div className="flex items-center gap-2">
            <button
              onClick={() => refetch()}
              disabled={isFetching}
              className="flex items-center gap-2 rounded-lg border border-border bg-card px-4 py-2 text-sm font-medium transition-colors hover:bg-accent disabled:opacity-50"
            >
              <RefreshCw
                className={cn("h-4 w-4", isFetching && "animate-spin")}
              />
              刷新
            </button>
            <button
              onClick={() => setShowAddModal(true)}
              className="flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground shadow-sm transition-colors hover:bg-primary/90"
            >
              <Plus className="h-4 w-4" />
              新增卡片
            </button>
          </div>
        }
      />

      {stats && (
        <div className="grid grid-cols-4 gap-4">
          <StatCard
            title="可用"
            value={stats.available}
            accentColor="emerald"
            icon={<CheckCircle className="h-5 w-5" />}
          />
          <StatCard
            title="使用中"
            value={stats.inUse}
            accentColor="blue"
            icon={<CreditCard className="h-5 w-5" />}
          />
          <StatCard
            title="已用"
            value={stats.used}
            accentColor="violet"
            icon={<CheckCircle className="h-5 w-5" />}
          />
          <StatCard
            title="已封禁"
            value={stats.blocked}
            accentColor="red"
            icon={<Ban className="h-5 w-5" />}
          />
        </div>
      )}

      <div className="flex items-center gap-4">
        <div className="flex items-center gap-2">
          <span className="text-xs text-muted-foreground">状态</span>
          {STATUS_OPTIONS.map((opt) => (
            <button
              key={opt.value}
              onClick={() => {
                setStatusFilter(opt.value);
                setPage(1);
              }}
              className={cn(
                "rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors",
                statusFilter === opt.value
                  ? "border-primary bg-primary/10 text-primary"
                  : "border-border bg-card text-muted-foreground hover:bg-accent"
              )}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      <DataTable
        columns={columns}
        data={data?.cards ?? []}
        loading={isLoading}
        emptyText="暂无信用卡数据"
        currentPage={page}
        totalPages={Math.ceil((data?.total ?? 0) / pageSize)}
        totalCount={data?.total}
        pageSize={pageSize}
        onPageChange={setPage}
      />

      <CardFormModal
        open={showAddModal}
        onClose={() => setShowAddModal(false)}
        onSuccess={() => {
          queryClient.invalidateQueries({ queryKey: ["cards"] });
        }}
      />
    </div>
  );
}
