import { useState } from "react";
import axios from "axios";
import { useQuery } from "@tanstack/react-query";
import { taskApi } from "@/api/task";
import { PageHeader } from "@/components/ui/PageHeader";
import { DataTable } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { FilterBar } from "@/components/ui/FilterBar";
import { Drawer, DetailSection } from "@/components/ui/Drawer";
import { ImageViewer } from "@/components/ui/ImageViewer";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { formatRelativeTime, formatDateTime, cn } from "@/lib/utils";
import { RefreshCw, RotateCcw, Eye } from "lucide-react";
import { toast } from "sonner";
import type { TaskLog } from "@/types";

const SUB_STATUS_OPTIONS = [
  { value: "all", label: "全部" },
  { value: "REGISTERING", label: "注册中" },
  { value: "BINDING_CARD", label: "绑卡中" },
  { value: "CARD_BOUND", label: "绑卡完成" },
  { value: "CARD_REJECTED", label: "绑卡拒绝" },
  { value: "APPLYING_PROMO", label: "申请优惠" },
  { value: "PROMO_APPLIED", label: "优惠已用" },
  { value: "EXTRACTING_CREDENTIALS", label: "提取凭证" },
  { value: "COMPLETED", label: "完成" },
];

const SOURCE_OPTIONS = [
  { value: "all", label: "全部" },
  { value: "manual", label: "手动" },
  { value: "auto_replenish", label: "自动补号" },
];

