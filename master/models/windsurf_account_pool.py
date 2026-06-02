"""Windsurf 成品账号运营池数据模型.

负责 Windsurf 账号的 REST API 运营元数据管理。
凭证（access_token）由 Account 表持有，本表只存运营元数据。

Windsurf Quota 体系（2026年3月新版）：
  - 每日配额（Daily Quota）：UTC 00:00 重置，每日 > 每周/7
  - 每周配额（Weekly Quota）：UTC 00:00 Monday 重置
  - 免费模型（SW-1.5）：不限量，不消耗配额
  - 超额使用（Extra Usage）：按 API 列表价计费，不封号

与 CursorAccountPool 的差异：
  - 无 machine_id（Windsurf Token 即身份，无需额外机器标识）
  - 无 token_expires_at（Windsurf Token 无固定 24h 过期机制）
  - 有每日/每周配额追踪字段（quota_remaining）
  - 有账号等级字段（tier: free/pro/max）
"""

from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from master.core.database import Base


# Windsurf 账号等级（对应订阅计划）
class WindsurfTier:
    FREE = "free"
    PRO = "pro"
    MAX = "max"
    TEAMS = "teams"


# 各等级每日/每周配额上限（token 单位，0 = 无限制/免费模型）
# 注意：Windsurf 官方未公开具体数值，以下为估算值，需实测后修正
TIER_QUOTA_LIMITS: dict[str, tuple[int, int]] = {
    WindsurfTier.FREE: (0, 0),      # 免费账号：仅 SW-1.5 免费，无 premium 配额
    WindsurfTier.PRO: (1_000_000, 5_000_000),    # Pro: ~100万/天, ~500万/周
    WindsurfTier.MAX: (5_000_000, 25_000_000),   # Max: ~500万/天, ~2500万/周
    WindsurfTier.TEAMS: (1_000_000, 5_000_000),  # Teams: 同 Pro 级别
}


