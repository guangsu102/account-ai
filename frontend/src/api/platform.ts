import apiClient from "@/lib/api";
import type { ApiResponse, PlatformConfig } from "@/types";

export const platformApi = {
  /** 获取所有平台配置 */
  list: async (enabledOnly = true): Promise<PlatformConfig[]> => {
    const res = await apiClient.get<
      ApiResponse<{ total: number; platforms: PlatformConfig[] }>
    >("/api/v1/platforms", { params: { enabled_only: enabledOnly } });
    return res.data.data!.platforms;
  },

  /** 获取单个平台详情 */
  getByKey: async (platformKey: string): Promise<PlatformConfig> => {
    const res = await apiClient.get<ApiResponse<PlatformConfig>>(
      `/api/v1/platforms/${platformKey}`
    );
    return res.data.data!;
  },

  /** 更新平台配置（部分更新） */
  update: async (
    platformKey: string,
    data: {
      status?: string;
      promo_code?: string | null;
      captcha_type?: string;
      upgrade_strategy?: string;
    }
  ): Promise<PlatformConfig> => {
    const res = await apiClient.patch<ApiResponse<PlatformConfig>>(
      `/api/v1/platforms/${platformKey}`,
      data
    );
    return res.data.data!;
  },
};
