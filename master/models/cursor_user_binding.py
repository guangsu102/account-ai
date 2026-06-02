"""Cursor 用户会话亲和性绑定表.

记录 user_id → account_pool_id 的固定路由关系，
实现同一用户尽量路由到同一账号的会话亲和性。
"""

from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from master.core.database import Base


class CursorUserBinding(Base):
    """用户-账号亲和性绑定表.

    同一 user_id 的请求尽量路由到同一个 account_pool_id，
    除非该账号不可用（禁用/过期/耗尽），则自动解绑重新选号。

    Attributes:
        id: 主键
        user_id: 调用方用户标识（来自 API Key 关联或直接传入）
        account_pool_id: 绑定的 Cursor 账号池 ID
        created_at: 首次绑定时间
        updated_at: 最后更新时间
        unbind_reason: 解绑原因（可选，记录最近一次解绑原因）
    """

    __tablename__ = "cursor_user_bindings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    account_pool_id: Mapped[int] = mapped_column(
        ForeignKey("cursor_account_pools.id", ondelete="CASCADE"),
        nullable=False,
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
    unbind_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)

    __table_args__ = (
        Index("ix_cursor_user_bindings_user_account", "user_id", "account_pool_id", unique=True),
    )

    account_pool: Mapped["CursorAccountPool"] = relationship(
        "CursorAccountPool",
        back_populates="user_bindings",
        lazy="joined",
    )

    def is_active(self) -> bool:
        """判断绑定是否仍有效（account_pool 处于健康可用状态）。"""
        pool = self.account_pool
        if pool is None:
            return False
        if pool.health_score <= 0:
            return False
        if pool.consecutive_failures >= 5:
            return False
        return True

    def unbind(self, reason: str) -> None:
        """主动解绑，记录原因。"""
        self.unbind_reason = reason
        self.updated_at = datetime.now(UTC)

    def __repr__(self) -> str:
        return (
            f"<CursorUserBinding(id={self.id}, user_id={self.user_id}, "
            f"account_pool_id={self.account_pool_id}, active={self.is_active()})>"
        )