class WindsurfAccountPool(Base):
    """Windsurf 账号运营池表.

    通过 account_id 与 Account 表 1:1 关联，Account 是凭证唯一来源。

    Attributes:
        id: 主键
        account_id: 关联的成品账号 ID (FK -> accounts.id)，唯一约束确保 1:1
        tier: 账号订阅等级（free/pro/max/teams）
        health_score: 健康分 0~100，低于阈值触发账号熔断检测
        consecutive_failures: 连续失败计数，连续 N 次失败触发账号熔断
        daily_tokens_used: 今日已消耗 token 数（UTC 00:00 重置）
        weekly_tokens_used: 本周已消耗 token 数（UTC 00:00 Monday 重置）
        daily_quota_remaining: 每日剩余配额（计算属性）
        weekly_quota_remaining: 每周剩余配额（计算属性）
        is_quota_exhausted: 配额是否耗尽（daily + weekly 都用光）
        quota_reset_at: 配额重置时间（下次 UTC 00:00 或 00:00 Monday）
        last_used_at: 最近一次 API 调用时间
        last_success_at: 最近一次成功调用时间（用于健康分恢复计算）
        created_at: 创建时间
        updated_at: 更新时间
    """

    __tablename__ = "windsurf_account_pools"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    tier: Mapped[str] = mapped_column(
        String(16),
        default=WindsurfTier.PRO,
        nullable=False,
    )
    health_score: Mapped[int] = mapped_column(
        Integer,
        default=100,
        nullable=False,
    )
    consecutive_failures: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    daily_tokens_used: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    weekly_tokens_used: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    # --- 方案A：注册时设备指纹（Phase 1）---
    registration_proxy_endpoint: Mapped[str | None] = mapped_column(
        String(512),
        nullable=True,
        comment="注册时使用的代理端点（如 socks5://user:pass@host:port）",
    )
    registration_user_agent: Mapped[str | None] = mapped_column(
        String(512),
        nullable=True,
        comment="注册时的浏览器 User-Agent",
    )
    registration_viewport: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        comment="注册时的视口尺寸（如 1920x1080）",
    )
    registration_screen_resolution: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        comment="注册时的屏幕分辨率",
    )
    registration_timezone: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="注册时的时区（如 America/New_York）",
    )
    registration_language: Mapped[str | None] = mapped_column(
        String(16),
        nullable=True,
        comment="注册时的语言（如 en-US）",
    )
    registration_platform: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        comment="注册时的平台标识（Win32/MacIntel/Linux x86_64）",
    )
    registration_webgl_vendor: Mapped[str | None] = mapped_column(
        String(256),
        nullable=True,
        comment="注册时的 WebGL 厂商",
    )
    registration_webgl_renderer: Mapped[str | None] = mapped_column(
        String(256),
        nullable=True,
        comment="注册时的 WebGL 渲染器",
    )
    registration_canvas_fingerprint: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="注册时的 Canvas 指纹（SHA256 哈希）",
    )
    registration_fonts: Mapped[str | None] = mapped_column(
        String(2048),
        nullable=True,
        comment="注册时的字体列表（JSON 数组字符串）",
    )
    registration_plugins: Mapped[str | None] = mapped_column(
        String(2048),
        nullable=True,
        comment="注册时的插件列表（JSON 数组字符串）",
    )
    registration_hardware_concurrency: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="注册时的 CPU 逻辑核心数",
    )
    registration_device_memory: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="注册时的设备内存（GB）",
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_success_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_windsurf_pools_health_last_used", "health_score", "last_used_at"),
        Index("ix_windsurf_pools_tier_quota", "tier", "daily_tokens_used"),
    )

    account: Mapped["Account"] = relationship(
        "Account",
        back_populates="windsurf_pool",
        lazy="joined",
    )

    def daily_quota_limit(self) -> int:
        """该账号每日配额上限（token）。"""
        return TIER_QUOTA_LIMITS.get(self.tier, (0, 0))[0]

    def weekly_quota_limit(self) -> int:
        """该账号每周配额上限（token）。"""
        return TIER_QUOTA_LIMITS.get(self.tier, (0, 0))[1]

    def daily_quota_remaining(self) -> int:
        """每日剩余配额（token）。"""
        limit = self.daily_quota_limit()
        if limit == 0:
            return 0  # 免费账号无 premium 配额
        return max(0, limit - self.daily_tokens_used)

    def weekly_quota_remaining(self) -> int:
        """每周剩余配额（token）。"""
        limit = self.weekly_quota_limit()
        if limit == 0:
            return 0  # 免费账号无 premium 配额
        return max(0, limit - self.weekly_tokens_used)

    def is_quota_exhausted(self) -> bool:
        """配额是否耗尽（daily + weekly 都用光，free 账号除外）。"""
        if self.tier == WindsurfTier.FREE:
            return False  # Free 账号用 SW-1.5 免费模型，无 premium 配额限制
        return self.daily_quota_remaining() <= 0 and self.weekly_quota_remaining() <= 0

    def is_healthy(self, fail_threshold: int = 5) -> bool:
        """判断账号是否健康可用（健康分足够 + 未被熔断 + 配额未耗尽）。"""
        return (
            self.health_score > 0
            and self.consecutive_failures < fail_threshold
            and not self.is_quota_exhausted()
        )

    def mark_success(self) -> None:
        """标记一次成功调用，更新健康分与时间戳。"""
        now = datetime.now(UTC)
        self.last_success_at = now
        self.last_used_at = now
        if self.consecutive_failures > 0:
            self.consecutive_failures = 0
        if self.health_score < 100:
            self.health_score = min(100, self.health_score + 5)

    def mark_failure(self, fail_threshold: int = 5) -> None:
        """标记一次失败调用，累加失败计数，触发封禁检测。"""
        now = datetime.now(UTC)
        self.last_used_at = now
        self.consecutive_failures += 1
        if self.health_score > 0:
            self.health_score = max(0, self.health_score - 15)
        if self.consecutive_failures >= fail_threshold:
            self.health_score = 0

    def consume_quota(self, tokens: int) -> None:
        """消费配额 token。

        Args:
            tokens: 本次请求消耗的 token 数量
        """
        if tokens <= 0:
            return
        self.daily_tokens_used += tokens
        self.weekly_tokens_used += tokens

    def reset_daily_quota(self) -> None:
        """重置每日配额（UTC 00:00 调用）。"""
        self.daily_tokens_used = 0

    def reset_weekly_quota(self) -> None:
        """重置每周配额（UTC 00:00 Monday 调用）。"""
        self.weekly_tokens_used = 0

    def __repr__(self) -> str:
        return (
            f"<WindsurfAccountPool(id={self.id}, account_id={self.account_id}, "
            f"tier={self.tier}, health={self.health_score}, "
            f"daily_remaining={self.daily_quota_remaining()}, "
            f"weekly_remaining={self.weekly_quota_remaining()})>"
        )


# SQLAlchemy relationship 使用字符串引用，无需在此文件导入 Account
