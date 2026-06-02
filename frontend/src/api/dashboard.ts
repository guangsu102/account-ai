import apiClient from "@/lib/api";
import type {
  ApiResponse,
  CursorPoolStats,
  WindsurfPoolStats,
  PoolConfig,
  TaskLog,
} from "@/types";
import { poolApi } from "@/api/pool";

export const dashboardApi = {
  getOverview: async (): Promise<{
    cursor_stats: CursorPoolStats;
    windsurf_stats: WindsurfPoolStats;
    pool_configs: PoolConfig[];
    recent_tasks: TaskLog[];
  }> => {
    const [cursorStats, windsurfStats, poolsRes, tasksRes] = await Promise.all([
      poolApi.getCursorStats(),
      poolApi.getWindsurfStats(),
      apiClient.get<ApiResponse<{ total: number; pool_configs: PoolConfig[] }>>("/api/v1/pool-config"),
      apiClient.get<ApiResponse<{ total: number; items: TaskLog[] }>>("/api/v1/tasks", {
        params: { limit: 20 },
      }),
    ]);

    return {
      cursor_stats: cursorStats,
      windsurf_stats: windsurfStats,
      pool_configs: poolsRes.data.data!.pool_configs,
      recent_tasks: tasksRes.data.data!.items,
    };
  },
};
