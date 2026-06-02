"""Cursor 成品账号运营池数据模型.

负责 Cursor 账号的 CCS 协议运营元数据管理。
凭证（access_token / machine_id 配对）由 Account 表持有，本表只存运营元数据。

Token 生命周期规则：
  - token_imported_at 记录 Token 导入时间
  - token_expires_at = imported + 24h
  - Token 刷新定时任务扫描 token_expires_at，提前触发 Worker 重新登录

额度体系（2025年6月改革后，基于美分）：
  - credit_base: 固定 2000 美分（$20，含试用期超额后实际可达 $30-40）
  - credit_remaining: 实时余额（可负数，表示超额消耗）
  - credit_total_spent: 累计已消耗总量
  - credit_overage_pct: 动态超额容忍百分比（初始 0.5，上限 1.0）
  - effective_limit = credit_base * (1 + overage_pct)
"""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from master.core.database import Base


class CursorAccountPool(Base):
    """Cursor 账号运营池表.

    通过 account_id 与 Account 表 1:1 关联，Account 是凭证唯一来源。

    Attributes:
        id: 主键
        account_id: 关联的成品账号 ID (FK -> accounts.id)，唯一约束确保 1:1
        machine_id: Cursor 专属机器标识，由 Master 在任务创建时生成 (32 位十六进制)，CCS 协议必需
        token_imported_at: Token 导入时间，用于计算 token_expires_at
        token_expires_at: Token 过期时间，Token 刷新任务扫描此字段
        health_score: 健康分 0~100，低于阈值触发封禁检测
        credit_remaining: 剩余请求配额（Cursor 有 credit 限制）
        consecutive_failures: 连续失败计数，连续 N 次失败触发账号熔断
        rate_limit_until: Rate Limit 冷却截止时间，到期前该账号不参与调度
        last_used_at: 最近一次 API 调用时间
        last_success_at: 最近一次成功调用时间（用于健康分恢复计算）
        created_at: 创建时间
        updated_at: 更新时间
    """

    __tablename__ = "cursor_account_pools"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    machine_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
        index=True,
    )
    token_imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    token_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    health_score: Mapped[int] = mapped_column(
        Integer,
        default=100,
        nullable=False,
    )
    # --- 额度体系（Phase 2.75 新增）---
    credit_base: Mapped[int] = mapped_column(
        Integer,
        default=2000,
        nullable=False,
    )
    credit_remaining: Mapped[int] = mapped_column(
        Integer,
        default=150,
        nullable=False,
    )
    credit_total_spent: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    credit_overage_pct: Mapped[float] = mapped_column(
        Numeric(precision=3, scale=2),
        default=Decimal("0.50"),
        nullable=False,
    )
    # --- 动态超额调整周期计数器 ---
    cycle_request_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    cycle_high_burn_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    cycle_low_burn_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    consecutive_failures: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    rate_limit_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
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
        Index("ix_cursor_pools_health_last_used", "health_score", "last_used_at"),
        Index("ix_cursor_pools_token_expires", "token_expires_at"),
        Index("ix_cursor_pools_rate_limit", "rate_limit_until"),
    )

    account: Mapped["Account"] = relationship(
        "Account",
        back_populates="cursor_pool",
        lazy="joined",
    )
    user_bindings: Mapped[list["CursorUserBinding"]] = relationship(
        "CursorUserBinding",
        back_populates="account_pool",
        lazy="selectin",
    )

    def effective_limit(self) -> float:
        """动态有效额度上限 = credit_base * (1 + overage_pct)。"""
        return float(self.credit_base) * (1.0 + float(self.credit_overage_pct))

    def trial_days_left(self) -> int:
        """剩余试用天数（无 trial_end_date 返回 14 天上限）。"""
        if not self.account or not self.account.trial_end_date:
            return 14
        delta = self.account.trial_end_date - datetime.now(UTC)
        return max(0, delta.days)

    def is_token_expired(self) -> bool:
        """判断 Token 是否已过期（提前 4h 视为过期，触发刷新）。"""
        threshold = datetime.now(UTC).timestamp() + 4 * 3600
        return self.token_expires_at.replace(tzinfo=UTC).timestamp() < threshold

    def is_rate_limited(self) -> bool:
        """判断账号是否处于 Rate Limit 冷却期。"""
        if self.rate_limit_until is None:
            return False
        return datetime.now(UTC) < self.rate_limit_until

    def is_healthy(self, fail_threshold: int = 5) -> bool:
        """判断账号是否健康可用。"""
        return (
            self.health_score > 0
            and self.consecutive_failures < fail_threshold
            and not self.is_rate_limited()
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

    def __repr__(self) -> str:
        return (
            f"<CursorAccountPool(id={self.id}, account_id={self.account_id}, "
            f"machine_id={self.machine_id}, health={self.health_score}, "
            f"credit={self.credit_remaining}/{int(self.effective_limit())})>"
        )


# SQLAlchemy relationship 使用字符串引用，无需在此文件导入 Account
