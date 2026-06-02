import apiClient from "@/lib/api";
import type {
  ApiResponse,
  AccountListResponse,
  CursorPoolStats,
  WindsurfPoolStats,
  PoolConfig,
  PlatformConfig,
  CursorPoolItem,
  WindsurfPoolItem,
} from "@/types";

export const poolApi = {
  getCursorAvailableStats: async (): Promise<CursorPoolStats> => {
    const res = await apiClient.get<ApiResponse<CursorPoolStats>>("/api/v1/pools/cursor/stats");
    return res.data.data!;
  },
  listCursorAvailableAccounts: async (params?: { page?: number; limit?: number }) => {
    const res = await apiClient.get<ApiResponse<AccountListResponse>>("/api/v1/pools/cursor", { params });
    return res.data.data!;
  },
  getWindsurfAvailableStats: async (): Promise<WindsurfPoolStats> => {
    const res = await apiClient.get<ApiResponse<WindsurfPoolStats>>("/api/v1/pools/windsurf/stats");
    return res.data.data!;
  },
  listWindsurfAvailableAccounts: async (params?: { page?: number; limit?: number }) => {
    const res = await apiClient.get<ApiResponse<AccountListResponse>>("/api/v1/pools/windsurf", { params });
    return res.data.data!;
  },
  refreshCursorAccount: async (poolId: number): Promise<void> => {
    await apiClient.post(`/api/v1/pools/cursor/${poolId}/refresh`);
  },

  /** 更新池配置（PUT /api/v1/pool-config/{platform_id}） */
  updatePoolConfig: async (
    platformId: number,
    data: {
      pool_min_size?: number;
      pool_max_size?: number;
      pool_batch_size?: number;
      pool_interval_seconds?: number;
      pool_enabled?: boolean;
    }
  ): Promise<void> => {
    await apiClient.put(`/api/v1/pool-config/${platformId}`, data);
  },

  /** 获取平台列表 */
  listPlatforms: async (enabledOnly = true) => {
    const res = await apiClient.get<ApiResponse<{ total: number; platforms: PlatformConfig[] }>>(
      "/api/v1/platforms",
      { params: { enabled_only: enabledOnly } }
    );
    return res.data.data!;
  },

  /** 获取池配置列表（GET /api/v1/pool-config） */
  listPoolConfigs: async (): Promise<{ total: number; pool_configs: PoolConfig[] }> => {
    const res = await apiClient.get<ApiResponse<{ total: number; pool_configs: PoolConfig[] }>>(
      "/api/v1/pool-config",
      { params: { enabled_only: false } }
    );
    return res.data.data!;
  },

  /** 获取 Cursor 池详情列表 */
  listCursorPools: async (params?: { page?: number; limit?: number }) => {
    const res = await apiClient.get<ApiResponse<{ total: number; items: CursorPoolItem[] }>>(
      "/api/v1/pools/cursor/detail",
      { params }
    );
    return res.data.data!;
  },

  /** 获取 Windsurf 池详情列表 */
  listWindsurfPools: async (params?: { page?: number; limit?: number }) => {
    const res = await apiClient.get<ApiResponse<{ total: number; items: WindsurfPoolItem[] }>>(
      "/api/v1/pools/windsurf/detail",
      { params }
    );
    return res.data.data!;
  },

  /** 获取 Cursor 池统计（兼容旧接口） */
  getCursorStats: async (): Promise<CursorPoolStats> => {
    const res = await apiClient.get<ApiResponse<CursorPoolStats>>("/api/v1/pools/cursor/stats");
    return res.data.data!;
  },

  /** 获取 Windsurf 池统计（兼容旧接口） */
  getWindsurfStats: async (): Promise<WindsurfPoolStats> => {
    const res = await apiClient.get<ApiResponse<WindsurfPoolStats>>("/api/v1/pools/windsurf/stats");
    return res.data.data!;
  },

  /** 更新平台配置（PATCH /api/v1/platforms/{platform_key}） */
  updatePlatform: async (
    platformKey: string,
    data: { status?: string; promo_code?: string | null }
  ): Promise<void> => {
    await apiClient.patch(`/api/v1/platforms/${platformKey}`, data);
  },
};
