import { useState } from "react";
import { cn } from "@/lib/utils";
import { Pencil, Check, X } from "lucide-react";

export interface PlatformConfig {
  platform_id: number;
  platform_key: string;
  name: string;
  status: string;
  captcha_type: string;
  upgrade_strategy: string;
  promo_code: string | null;
}

interface PlatformConfigTabProps {
  configs: PlatformConfig[];
  isLoading: boolean;
  onSave: (key: string, data: { status?: string; promo_code?: string | null }) => void;
}

function PlatformCard({
  config,
  onSave,
}: {
  config: PlatformConfig;
  onSave: (key: string, data: { status?: string; promo_code?: string | null }) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [promoCode, setPromoCode] = useState(config.promo_code ?? "");
  const [saving, setSaving] = useState(false);

  const handleSave = async () => {
    setSaving(true);
    try {
      await onSave(config.platform_key, { promo_code: promoCode || null });
      setEditing(false);
    } finally {
      setSaving(false);
    }
  };

  const handleToggleStatus = async () => {
    const newStatus = config.status === "ENABLED" ? "DISABLED" : "ENABLED";
    setSaving(true);
    try {
      await onSave(config.platform_key, { status: newStatus });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="rounded-xl border border-border bg-card p-5 shadow-sm">
      <div className="flex items-start justify-between">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <h3 className="text-base font-semibold">{config.name}</h3>
            <span
              className={cn(
                "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
                config.status === "ENABLED"
                  ? "bg-emerald-500/10 text-emerald-600"
                  : "bg-red-500/10 text-red-600"
              )}
            >
              {config.status === "ENABLED" ? "已启用" : "已禁用"}
            </span>
          </div>
          <p className="text-xs text-muted-foreground">
            平台标识: <code className="font-mono">{config.platform_key}</code>
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={handleToggleStatus}
            disabled={saving}
            className={cn(
              "rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors",
              config.status === "ENABLED"
                ? "border-red-200 bg-red-50 text-red-600 hover:bg-red-100"
                : "border-emerald-200 bg-emerald-50 text-emerald-600 hover:bg-emerald-100"
            )}
          >
            {config.status === "ENABLED" ? "禁用" : "启用"}
          </button>
          <button
            onClick={() => setEditing(!editing)}
            className="rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium transition-colors hover:bg-accent"
          >
            {editing ? <X className="h-3.5 w-3.5" /> : <Pencil className="h-3.5 w-3.5" />}
          </button>
        </div>
      </div>
      <div className="mt-4 grid gap-4 md:grid-cols-4">
        <div className="space-y-1">
          <p className="text-xs text-muted-foreground">验证码类型</p>
          <p className="text-sm font-medium">{config.captcha_type}</p>
        </div>
        <div className="space-y-1">
          <p className="text-xs text-muted-foreground">升级策略</p>
          <p className="text-sm font-medium">{config.upgrade_strategy}</p>
        </div>
        <div className="space-y-1">
          <p className="text-xs text-muted-foreground">优惠码</p>
          {editing ? (
            <input
              value={promoCode}
              onChange={(e) => setPromoCode(e.target.value)}
              placeholder="留空表示无"
              className="w-full rounded-md border border-border bg-background px-2 py-1 text-sm"
            />
          ) : (
            <p className="text-sm font-medium">{config.promo_code || "—"}</p>
          )}
        </div>
        <div className="flex items-end">
          {editing && (
            <button
              onClick={handleSave}
              disabled={saving}
              className="flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground transition-colors hover:bg-primary/90 disabled:opacity-50"
            >
              <Check className="h-3.5 w-3.5" />
              {saving ? "保存中..." : "保存"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export function PlatformConfigTab({
  configs,
  isLoading,
  onSave,
}: PlatformConfigTabProps) {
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
        <p className="text-sm text-muted-foreground">暂无平台配置</p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {configs.map((config) => (
        <PlatformCard
          key={config.platform_id}
          config={config}
          onSave={onSave}
        />
      ))}
    </div>
  );
}
