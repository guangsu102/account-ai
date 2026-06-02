import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { accountApi } from "@/api/account";
import { poolApi } from "@/api/pool";
import { PageHeader } from "@/components/ui/PageHeader";
import { DataTable } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { Drawer, DetailSection } from "@/components/ui/Drawer";
import { formatRelativeTime, formatDateTime, cn } from "@/lib/utils";
import { exportAccountsCsv } from "@/lib/export";
import {
  Users,
  RefreshCw,
  Download,
  Eye,
  Ban,
  CheckCircle,
  Loader2,
  ChevronRight,
} from "lucide-react";
import type { Account, CursorPoolItem, WindsurfPoolItem } from "@/types";

const PLATFORM_OPTIONS = [
  { value: "all", label: "全部" },
  { value: "cursor", label: "Cursor" },
  { value: "windsurf", label: "Windsurf" },
];

const STATUS_OPTIONS = [
  { value: "all", label: "全部" },
  { value: "AVAILABLE", label: "可用" },
  { value: "DELIVERED", label: "已交付" },
  { value: "BANNED", label: "已禁用" },
];

function AccountDrawer({
  account,
  open,
  onClose,
}: {
  account: Account | null;
  open: boolean;
  onClose: () => void;
}) {
  const { data: poolData, isLoading: poolLoading } = useQuery({
    queryKey: ["account-pool-detail", account?.id],
    queryFn: () => poolApi.listCursorPools({ limit: 100 }),
    enabled: !!account,
  });

  const { data: windsurfPoolData, isLoading: windsurfLoading } = useQuery({
    queryKey: ["account-windsurf-pool-detail", account?.id],
    queryFn: () => poolApi.listWindsurfPools({ limit: 100 }),
    enabled: !!account,
  });

  if (!account) return null;

  const cursorPool = poolData?.items?.find(
    (p: CursorPoolItem) => p.account_id === account.id
  );
  const windsurfPool = windsurfPoolData?.items?.find(
    (p: WindsurfPoolItem) => p.account_id === account.id
  );
  const isLoading = poolLoading || windsurfLoading;

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title={`账号详情${account ? `: ${account.email}` : ""}`}
      description="查看账号基础信息与关联池记录"
      width="lg"
    >
      <div className="space-y-6">
        {/* 基础信息 */}
        <div className="grid grid-cols-2 gap-4">
          <DetailSection label="邮箱">
            <span className="text-sm">{account.email}</span>
          </DetailSection>
          <DetailSection label="平台">
            <span
              className={cn(
                "inline-flex h-6 items-center rounded-md px-2 text-xs font-bold",
                account.platform_id === 1
                  ? "bg-blue-500/10 text-blue-600"
                  : "bg-cyan-500/10 text-cyan-600"
              )}
            >
              {account.platform_id === 1 ? "Cursor" : "Windsurf"}
            </span>
          </DetailSection>
          <DetailSection label="账号等级">
            <span
              className={cn(
                "inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium",
                account.account_level === "PRO"
                  ? "bg-amber-500/10 text-amber-600"
                  : account.account_level === "FREE"
                  ? "bg-slate-500/10 text-slate-600"
                  : "bg-emerald-500/10 text-emerald-600"
              )}
            >
              {account.account_level}
            </span>
          </DetailSection>
          <DetailSection label="状态">
            <StatusBadge status={account.status} />
          </DetailSection>
        </div>

        <div className="grid grid-cols-2 gap-4">
          <DetailSection label="试用到期">
            <span className="text-sm">
              {account.trial_end_date
                ? `${formatDateTime(account.trial_end_date)} (${Math.ceil(
                    (new Date(account.trial_end_date).getTime() - Date.now()) / 86400000
                  )} 天)`
                : "无"}
            </span>
          </DetailSection>
          <DetailSection label="创建时间">
            <span className="text-sm">{formatDateTime(account.created_at)}</span>
          </DetailSection>
          {account.delivered_at && (
            <DetailSection label="交付时间">
              <span className="text-sm">{formatDateTime(account.delivered_at)}</span>
            </DetailSection>
          )}
          {account.delivered_to && (
            <DetailSection label="交付对象">
              <span className="font-mono text-sm">{account.delivered_to}</span>
            </DetailSection>
          )}
        </div>

        {/* Cursor 池记录 */}
        {account.platform_id === 1 && (
          <div className="space-y-3 rounded-lg border border-border p-4">
            <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Cursor 池记录
            </p>
            {isLoading ? (
              <div className="flex items-center gap-2 py-2 text-sm text-muted-foreground">
                <Loader2 className="h-4 w-4 animate-spin" />
                加载中...
              </div>
            ) : cursorPool ? (
              <div className="space-y-3">
                <div className="grid grid-cols-2 gap-3">
                  <DetailSection label="健康分">
                    <span
                      className={cn(
                        "text-sm font-medium",
                        cursorPool.health_score >= 80
                          ? "text-emerald-500"
                          : cursorPool.health_score >= 50
                          ? "text-amber-500"
                          : "text-red-500"
                      )}
                    >
                      {cursorPool.health_score} / 100
                    </span>
                  </DetailSection>
                  <DetailSection label="剩余额度">
                    <span className="text-sm font-medium tabular-nums">
                      {cursorPool.credit_remaining.toFixed(1)} / {cursorPool.credit_base}
                    </span>
                  </DetailSection>
                  <DetailSection label="Token 过期">
                    <span className="text-sm">{formatDateTime(cursorPool.token_expires_at)}</span>
                  </DetailSection>
                  <DetailSection label="连续失败">
                    <span
                      className={cn(
                        "text-sm font-medium",
                        cursorPool.consecutive_failures > 0 && "text-red-500"
                      )}
                    >
                      {cursorPool.consecutive_failures} 次
                    </span>
                  </DetailSection>
                </div>
              </div>
            ) : (
              <p className="py-2 text-sm text-muted-foreground">暂无池记录</p>
            )}
          </div>
        )}

        {/* Windsurf 池记录 */}
        {account.platform_id === 2 && windsurfPool && (
          <div className="space-y-3 rounded-lg border border-border p-4">
            <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Windsurf 池记录
            </p>
            <div className="grid grid-cols-2 gap-3">
              <DetailSection label="Tier">
                <span className="text-sm font-medium">{windsurfPool.tier}</span>
              </DetailSection>
              <DetailSection label="健康分">
                <span
                  className={cn(
                    "text-sm font-medium",
                    windsurfPool.health_score >= 80
                      ? "text-emerald-500"
                      : windsurfPool.health_score >= 50
                      ? "text-amber-500"
                      : "text-red-500"
                  )}
                >
                  {windsurfPool.health_score} / 100
                </span>
              </DetailSection>
              <DetailSection label="今日用量">
                <span className="text-sm font-medium tabular-nums">
                  {windsurfPool.daily_tokens_used.toLocaleString()} tokens
                </span>
              </DetailSection>
              <DetailSection label="本周用量">
                <span className="text-sm font-medium tabular-nums">
                  {windsurfPool.weekly_tokens_used.toLocaleString()} tokens
                </span>
              </DetailSection>
            </div>
          </div>
        )}
      </div>
    </Drawer>
  );
}

