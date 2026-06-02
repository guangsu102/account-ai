import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { assetApi } from "@/api/asset";
import { PageHeader } from "@/components/ui/PageHeader";
import { DataTable } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { StatCard } from "@/components/ui/StatCard";
import { formatRelativeTime, cn } from "@/lib/utils";
import {
  Mail,
  Plus,
  RefreshCw,
  TestTube,
  Ban,
  CheckCircle,
  XCircle,
  Wifi,
} from "lucide-react";
import { EmailFormModal } from "@/pages/emails/EmailFormModal";
import type { EmailAsset } from "@/types";

const PLATFORM_OPTIONS = [
  { value: "all", label: "全部平台" },
  { value: "cursor", label: "Cursor" },
  { value: "windsurf", label: "Windsurf" },
];

const STATUS_OPTIONS = [
  { value: "all", label: "全部" },
  { value: "AVAILABLE", label: "可用" },
  { value: "ASSIGNED", label: "已分配" },
  { value: "IN_USE", label: "使用中" },
  { value: "EXHAUSTED", label: "已耗尽" },
];

interface TestResult {
  email: string;
  result: { ok: boolean; message: string } | null;
}

export default function EmailsPage() {
  const [page, setPage] = useState(1);
  const [platformFilter, setPlatformFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [showAddModal, setShowAddModal] = useState(false);
  const [testResult, setTestResult] = useState<TestResult | null>(null);

  const queryClient = useQueryClient();
  const pageSize = 20;

  const { data, isLoading, refetch, isFetching } = useQuery({
    queryKey: ["emails", page, platformFilter, statusFilter],
    queryFn: () =>
      assetApi.listEmails({
        platform:
          platformFilter !== "all" ? platformFilter : undefined,
        status: statusFilter !== "all" ? statusFilter : undefined,
        page,
        page_size: pageSize,
      }),
  });

  const disableMutation = useMutation({
    mutationFn: assetApi.disableEmail,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["emails"] }),
  });

  const enableMutation = useMutation({
    mutationFn: assetApi.enableEmail,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["emails"] }),
  });

  const testMutation = useMutation({
    mutationFn: assetApi.testEmail,
    onSuccess: (result, emailId) => {
      const email = data?.emails.find((e) => e.id === emailId)?.email ?? "";
      setTestResult({ email, result });
      setTimeout(() => setTestResult(null), 5000);
    },
    onError: (err: Error, emailId) => {
      const email = data?.emails.find((e) => e.id === emailId)?.email ?? "";
      setTestResult({
        email,
        result: { ok: false, message: err.message || "测试失败" },
      });
      setTimeout(() => setTestResult(null), 5000);
    },
  });

  const columns = [
    {
      key: "id",
      header: "ID",
      width: "4rem",
      render: (row: EmailAsset) => (
        <span className="font-mono text-xs text-muted-foreground">
          #{row.id}
        </span>
      ),
    },
    {
      key: "email",
      header: "邮箱",
      render: (row: EmailAsset) => (
        <div className="max-w-[14rem]">
          <p className="truncate text-sm font-medium">{row.email}</p>
          {row.platform_key && (
            <p className="text-[10px] text-muted-foreground">
              限定 {row.platform_key}
            </p>
          )}
        </div>
      ),
    },
    {
      key: "imap_server",
      header: "IMAP 服务器",
      render: (row: EmailAsset) => (
        <div className="max-w-[10rem]">
          <p className="truncate font-mono text-xs">
            {row.imap_host}:{row.imap_port}
          </p>
          {row.proxy_url && (
            <p className="truncate text-[10px] text-muted-foreground">
              代理: {row.proxy_url}
            </p>
          )}
        </div>
      ),
    },
    {
      key: "status",
      header: "状态",
      render: (row: EmailAsset) => <StatusBadge status={row.status} />,
    },
    {
      key: "fail_count",
      header: "失败次数",
      render: (row: EmailAsset) => (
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
      key: "last_used_at",
      header: "上次使用",
      render: (row: EmailAsset) => (
        <span className="text-xs text-muted-foreground">
          {row.last_used_at
            ? formatRelativeTime(row.last_used_at)
            : "从未使用"}
        </span>
      ),
    },
    {
      key: "created_at",
      header: "创建时间",
      render: (row: EmailAsset) => (
        <span className="text-xs text-muted-foreground">
          {formatRelativeTime(row.created_at)}
        </span>
      ),
    },
    {
      key: "actions",
      header: "操作",
      width: "10rem",
      render: (row: EmailAsset) => {
        const isBlocking =
          disableMutation.isPending || enableMutation.isPending;
        const isExhausted =
          row.status === "EXHAUSTED";
        return (
          <div className="flex items-center gap-1.5">
            <button
              onClick={() => testMutation.mutate(row.id)}
              disabled={testMutation.isPending}
              title="测试 IMAP 连接"
              className="flex items-center gap-1 rounded-lg border border-blue-500/20 bg-blue-500/10 px-2 py-1 text-xs font-medium text-blue-600 transition-colors hover:bg-blue-500/20 disabled:opacity-50"
            >
              <TestTube className="h-3.5 w-3.5" />
              测试
            </button>
            {isExhausted ? (
              <button
                onClick={() => enableMutation.mutate(row.id)}
                disabled={isBlocking}
                className="flex items-center gap-1 rounded-lg border border-emerald-500/20 bg-emerald-500/10 px-2 py-1 text-xs font-medium text-emerald-600 transition-colors hover:bg-emerald-500/20 disabled:opacity-50"
              >
                <CheckCircle className="h-3.5 w-3.5" />
                启用
              </button>
            ) : (
              <button
                onClick={() => disableMutation.mutate(row.id)}
                disabled={isBlocking}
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

  const stats = data
    ? {
        available: data.available_count,
        assigned: data.assigned_count,
        inUse: data.in_use_count,
        exhausted: data.exhausted_count,
      }
    : null;

  return (
    <div className="space-y-6">
      <PageHeader
        title="邮箱资产管理"
        description="管理注册用邮箱与 IMAP 连接配置"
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
              新增邮箱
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
            title="已分配"
            value={stats.assigned}
            accentColor="blue"
            icon={<Mail className="h-5 w-5" />}
          />
          <StatCard
            title="使用中"
            value={stats.inUse}
            accentColor="amber"
            icon={<Wifi className="h-5 w-5" />}
          />
          <StatCard
            title="已耗尽"
            value={stats.exhausted}
            accentColor="red"
            icon={<Ban className="h-5 w-5" />}
          />
        </div>
      )}

      <div className="flex flex-wrap items-center gap-4">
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
        data={data?.emails ?? []}
        loading={isLoading}
        emptyText="暂无邮箱资产数据"
        currentPage={page}
        totalPages={Math.ceil((data?.total ?? 0) / pageSize)}
        totalCount={data?.total}
        pageSize={pageSize}
        onPageChange={setPage}
      />

      <EmailFormModal
        open={showAddModal}
        onClose={() => setShowAddModal(false)}
        onSuccess={() => {
          queryClient.invalidateQueries({ queryKey: ["emails"] });
        }}
      />

      {testResult && (
        <TestConnectionToast email={testResult.email} result={testResult.result} />
      )}
    </div>
  );
}

function TestConnectionToast({
  email,
  result,
}: {
  email: string;
  result: { ok: boolean; message: string } | null;
}) {
  if (!result) return null;
  return (
    <div
      className={cn(
        "fixed bottom-6 right-6 z-50 rounded-xl border px-5 py-4 shadow-xl backdrop-blur-sm transition-all duration-300",
        result.ok
          ? "border-emerald-500/30 bg-emerald-500/10"
          : "border-red-500/30 bg-red-500/10"
      )}
    >
      <div className="flex items-center gap-3">
        {result.ok ? (
          <CheckCircle className="h-5 w-5 text-emerald-500" />
        ) : (
          <XCircle className="h-5 w-5 text-red-500" />
        )}
        <div>
          <p className="text-sm font-medium">
            {result.ok ? "连接成功" : "连接失败"}
          </p>
          <p className="mt-0.5 text-xs text-muted-foreground">{result.message}</p>
        </div>
      </div>
    </div>
  );
}
