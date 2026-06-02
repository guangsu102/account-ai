"""Webhook 发送日志数据模型."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from master.core.database import Base


class WebhookLog(Base):
    """Webhook 发送日志表.

    记录每次 Webhook 发送的结果，用于追踪和排查问题。

    Attributes:
        id: 主键
        task_id: 关联的任务 ID
        webhook_url: Webhook URL
        status_code: HTTP 响应状态码
        success: 是否成功
        error_message: 错误信息
        retry_count: 重试次数
        created_at: 创建时间
    """

    __tablename__ = "webhook_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[int | None] = mapped_column(
        ForeignKey("task_logs.id", ondelete="SET NULL"),
        nullable=True,
    )
    webhook_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    success: Mapped[bool] = mapped_column(
        Integer,
        default=False,
        nullable=False,
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_webhook_logs_task_id", "task_id"),
        Index("ix_webhook_logs_created_at", "created_at"),
    )

    def __repr__(self) -> str:
        return f"<WebhookLog(id={self.id}, task_id={self.task_id}, success={self.success})>"