export default function AccountsPage() {
  const [page, setPage] = useState(1);
  const [platformFilter, setPlatformFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [selectedAccount, setSelectedAccount] = useState<Account | null>(null);
  const queryClient = useQueryClient();

  const { data, isLoading, refetch, isFetching } = useQuery({
    queryKey: ["accounts", page, platformFilter, statusFilter],
    queryFn: () =>
      accountApi.list({
        offset: (page - 1) * 20,
        limit: 20,
        platform: platformFilter !== "all" ? platformFilter : undefined,
        status: statusFilter !== "all" ? statusFilter : undefined,
      }),
  });

  const disableMutation = useMutation({
    mutationFn: accountApi.disable,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["accounts"] }),
  });

  const enableMutation = useMutation({
    mutationFn: accountApi.enable,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["accounts"] }),
  });

  const handleExportCsv = () => {
    if (!data?.accounts || data.accounts.length === 0) return;
    const rows = data.accounts.map((acc) => ({
      email: acc.email,
      platform: acc.platform_id === 1 ? "cursor" : "windsurf",
      account_level: acc.account_level,
      status: acc.status,
      trial_end_date: acc.trial_end_date,
      created_at: acc.created_at,
    }));
    exportAccountsCsv(rows);
  };

  const columns = [
    {
      key: "id",
      header: "ID",
      width: "4rem",
      render: (row: Account) => (
        <span className="font-mono text-xs text-muted-foreground">#{row.id}</span>
      ),
    },
    {
      key: "email",
      header: "邮箱",
      render: (row: Account) => (
        <div className="max-w-[12rem]">
          <p className="truncate text-sm font-medium">{row.email}</p>
          <p className="text-[10px] text-muted-foreground">
            {row.platform_id === 1 ? "Cursor" : "Windsurf"}
          </p>
        </div>
      ),
    },
    {
      key: "account_level",
      header: "等级",
      render: (row: Account) => (
        <span
          className={cn(
            "inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium",
            row.account_level === "PRO"
              ? "bg-amber-500/10 text-amber-600"
              : row.account_level === "FREE"
              ? "bg-slate-500/10 text-slate-600"
              : "bg-emerald-500/10 text-emerald-600"
          )}
        >
          {row.account_level}
        </span>
      ),
    },
    {
      key: "trial_end_date",
      header: "试用到期",
      render: (row: Account) => {
        if (!row.trial_end_date)
          return <span className="text-xs text-muted-foreground">无</span>;
        const daysLeft = Math.ceil(
          (new Date(row.trial_end_date).getTime() - Date.now()) / 86_400_000
        );
        return (
          <div>
            <span
              className={cn(
                "text-xs font-medium tabular-nums",
                daysLeft > 7
                  ? "text-foreground"
                  : daysLeft > 0
                  ? "text-amber-500"
                  : "text-red-500"
              )}
            >
              {daysLeft > 0 ? `${daysLeft} 天` : "已到期"}
            </span>
            <p className="text-[10px] text-muted-foreground">
              {new Date(row.trial_end_date).toLocaleDateString()}
            </p>
          </div>
        );
      },
    },
    {
      key: "status",
      header: "状态",
      render: (row: Account) => <StatusBadge status={row.status} />,
    },
    {
      key: "delivered_at",
      header: "交付时间",
      render: (row: Account) => (
        <span className="text-xs text-muted-foreground">
          {row.delivered_at ? formatRelativeTime(row.delivered_at) : "—"}
        </span>
      ),
    },
    {
      key: "delivered_to",
      header: "交付对象",
      render: (row: Account) => (
        <span className="max-w-[6rem] truncate font-mono text-xs text-muted-foreground">
          {row.delivered_to ?? "—"}
        </span>
      ),
    },
    {
      key: "created_at",
      header: "创建时间",
      render: (row: Account) => (
        <span className="text-xs text-muted-foreground">
          {formatRelativeTime(row.created_at)}
        </span>
      ),
    },
    {
      key: "actions",
      header: "操作",
      width: "9rem",
      render: (row: Account) => {
        const isPending =
          disableMutation.isPending || enableMutation.isPending;
        const isDisabled = row.status === "BANNED";
        return (
          <div className="flex items-center gap-1.5">
            <button
              onClick={() => setSelectedAccount(row)}
              title="查看详情"
              className="flex items-center gap-1 rounded-lg border border-border bg-card px-2 py-1 text-xs font-medium text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
            >
              <ChevronRight className="h-3.5 w-3.5" />
              详情
            </button>
            {isDisabled ? (
              <button
                onClick={() => enableMutation.mutate(row.id)}
                disabled={isPending}
                title="启用账号"
                className="flex items-center gap-1 rounded-lg border border-emerald-500/20 bg-emerald-500/10 px-2 py-1 text-xs font-medium text-emerald-600 transition-colors hover:bg-emerald-500/20 disabled:opacity-50"
              >
                <CheckCircle className="h-3.5 w-3.5" />
                启用
              </button>
            ) : (
              <button
                onClick={() => disableMutation.mutate(row.id)}
                disabled={isPending}
                title="禁用账号"
                className="flex items-center gap-1 rounded-lg border border-red-500/20 bg-red-500/10 px-2 py-1 text-xs font-medium text-red-600 transition-colors hover:bg-red-500/20 disabled:opacity-50"
              >
                <Ban className="h-3.5 w-3.5" />
                禁用
              </button>
            )}
          </div>
        );
      },
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="成品账号"
        description={`共 ${data?.total ?? 0} 个成品账号`}
        actions={
          <div className="flex items-center gap-2">
            <button
              onClick={() => refetch()}
              disabled={isFetching}
              className="flex items-center gap-2 rounded-lg border border-border bg-card px-4 py-2 text-sm font-medium transition-colors hover:bg-accent disabled:opacity-50"
            >
              <RefreshCw className={cn("h-4 w-4", isFetching && "animate-spin")} />
              刷新
            </button>
            <button
              onClick={handleExportCsv}
              className="flex items-center gap-2 rounded-lg border border-border bg-card px-4 py-2 text-sm font-medium transition-colors hover:bg-accent"
            >
              <Download className="h-4 w-4" />
              导出
            </button>
          </div>
        }
      />

      <div className="flex items-center gap-4">
        <div className="flex items-center gap-2">
          <span className="text-xs text-muted-foreground">平台</span>
          {PLATFORM_OPTIONS.map((opt) => (
            <button
              key={opt.value}
              onClick={() => {
                setPlatformFilter(opt.value);
                setPage(1);
              }}
              className={cn(
                "rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors",
                platformFilter === opt.value
                  ? "border-primary bg-primary/10 text-primary"
                  : "border-border bg-card text-muted-foreground hover:bg-accent"
              )}
            >
              {opt.label}
            </button>
          ))}
        </div>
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
        data={data?.accounts ?? []}
        loading={isLoading}
        emptyText="暂无成品账号数据"
        currentPage={page}
        totalPages={Math.ceil((data?.total ?? 0) / 20)}
        totalCount={data?.total}
        pageSize={20}
        onPageChange={setPage}
      />

      <AccountDrawer
        account={selectedAccount}
        open={!!selectedAccount}
        onClose={() => setSelectedAccount(null)}
      />
    </div>
  );
}
