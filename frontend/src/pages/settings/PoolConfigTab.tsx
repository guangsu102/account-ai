import { useState } from "react";
import { cn } from "@/lib/utils";
import { Zap, Pencil, Check, X } from "lucide-react";

export interface PoolConfig {
  platform_id: number;
  name: string;
  pool_min_size: number;
  pool_max_size: number;
  pool_batch_size: number;
  pool_interval_seconds: number;
  pool_enabled: boolean;
  replenish_success_count: number;
  replenish_fail_count: number;
}

interface PoolConfigTabProps {
  configs: PoolConfig[];
  isLoading: boolean;
  onSave: (
    id: number,
    data: {
      pool_min_size?: number;
      pool_max_size?: number;
      pool_batch_size?: number;
      pool_interval_seconds?: number;
      pool_enabled?: boolean;
    }
  ) => void;
  onReplenish: (platformId: number) => void;
}

function PoolCard({
  config,
  onSave,
  onReplenish,
}: {
  config: PoolConfig;
  onSave: PoolConfigTabProps["onSave"];
  onReplenish: PoolConfigTabProps["onReplenish"];
}) {
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({
    pool_min_size: config.pool_min_size,
    pool_max_size: config.pool_max_size,
    pool_batch_size: config.pool_batch_size,
    pool_interval_minutes: Math.round(config.pool_interval_seconds / 60),
    pool_enabled: config.pool_enabled,
  });
  const [saving, setSaving] = useState(false);

  const successRate =
    config.replenish_success_count + config.replenish_fail_count > 0
      ? (
          (config.replenish_success_count /
            (config.replenish_success_count + config.replenish_fail_count)) *
          100
        ).toFixed(0)
      : "—";

  const handleSave = async () => {
    setSaving(true);
    try {
      await onSave(config.platform_id, formToSave);
      setEditing(false);
    } finally {
      setSaving(false);
    }
  };

  const handleCancel = () => {
    setForm({
      pool_min_size: config.pool_min_size,
      pool_max_size: config.pool_max_size,
      pool_batch_size: config.pool_batch_size,
      pool_interval_minutes: Math.round(config.pool_interval_seconds / 60),
      pool_enabled: config.pool_enabled,
    });
    setEditing(false);
  };

  const handleFieldChange = (key: keyof typeof form, value: number | boolean) => {
    setForm((f) => ({ ...f, [key]: value }));
  };

  const formToSave = {
    pool_min_size: form.pool_min_size,
    pool_max_size: form.pool_max_size,
    pool_batch_size: form.pool_batch_size,
    pool_interval_seconds: form.pool_interval_minutes * 60,
    pool_enabled: form.pool_enabled,
  };

  return (
    <div className="rounded-xl border border-border bg-card p-5 shadow-sm">
      <div className="mb-4 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-semibold">{config.name}</h3>
          <span
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium",
              config.pool_enabled
                ? "bg-emerald-500/10 text-emerald-600"
                : "bg-slate-500/10 text-slate-600"
            )}
          >
            <span
              className={cn(
                "h-1.5 w-1.5 rounded-full",
                config.pool_enabled ? "bg-emerald-500" : "bg-slate-500"
              )}
            />
            {config.pool_enabled ? "自动补号已启用" : "自动补号已禁用"}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => onReplenish(config.platform_id)}
            className="flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium transition-colors hover:bg-accent"
          >
            <Zap className="h-3.5 w-3.5" />
            手动补号
          </button>
          {editing ? (
            <>
              <button
                onClick={handleCancel}
                className="flex items-center gap-1 rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-accent"
              >
                <X className="h-3.5 w-3.5" />
                取消
              </button>
              <button
                onClick={handleSave}
                disabled={saving}
                className="flex items-center gap-1 rounded-lg bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground transition-colors hover:bg-primary/90 disabled:opacity-50"
              >
                <Check className="h-3.5 w-3.5" />
                {saving ? "保存中..." : "保存"}
              </button>
            </>
          ) : (
            <button
              onClick={() => setEditing(true)}
              className="flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium transition-colors hover:bg-accent"
            >
              <Pencil className="h-3.5 w-3.5" />
              编辑
            </button>
          )}
        </div>
      </div>
      <div className="grid gap-4 md:grid-cols-5">
        <div className="rounded-lg bg-muted/50 p-3">
          <p className="text-xs text-muted-foreground">最小池大小</p>
          {editing ? (
            <input
              type="number"
              value={form.pool_min_size}
              min={1}
              max={100}
              onChange={(e) => handleFieldChange("pool_min_size", Number(e.target.value))}
              className="mt-1 w-full rounded-md border border-border bg-background px-2 py-1 text-sm"
            />
          ) : (
            <p className="mt-1 text-lg font-bold tabular-nums">{config.pool_min_size}</p>
          )}
        </div>
        <div className="rounded-lg bg-muted/50 p-3">
          <p className="text-xs text-muted-foreground">最大池容量</p>
          {editing ? (
            <input
              type="number"
              value={form.pool_max_size}
              min={1}
              max={1000}
              onChange={(e) => handleFieldChange("pool_max_size", Number(e.target.value))}
              className="mt-1 w-full rounded-md border border-border bg-background px-2 py-1 text-sm"
            />
          ) : (
            <p className="mt-1 text-lg font-bold tabular-nums">{config.pool_max_size}</p>
          )}
        </div>
        <div className="rounded-lg bg-muted/50 p-3">
          <p className="text-xs text-muted-foreground">批次量</p>
          {editing ? (
            <input
              type="number"
              value={form.pool_batch_size}
              min={1}
              max={50}
              onChange={(e) => handleFieldChange("pool_batch_size", Number(e.target.value))}
              className="mt-1 w-full rounded-md border border-border bg-background px-2 py-1 text-sm"
            />
          ) : (
            <p className="mt-1 text-lg font-bold tabular-nums">{config.pool_batch_size}</p>
          )}
        </div>
        <div className="rounded-lg bg-muted/50 p-3">
          <p className="text-xs text-muted-foreground">补号间隔</p>
          {editing ? (
            <div className="flex items-center gap-1">
              <input
                type="number"
                value={form.pool_interval_minutes}
                min={1}
                max={1440}
                onChange={(e) => handleFieldChange("pool_interval_minutes", Number(e.target.value))}
                className="mt-1 w-full rounded-md border border-border bg-background px-2 py-1 text-sm"
              />
              <span className="mt-1 shrink-0 text-xs text-muted-foreground">分钟</span>
            </div>
          ) : (
            <p className="mt-1 text-lg font-bold tabular-nums">
              {Math.round(config.pool_interval_seconds / 60)} 分钟
            </p>
          )}
        </div>
        <div className="rounded-lg bg-muted/50 p-3">
          <p className="text-xs text-muted-foreground">成功率</p>
          <p className="mt-1 text-lg font-bold tabular-nums">{successRate}%</p>
        </div>
      </div>
      {editing && (
        <div className="mt-4 flex items-center gap-3">
          <label className="flex items-center gap-2 text-xs">
            <input
              type="checkbox"
              checked={form.pool_enabled}
              onChange={(e) =>
                setForm((f) => ({ ...f, pool_enabled: e.target.checked }))
              }
              className="h-4 w-4 rounded border-border"
            />
            <span>启用自动补号</span>
          </label>
        </div>
      )}
    </div>
  );
}

export function PoolConfigTab({
  configs,
  isLoading,
  onSave,
  onReplenish,
}: PoolConfigTabProps) {
  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-16">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
      </div>
    );
  }

  if (configs.length === 0) {
    return (
      <div className="flex h-32 flex-col items-center justify-center rounded-xl border border-dashed border-border bg-card">
        <p className="text-sm text-muted-foreground">暂无池配置</p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {configs.map((config) => (
        <PoolCard
          key={config.platform_id}
          config={config}
          onSave={onSave}
          onReplenish={onReplenish}
        />
      ))}
    </div>
  );
}
