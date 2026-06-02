import apiClient from "@/lib/api";
import type { ApiResponse, ReplenishHistoryItem, ReplenishHistoryResponse } from "@/types";

export type { ReplenishHistoryItem, ReplenishHistoryResponse };

export const replenishApi = {
  /** 补号历史查询 */
  getHistory: async (
    platformId: number,
    params?: {
      page?: number;
      page_size?: number;
      source?: string;
    }
  ): Promise<ReplenishHistoryResponse> => {
    const res = await apiClient.get<
      ApiResponse<ReplenishHistoryResponse>
    >(`/api/v1/pool-config/${platformId}/replenish/history`, { params });
    return res.data.data!;
  },
};