export default function TasksPage() {
  const [page, setPage] = useState(1);
  const [platformFilter, setPlatformFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [subStatusFilter, setSubStatusFilter] = useState("all");
  const [sourceFilter, setSourceFilter] = useState("all");

  // Drawer state
  const [selectedTask, setSelectedTask] = useState<TaskLog | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);

  // Screenshot viewer state
  const [screenshotSrc, setScreenshotSrc] = useState<string | null>(null);

  // Retry confirm dialog state
  const [retryTaskId, setRetryTaskId] = useState<number | null>(null);
  const [retryLoading, setRetryLoading] = useState(false);
  const [retryDialogError, setRetryDialogError] = useState<string | null>(null);

  const { data, isLoading, refetch } = useQuery({
    queryKey: ["tasks", page, platformFilter, statusFilter, subStatusFilter, sourceFilter],
    queryFn: () =>
      taskApi.list({
        offset: (page - 1) * 20,
        limit: 20,
        platform: platformFilter !== "all" ? platformFilter : undefined,
        status: statusFilter !== "all" ? statusFilter : undefined,
        sub_status: subStatusFilter !== "all" ? subStatusFilter : undefined,
        source: sourceFilter !== "all" ? sourceFilter : undefined,
      }),
  });

  const handleOpenDetail = (task: TaskLog) => {
    setSelectedTask(task);
    setDrawerOpen(true);
  };

  const handleRetry = async () => {
    if (retryTaskId === null) return;
    setRetryLoading(true);
    setRetryDialogError(null);
    try {
      await taskApi.retry(retryTaskId);
      toast.success("任务已重新加入队列");
      setRetryTaskId(null);
      refetch();
    } catch (error) {
      let message = "重试失败";
      if (axios.isAxiosError(error)) {
        const apiMessage = error.response?.data?.message;
        if (typeof apiMessage === "string" && apiMessage.trim()) {
          message = apiMessage;
        }
      }
      setRetryDialogError(message);
    } finally {
      setRetryLoading(false);
    }
  };

  const canRetryTask = (task: TaskLog) => task.status === "FAILED";

  const getStatusLabel = (status: string) => {
    switch (status) {
      case "FAILED":
        return "失败";
      case "SUCCESS":
        return "成功";
      case "PENDING":
        return "等待";
      case "QUEUED":
        return "排队中";
      case "REGISTERING":
        return "执行中";
      case "CRASHED":
        return "崩溃";
      default:
        return status;
    }
  };

  const getRetryUnavailableReason = (task: TaskLog) => {
    switch (task.status) {
      case "SUCCESS":
        return "任务已成功完成，无需重试";
      case "PENDING":
        return "任务仍在等待执行，不能重试";
      case "QUEUED":
        return "任务已经在队列中，不能重复重试";
      case "REGISTERING":
        return "任务正在执行中，请先等待当前流程结束";
      default:
        return `当前状态为 ${task.status}，不能重试`;
    }
  };

  const columns = [
    {
      key: "id",
      header: "ID",
      width: "4rem",
      render: (row: TaskLog) => (
        <span className="font-mono text-xs text-muted-foreground">#{row.id}</span>
      ),
    },
    {
      key: "platform",
      header: "平台",
      render: (row: TaskLog) => (
        <span
          className={cn(
            "inline-flex h-6 w-6 items-center justify-center rounded-md text-xs font-bold",
            row.platform_id === 1
              ? "bg-blue-500/10 text-blue-600"
              : "bg-cyan-500/10 text-cyan-600"
          )}
        >
          {row.platform_id === 1 ? "C" : "W"}
        </span>
      ),
    },
    {
      key: "source",
      header: "来源",
      render: (row: TaskLog) => (
        <span
          className={cn(
            "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
            row.source === "manual"
              ? "bg-violet-500/10 text-violet-600"
              : "bg-blue-500/10 text-blue-600"
          )}
        >
          {row.source === "manual" ? "手动" : row.source === "auto_replenish" ? "自动" : "—"}
        </span>
      ),
    },
    {
      key: "status",
      header: "状态",
      render: (row: TaskLog) => (
        <StatusBadge
          status={row.status}
          className={row.status === "FAILED" ? "ring-1 ring-red-500/30" : undefined}
        />
      ),
    },
    {
      key: "sub_status",
      header: "子状态",
      render: (row: TaskLog) =>
        row.sub_status ? (
          <span className="max-w-[10rem] truncate text-xs text-muted-foreground" title={row.sub_status}>
            {row.sub_status}
          </span>
        ) : (
          <span className="text-xs text-muted-foreground">—</span>
        ),
    },
    {
      key: "step_detail",
      header: "步骤",
      render: (row: TaskLog) => (
        <span className="max-w-[12rem] truncate text-xs text-muted-foreground" title={row.step_detail || undefined}>
          {row.step_detail || "—"}
        </span>
      ),
    },
    {
      key: "error",
      header: "错误",
      render: (row: TaskLog) => {
        const hoverText = row.error_message
          ? row.sub_status
            ? `${row.sub_status} · ${row.error_message}`
            : row.error_message
          : row.sub_status || undefined;
        const displayText = row.error_message || row.sub_status || "—";
        return (
          <span
            className="max-w-[10rem] truncate text-xs text-red-500"
            title={hoverText}
          >
            {displayText}
          </span>
        );
      },
    },
    {
      key: "created_at",
      header: "创建时间",
      render: (row: TaskLog) => (
        <span className="text-xs text-muted-foreground">
          {formatRelativeTime(row.created_at)}
        </span>
      ),
    },
    {
      key: "actions",
      header: "操作",
      width: "7rem",
      render: (row: TaskLog) => (
        <div className="flex items-center gap-1">
          <button
            onClick={() => handleOpenDetail(row)}
            className="flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
            title="查看详情"
          >
            <Eye className="h-3.5 w-3.5" />
          </button>
          {canRetryTask(row) && (
            <button
              onClick={() => setRetryTaskId(row.id)}
              className="flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-blue-500/10 hover:text-blue-600"
              title="重试任务"
            >
              <RotateCcw className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      ),
    },
  ];

  const taskList = data?.items ?? [];

  return (
    <div className="space-y-4">
      <PageHeader
        title="任务中心"
        description="查看所有注册任务的执行状态与日志"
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

      <FilterBar
        filters={[
          {
            label: "平台",
            options: [
              { value: "all", label: "全部" },
              { value: "cursor", label: "Cursor" },
              { value: "windsurf", label: "Windsurf" },
            ],
            value: platformFilter,
            onChange: (v) => { setPlatformFilter(v); setPage(1); },
          },
          {
            label: "状态",
            options: [
              { value: "all", label: "全部" },
              { value: "SUCCESS", label: "成功" },
              { value: "FAILED", label: "失败" },
              { value: "PENDING", label: "等待" },
              { value: "REGISTERING", label: "执行中" },
            ],
            value: statusFilter,
            onChange: (v) => { setStatusFilter(v); setPage(1); },
          },
          {
            label: "子状态",
            options: SUB_STATUS_OPTIONS,
            value: subStatusFilter,
            onChange: (v) => { setSubStatusFilter(v); setPage(1); },
          },
          {
            label: "来源",
            options: SOURCE_OPTIONS,
            value: sourceFilter,
            onChange: (v) => { setSourceFilter(v); setPage(1); },
          },
        ]}
      />

      <DataTable
        columns={columns}
        data={taskList}
        loading={isLoading}
        emptyText="暂无任务数据"
        currentPage={page}
        totalPages={Math.ceil((data?.total ?? 0) / 20)}
        totalCount={data?.total}
        pageSize={20}
        onPageChange={setPage}
      />

      {/* Task Detail Drawer */}
      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title={`任务详情 #${selectedTask?.id ?? ""}`}
        description="查看任务的完整执行信息"
        width="lg"
      >
        {selectedTask && (
          <div className="space-y-6">
            {/* Status Section */}
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <DetailSection label="任务 ID">
                <span className="font-mono text-sm">#{selectedTask.id}</span>
              </DetailSection>
              <DetailSection label="平台">
                <span
                  className={cn(
                    "inline-flex h-6 items-center rounded-md px-2 text-xs font-bold",
                    selectedTask.platform_id === 1
                      ? "bg-blue-500/10 text-blue-600"
                      : "bg-cyan-500/10 text-cyan-600"
                  )}
                >
                  {selectedTask.platform_id === 1 ? "Cursor" : "Windsurf"}
                </span>
              </DetailSection>
              <DetailSection label="状态">
                <StatusBadge status={selectedTask.status} />
              </DetailSection>
              <DetailSection label="可重试状态">
                <span
                  className={cn(
                    "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
                    canRetryTask(selectedTask)
                      ? "bg-emerald-500/10 text-emerald-600"
                      : "bg-slate-500/10 text-slate-500"
                  )}
                >
                  {canRetryTask(selectedTask) ? "可重试" : "不可重试"}
                </span>
              </DetailSection>
              <DetailSection label="来源">
                <span
                  className={cn(
                    "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
                    selectedTask.source === "manual"
                      ? "bg-violet-500/10 text-violet-600"
                      : selectedTask.source === "auto_replenish"
                      ? "bg-blue-500/10 text-blue-600"
                      : "bg-slate-500/10 text-slate-500"
                  )}
                >
                  {selectedTask.source === "manual"
                    ? "手动"
                    : selectedTask.source === "auto_replenish"
                    ? "自动补号"
                    : "—"}
                </span>
              </DetailSection>
              <DetailSection label="最近失败时间">
                <span className="text-sm text-foreground">
                  {selectedTask.finished_at ? formatDateTime(selectedTask.finished_at) : "—"}
                </span>
              </DetailSection>
            </div>

            {selectedTask.sub_status && (
              <DetailSection label="子状态">
                <span className="rounded-md bg-blue-500/10 px-2 py-0.5 text-sm text-blue-600">
                  {selectedTask.sub_status}
                </span>
              </DetailSection>
            )}

            {/* Timing Section */}
            <div className="space-y-3 rounded-lg border border-border p-4">
              <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                时间信息
              </p>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <p className="text-xs text-muted-foreground">创建时间</p>
                  <p className="mt-0.5 text-sm">{formatDateTime(selectedTask.created_at)}</p>
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">开始时间</p>
                  <p className="mt-0.5 text-sm">
                    {selectedTask.started_at ? formatDateTime(selectedTask.started_at) : "—"}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">完成时间</p>
                  <p className="mt-0.5 text-sm">
                    {selectedTask.finished_at ? formatDateTime(selectedTask.finished_at) : "—"}
                  </p>
                </div>
              </div>
            </div>

            {/* Step Detail */}
            <DetailSection label="执行步骤">
              <p className="rounded-md bg-muted/50 p-3 text-sm leading-relaxed">
                {selectedTask.step_detail || "无"}
              </p>
            </DetailSection>

            {/* Error Message */}
            {(selectedTask.sub_status || selectedTask.error_message) && (
              <DetailSection label="失败信息">
                <div className="rounded-xl border border-border bg-card p-4 shadow-sm">
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                    {selectedTask.sub_status && (
                      <div>
                        <p className="mb-1 text-xs font-medium uppercase tracking-wider text-muted-foreground">
                          子状态
                        </p>
                        <div className="rounded-lg bg-blue-500/5 px-3 py-2 text-sm text-blue-600">
                          {selectedTask.sub_status}
                        </div>
                      </div>
                    )}
                    {selectedTask.error_message && (
                      <div className="md:col-span-2">
                        <p className="mb-1 text-xs font-medium uppercase tracking-wider text-muted-foreground">
                          错误信息
                        </p>
                        <div className="rounded-lg border border-red-500/20 bg-red-500/5 p-3 text-sm leading-relaxed text-red-600">
                          <CopyableTextBlock text={selectedTask.error_message} />
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              </DetailSection>
            )}

            {/* Related IDs */}
            <div className="grid grid-cols-2 gap-3">
              <DetailSection label="邮箱资产 ID">
                {selectedTask.email_asset_id ? (
                  <span className="font-mono text-sm">#{selectedTask.email_asset_id}</span>
                ) : (
                  <span className="text-sm text-muted-foreground">—</span>
                )}
              </DetailSection>
              <DetailSection label="账号 ID">
                {selectedTask.account_id ? (
                  <span className="font-mono text-sm">#{selectedTask.account_id}</span>
                ) : (
                  <span className="text-sm text-muted-foreground">—</span>
                )}
              </DetailSection>
            </div>

            {/* Screenshot */}
            {selectedTask.screenshot_base64 && (
              <DetailSection label="错误截图">
                <div className="space-y-2">
                  <button
                    onClick={() => setScreenshotSrc(`data:image/png;base64,${selectedTask.screenshot_base64}`)}
                    className="relative overflow-hidden rounded-lg border border-border transition-shadow hover:shadow-md"
                  >
                    <img
                      src={`data:image/png;base64,${selectedTask.screenshot_base64}`}
                      alt="任务错误截图"
                      className="max-h-48 w-full object-cover"
                    />
                    <div className="absolute inset-0 flex items-center justify-center bg-black/0 transition-colors hover:bg-black/20">
                      <Eye className="h-6 w-6 text-white opacity-0 transition-opacity hover:opacity-100" />
                    </div>
                  </button>
                  <p className="text-xs text-muted-foreground">点击查看大图</p>
                </div>
              </DetailSection>
            )}

            {/* Retry Button */}
            <div className="flex items-center justify-between gap-3 border-t border-border pt-4">
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted-foreground">重试权限</span>
                {selectedTask && canRetryTask(selectedTask) ? (
                  <span className="rounded-full bg-emerald-500/10 px-2.5 py-1 text-xs font-medium text-emerald-600">
                    可重试
                  </span>
                ) : (
                  <span className="rounded-full bg-slate-500/10 px-2.5 py-1 text-xs font-medium text-slate-500">
                    不可重试
                  </span>
                )}
              </div>
              {selectedTask && canRetryTask(selectedTask) && (
                <button
                  onClick={() => {
                    setDrawerOpen(false);
                    setRetryTaskId(selectedTask.id);
                  }}
                  className="flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground shadow-sm transition-colors hover:bg-primary/90"
                >
                  <RotateCcw className="h-4 w-4" />
                  重试此任务
                </button>
              )}
            </div>
          </div>
        )}
      </Drawer>

      {/* Screenshot Viewer */}
      <ImageViewer
        open={!!screenshotSrc}
        onClose={() => setScreenshotSrc(null)}
        src={screenshotSrc ?? ""}
        title="错误截图"
      />

      {/* Retry Confirm Dialog */}
      <ConfirmDialog
        open={retryTaskId !== null}
        onClose={() => {
          setRetryTaskId(null);
          setRetryDialogError(null);
        }}
        onConfirm={handleRetry}
        title="确认重试任务"
        description={`确定要将任务 #${retryTaskId} 重新加入执行队列吗？`}
        errorMessage={retryDialogError}
        confirmText="确认重试"
        variant="default"
        loading={retryLoading}
      />
    </div>
  );
}

function CopyableTextBlock({ text }: { text: string }) {
  const [expanded, setExpanded] = useState(false);
  const isLong = text.length > 180;
  const displayText = expanded || !isLong ? text : `${text.slice(0, 180)}...`;

  const handleCopy = async () => {
    await navigator.clipboard.writeText(text);
    toast.success("已复制到剪贴板");
  };

  return (
    <div className="space-y-2">
      <div className="max-h-40 overflow-auto rounded-md border border-red-500/20 bg-background/80 p-3 font-mono text-xs leading-5 text-red-700">
        <pre className="whitespace-pre-wrap break-words">{displayText}</pre>
      </div>
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={handleCopy}
          className="text-xs font-medium text-red-600 underline-offset-2 hover:underline"
        >
          复制全文
        </button>
        {isLong && (
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="text-xs font-medium text-red-600 underline-offset-2 hover:underline"
          >
            {expanded ? "收起" : "展开"}
          </button>
        )}
      </div>
    </div>
  );
}
