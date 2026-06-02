"""任务流水数据模型."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from master.core.database import Base
from master.models.enums import TaskStatus


class TaskLog(Base):
    """任务流水表.

    记录每一次注册任务的完整生命周期，包含 Worker 崩溃时的截图上报。

    Attributes:
        id: 主键
        status: 当前任务状态
        email_asset_id: 使用的邮箱资产 ID
        credit_card_id: 使用的信用卡 ID
        phone: 手机号（含国际区号，用于代理归属地匹配）
        creation_ip: 创建账号时的出口 IP (代理 IP 痕迹留存)
        proxy_country: 代理 IP 归属国 ISO code
        account_id: 成功后关联的成品账号 ID
        error_message: 失败原因 (详细)
        screenshot_base64: 崩溃时截图 (Base64)
        retry_count: 重试次数
        webhook_url: 结果回调地址
        started_at: 任务开始时间
        finished_at: 任务结束时间
        created_at: 创建时间
        updated_at: 更新时间
    """

    __tablename__ = "task_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    platform_id: Mapped[int] = mapped_column(
        ForeignKey("platform_configs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        default=TaskStatus.PENDING,
        nullable=False,
    )
    email_asset_id: Mapped[int | None] = mapped_column(
        ForeignKey("email_assets.id", ondelete="SET NULL"),
        nullable=True,
    )
    credit_card_id: Mapped[int | None] = mapped_column(
        ForeignKey("credit_cards.id", ondelete="SET NULL"),
        nullable=True,
    )
    phone: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        comment="手机号（含国际区号，用于代理归属地匹配）",
    )
    creation_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    proxy_country: Mapped[str | None] = mapped_column(String(2), nullable=True)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    screenshot_base64: Mapped[str | None] = mapped_column(Text, nullable=True)
    sub_status: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        comment="子状态 (BINDING_CARD / CARD_BOUND / CARD_REJECTED / APPLYING_PROMO / PROMO_APPLIED)",
    )
    step_detail: Mapped[str | None] = mapped_column(
        String(256),
        nullable=True,
        comment="当前步骤描述 (用于调试和状态追踪)",
    )
    container_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment="Worker 容器 ID（用于追踪容器生命周期）",
    )
    machine_id: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="Cursor 设备标识（CCS 协议必需参数）",
    )
    source: Mapped[str | None] = mapped_column(
        String(32),
        server_default="manual",
        nullable=True,
        comment="任务来源: manual=手动创建, auto_replenish=自动补号",
    )
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    webhook_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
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
        Index("ix_task_logs_status_started_at", "status", "started_at"),
        Index("ix_task_logs_platform_id", "platform_id"),
        Index("ix_task_logs_email_asset_id", "email_asset_id"),
        Index("ix_task_logs_credit_card_id", "credit_card_id"),
    )

    def __repr__(self) -> str:
        return f"<TaskLog(id={self.id}, status={self.status}, started_at={self.started_at})>"
