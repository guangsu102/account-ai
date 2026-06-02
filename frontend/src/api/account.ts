import apiClient from "@/lib/api";
import type { ApiResponse, Account, AccountListResponse } from "@/types";

export const accountApi = {
  list: async (params?: {
    limit?: number;
    offset?: number;
    platform?: string;
    status?: string;
  }): Promise<AccountListResponse> => {
    const res = await apiClient.get<ApiResponse<AccountListResponse>>(
      "/api/v1/accounts",
      { params }
    );
    return res.data.data!;
  },

  getById: async (id: number): Promise<Account> => {
    const res = await apiClient.get<ApiResponse<Account>>(
      `/api/v1/accounts/${id}`
    );
    return res.data.data!;
  },

  deliver: async (data: {
    api_key: string;
    platform: string;
    account_id?: number;
  }): Promise<Account> => {
    const res = await apiClient.post<ApiResponse<Account>>(
      "/api/v1/accounts/deliver",
      data
    );
    return res.data.data!;
  },

  disable: async (id: number): Promise<void> => {
    await apiClient.post(`/api/v1/accounts/${id}/disable`);
  },

  enable: async (id: number): Promise<void> => {
    await apiClient.post(`/api/v1/accounts/${id}/enable`);
  },
};
