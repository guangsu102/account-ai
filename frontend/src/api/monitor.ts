import apiClient from "@/lib/api";
import type { ApiResponse } from "@/types";

/**
 * Queue monitoring: Redis queue depth and worker count.
 */
export interface QueueStats {
  queue_name: string;
  depth: number;
  worker_count: number;
  oldest_job_age_seconds: number | null;
}

export interface QueueStatsResponse {
  queues: QueueStats[];
  total_depth: number;
  total_workers: number;
  health_status: "healthy" | "backlog_warning" | "critical";
}

/**
 * Scheduler status: token refresh and zombie cleaner.
 */
export interface SchedulerItem {
  name: string;
  last_run_at: string | null;
  next_run_at: string | null;
  this_cycle_success: number;
  this_cycle_fail: number;
  pending_count: number;
  is_running: boolean;
}

export interface SchedulerStatusResponse {
  token_refresh: SchedulerItem;
  zombie_cleaner: SchedulerItem;
}

/**
 * Card circuit breaker: blocked BIN list and events.
 */
export interface BreakerBin {
  bin: string;
  triggered_at: string;
  fail_count: number;
  affected_card_count: number;
}

export interface BreakerEvent {
  id: number;
  bin: string;
  card_id: number;
  fail_reason: string;
  timestamp: string;
}

export interface CardBreakerStatus {
  blocked_bins: BreakerBin[];
  recent_events: BreakerEvent[];
  total_blocked: number;
}

export const monitorApi = {
  /** Redis 队列状态 */
  getQueueStats: async (): Promise<QueueStatsResponse> => {
    const res = await apiClient.get<ApiResponse<QueueStatsResponse>>(
      "/api/v1/tasks/queue/stats"
    );
    return res.data.data!;
  },

  /** 调度器运行状态 */
  getSchedulerStatus: async (): Promise<SchedulerStatusResponse> => {
    const res = await apiClient.get<ApiResponse<SchedulerStatusResponse>>(
      "/api/v1/monitor/schedulers"
    );
    return res.data.data!;
  },

  /** Card 熔断器状态 */
  getCardBreakerStatus: async (): Promise<CardBreakerStatus> => {
    const res = await apiClient.get<ApiResponse<CardBreakerStatus>>(
      "/api/v1/card-breaker/status"
    );
    return res.data.data!;
  },

  /** 重置指定 BIN 的熔断封锁 */
  resetCardBreaker: async (bin: string): Promise<void> => {
    await apiClient.post(`/api/v1/card-breaker/reset`, { bin });
  },
};
