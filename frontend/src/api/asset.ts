import apiClient from "@/lib/api";
import type {
  ApiResponse,
  CreditCard,
  CreditCardListResponse,
  EmailAsset,
  EmailAssetListResponse,
} from "@/types";

export const assetApi = {
  // Credit Cards
  listCards: async (params?: {
    status?: string;
    page?: number;
    page_size?: number;
  }): Promise<CreditCardListResponse> => {
    const res = await apiClient.get<ApiResponse<CreditCardListResponse>>(
      "/api/v1/cards",
      { params }
    );
    return res.data.data!;
  },

  createCard: async (data: {
    card_number: string;
    expiry_month: number;
    expiry_year: number;
    cvv: string;
    cardholder_name: string;
    billing_zip: string;
    billing_country: string;
    source?: string;
  }): Promise<CreditCard> => {
    const res = await apiClient.post<ApiResponse<CreditCard>>("/api/v1/cards", data);
    return res.data.data!;
  },

  disableCard: async (id: number): Promise<void> => {
    await apiClient.post(`/api/v1/cards/${id}/disable`);
  },

  enableCard: async (id: number): Promise<void> => {
    await apiClient.post(`/api/v1/cards/${id}/enable`);
  },

  // Email Assets
  listEmails: async (params?: {
    platform?: string;
    status?: string;
    page?: number;
    page_size?: number;
  }): Promise<EmailAssetListResponse> => {
    const res = await apiClient.get<ApiResponse<EmailAssetListResponse>>(
      "/api/v1/email-assets",
      { params }
    );
    return res.data.data!;
  },

  createEmail: async (data: {
    email: string;
    password: string;
    imap_host: string;
    imap_port?: number;
    platform_key?: string | null;
    proxy_url?: string | null;
  }): Promise<EmailAsset> => {
    const res = await apiClient.post<ApiResponse<EmailAsset>>(
      "/api/v1/email-assets",
      data
    );
    return res.data.data!;
  },

  testEmail: async (id: number): Promise<{ ok: boolean; message: string }> => {
    const res = await apiClient.post<
      ApiResponse<{ ok: boolean; message: string }>
    >(`/api/v1/email-assets/${id}/test`);
    return res.data.data!;
  },

  disableEmail: async (id: number): Promise<void> => {
    await apiClient.post(`/api/v1/email-assets/${id}/disable`);
  },

  enableEmail: async (id: number): Promise<void> => {
    await apiClient.post(`/api/v1/email-assets/${id}/enable`);
  },
};
