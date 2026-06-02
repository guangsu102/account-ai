import apiClient from "@/lib/api";
import type { ApiResponse, TaskLog } from "@/types";

export const taskApi = {
  list: async (params?: {
    limit?: number;
    offset?: number;
    platform?: string;
    status?: string;
    source?: string;
    sub_status?: string;
  }): Promise<{ total: number; items: TaskLog[] }> => {
    const res = await apiClient.get<ApiResponse<{ total: number; items: TaskLog[] }>>(
      "/api/v1/tasks",
      { params }
    );
    return res.data.data!;
  },

  retry: async (taskId: number): Promise<void> => {
    await apiClient.post(`/api/v1/tasks/${taskId}/retry`);
  },


  triggerReplenish: async (platformId: number): Promise<{
    dispatched: number;
    reason: string;
    note: string | null;
  }> => {
    const res = await apiClient.post<
      ApiResponse<{
        dispatched: number;
        reason: string;
        note: string | null;
      }>
    >(`/api/v1/pool-config/${platformId}/trigger`);
    return res.data.data!;
  },
};
