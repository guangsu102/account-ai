// ============================================================
// Platform
// ============================================================
export interface PlatformConfig {
  id: number;
  platform_key: string;
  name: string;
  status: string;
  captcha_type: string;
  upgrade_strategy: string;
  promo_code: string | null;
  mail_sender: string | null;
}

// ============================================================
// Pool Config
// ============================================================
export interface PoolConfig {
  platform_id: number;
  platform_key: string;
  name: string;
  status: string;
  pool_min_size: number;
  pool_max_size: number;
  pool_batch_size: number;
  pool_interval_seconds: number;
  pool_enabled: boolean;
  last_replenishment_at: string | null;
  replenish_success_count: number;
  replenish_fail_count: number;
  created_at: string;
  updated_at: string;
}

export interface CursorPoolStats {
  total: number;
  healthy: number;
  rate_limited: number;
  exhausted: number;
  total_credit_remaining: number;
  avg_health_score: number;
}

export interface WindsurfPoolStats {
  total: number;
  healthy: number;
  banned: number;
  quota_exhausted: number;
  avg_health_score: number;
  total_daily_used: number;
  total_daily_limit: number;
  total_weekly_used: number;
  total_weekly_limit: number;
}

export interface PoolStatsResponse {
  platform_id: number;
  platform_key: string;
  pool_size: number;
  pool_min_size: number;
  pool_max_size: number;
  pool_enabled: boolean;
  need_replenishment: boolean;
  total_accounts: number;
  healthy_ratio: number;
  last_replenishment_at: string | null;
  replenish_success_count: number;
  replenish_fail_count: number;
  created_at: string;
}

// ============================================================
// Account
// ============================================================
export interface Account {
  id: number;
  platform_id: number;
  email: string;
  account_level: string;
  trial_end_date: string | null;
  status: string;
  delivered_at: string | null;
  delivered_to: string | null;
  created_at: string;
}

export interface AccountListResponse {
  total: number;
  accounts: Account[];
}

export interface ApiResponse<T = unknown> {
  code: number;
  message: string;
  data: T;
}

// ============================================================
// Cursor Account Pool Item (detail row)
// ============================================================
export interface CursorPoolItem {
  id: number;
  account_id: number;
  machine_id: string;
  token_imported_at: string;
  token_expires_at: string;
  health_score: number;
  credit_base: number;
  credit_remaining: number;
  credit_total_spent: number;
  credit_overage_pct: number;
  consecutive_failures: number;
  rate_limit_until: string | null;
  last_used_at: string | null;
  last_success_at: string | null;
  created_at: string;
  account?: Account;
}

// ============================================================
// Windsurf Account Pool Item (detail row)
// ============================================================
export interface WindsurfPoolItem {
  id: number;
  account_id: number;
  tier: string;
  health_score: number;
  consecutive_failures: number;
  daily_tokens_used: number;
  weekly_tokens_used: number;
  last_used_at: string | null;
  last_success_at: string | null;
  created_at: string;
  account?: Account;
}

// ============================================================
// Credit Card
// ============================================================
export interface CreditCard {
  id: number;
  card_bin: string;
  last_four: string;
  expiry_month: number;
  expiry_year: number;
  cardholder_name: string;
  billing_zip: string;
  billing_country: string;
  status: string;
  fail_count: number;
  source: string;
  valid_from: string;
  expires_at: string;
  created_at: string;
  updated_at: string;
}

export interface CreditCardListResponse {
  total: number;
  available_count: number;
  in_use_count: number;
  used_count: number;
  blocked_count: number;
  cards: CreditCard[];
}

// ============================================================
// Email Asset
// ============================================================
export interface EmailAsset {
  id: number;
  email: string;
  imap_host: string;
  imap_port: number;
  platform_key: string | null;
  proxy_url: string | null;
  status: string;
  fail_count: number;
  assigned_at: string | null;
  last_used_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface EmailAssetListResponse {
  total: number;
  available_count: number;
  assigned_count: number;
  in_use_count: number;
  exhausted_count: number;
  emails: EmailAsset[];
}

// ============================================================
// Task
// ============================================================
export interface TaskLog {
  id: number;
  platform_id: number;
  status: string;
  sub_status: string | null;
  step_detail: string | null;
  source: string | null;
  error_message: string | null;
  screenshot_base64: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  email_asset_id: number | null;
  account_id: number | null;
  retry_count?: number;
}

export interface TaskListResponse {
  total: number;
  tasks: TaskLog[];
}

// ============================================================
// Dashboard overview aggregate
// ============================================================
export interface DashboardStats {
  cursor: CursorPoolStats;
  windsurf: WindsurfPoolStats;
  pool_configs: PoolConfig[];
  recent_tasks: TaskLog[];
}

// ============================================================
// Monitor — Queue & Scheduler (Batch 3)
// ============================================================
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

// ============================================================
// Replenish history (Batch 4)
// Note: ReplenishHistoryItem is defined in api/replenish.ts
// ============================================================
export interface ReplenishHistoryItem {
  task_id: number;
  status: string;
  source: string;
  created_at: string;
  finished_at: string | null;
  email_asset_id: number | null;
  account_id: number | null;
  error_message: string | null;
}

export interface ReplenishHistoryResponse {
  total: number;
  items: ReplenishHistoryItem[];
}
