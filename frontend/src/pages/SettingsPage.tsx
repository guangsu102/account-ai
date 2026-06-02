import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { poolApi } from "@/api/pool";
import { taskApi } from "@/api/task";
import { PageHeader } from "@/components/ui/PageHeader";
import { cn } from "@/lib/utils";
import { toast } from "sonner";
import { PlatformConfigTab } from "@/pages/settings/PlatformConfigTab";
import { PoolConfigTab } from "@/pages/settings/PoolConfigTab";

export default function SettingsPage() {
  const [activeTab, setActiveTab] = useState<"platforms" | "pools">("platforms");
  const queryClient = useQueryClient();

  // 平台基础配置列表（平台 Tab）
  const { data: platformsData, isLoading: platformsLoading } = useQuery({
    queryKey: ["platforms"],
    queryFn: () => poolApi.listPlatforms(true),
  });

  // 池配置列表（含池大小等字段，池配置 Tab）
  const { data: poolConfigsData, isLoading: poolConfigsLoading } = useQuery({
    queryKey: ["pool-configs"],
    queryFn: poolApi.listPoolConfigs,
  });

  const updatePlatform = useMutation({
    mutationFn: ({
      platformKey,
      data,
    }: {
      platformKey: string;
      data: { status?: string; promo_code?: string | null };
    }) => poolApi.updatePlatform(platformKey, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["pool-configs"] });
      toast.success("平台配置已更新");
    },
    onError: () => {
      toast.error("更新失败");
    },
  });

  const updatePoolConfig = useMutation({
    mutationFn: ({
      platformId,
      data,
    }: {
      platformId: number;
      data: {
        pool_min_size?: number;
        pool_max_size?: number;
        pool_batch_size?: number;
        pool_interval_seconds?: number;
        pool_enabled?: boolean;
      };
    }) => poolApi.updatePoolConfig(platformId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["pool-configs"] });
      toast.success("池配置已更新");
    },
    onError: () => {
      toast.error("更新失败");
    },
  });

  const handleTriggerReplenish = (platformId: number) => {
    toast.promise(taskApi.triggerReplenish(platformId), {
      loading: "正在触发补号...",
      success: (data) => `已分发 ${data.dispatched} 个任务`,
      error: "触发失败",
    });
  };

  const tabs = [
    { id: "platforms" as const, label: "平台配置" },
    { id: "pools" as const, label: "池配置" },
  ];

  const platformConfigs = (platformsData?.platforms ?? []).map((p) => ({
    platform_id: p.id,
    platform_key: p.platform_key,
    name: p.name,
    status: p.status,
    captcha_type: p.captcha_type,
    upgrade_strategy: p.upgrade_strategy,
    promo_code: p.promo_code,
  }));

  const poolConfigs = (poolConfigsData?.pool_configs ?? []).map((p) => ({
    platform_id: p.platform_id,
    name: p.name,
    pool_min_size: p.pool_min_size,
    pool_max_size: p.pool_max_size,
    pool_batch_size: p.pool_batch_size,
    pool_interval_seconds: p.pool_interval_seconds,
    pool_enabled: p.pool_enabled,
    replenish_success_count: p.replenish_success_count,
    replenish_fail_count: p.replenish_fail_count,
  }));

  return (
    <div className="space-y-6">
      <PageHeader
        title="系统配置"
        description="管理平台和账号池参数"
      />

      {/* Tabs */}
      <div className="flex items-center gap-1 rounded-lg border border-border bg-card p-1">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={cn(
              "flex items-center gap-2 rounded-md px-4 py-2 text-sm font-medium transition-colors",
              activeTab === tab.id
                ? "bg-primary/10 text-primary"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Platform Config */}
      {activeTab === "platforms" && (
        <PlatformConfigTab
          configs={platformConfigs}
          isLoading={platformsLoading}
          onSave={(key, data) => updatePlatform.mutate({ platformKey: key, data })}
        />
      )}

      {/* Pool Config */}
      {activeTab === "pools" && (
        <PoolConfigTab
          configs={poolConfigs}
          isLoading={poolConfigsLoading}
          onSave={(id, data) => updatePoolConfig.mutate({ platformId: id, data })}
          onReplenish={handleTriggerReplenish}
        />
      )}

    </div>
  );
}
