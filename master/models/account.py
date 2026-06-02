"""成品账号数据模型."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from master.core.database import Base
from master.models.enums import AccountLevel, AccountStatus


class Account(Base):
    """成品账号表.

    每个成品账号关联一个特定平台和一张唯一的信用卡，session + cookies 是核心交付资产。

    Attributes:
        id: 主键
        platform_id: 所属平台 ID (FK -> platform_configs.id)
        email: 成品账号邮箱
        password_encrypted: 加密后的密码 (Fernet)
        account_level: 账号等级 (FREE / PRO_TRIAL / PRO)
        session_cookies: Session Cookies (JSONB)
        local_storage: Local Storage (JSONB)
        trial_end_date: 试用到期时间
        status: AVAILABLE / DELIVERED / BANNED / EXPIRED
        credit_card_id: 关联的信用卡 ID (唯一, 一卡一账号)
        task_log_id: 关联的任务记录 ID
        delivered_at: 交付时间
        delivered_to: 交付对象 (API Key / 客户ID)
        created_at: 创建时间
        updated_at: 更新时间
    """

    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    platform_id: Mapped[int] = mapped_column(
        ForeignKey("platform_configs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    password_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    account_level: Mapped[str] = mapped_column(
        String(32),
        default=AccountLevel.FREE,
        nullable=False,
    )
    session_cookies: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    local_storage: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    trial_end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        default=AccountStatus.AVAILABLE,
        nullable=False,
    )
    credit_card_id: Mapped[int | None] = mapped_column(
        ForeignKey("credit_cards.id", ondelete="RESTRICT"),
        nullable=True,
        unique=True,
    )
    email_asset_id: Mapped[int | None] = mapped_column(
        ForeignKey("email_assets.id", ondelete="RESTRICT"),
        nullable=True,
        comment="关联的邮箱资产 ID (Task 4)",
    )
    task_log_id: Mapped[int | None] = mapped_column(
        ForeignKey("task_logs.id", ondelete="RESTRICT"),
        nullable=True,
    )
    # --- CCS 协议凭证 (Phase 2.75) ---
    access_token: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        index=True,
        comment="Cursor API access_token（由 Worker 注册成功后上报）",
    )
    access_token_imported_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="access_token 导入时间",
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_to: Mapped[str | None] = mapped_column(String(255), nullable=True)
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
        Index("ix_accounts_status", "status"),
        Index("ix_accounts_platform_id", "platform_id"),
        Index("ix_accounts_credit_card_id", "credit_card_id", unique=True),
    )

    def __repr__(self) -> str:
        return f"<Account(id={self.id}, email={self.email}, status={self.status})>"

    # ── 平台专属运营池反向关系（1:1 或可选）─────────────────────────
    cursor_pool: Mapped["CursorAccountPool | None"] = relationship(
        "CursorAccountPool",
        back_populates="account",
        lazy="selectin",
    )
    windsurf_pool: Mapped["WindsurfAccountPool | None"] = relationship(
        "WindsurfAccountPool",
        back_populates="account",
        lazy="selectin",
    )


# 避免循环导入：仅在文件底部引用类型注解
from master.models.cursor_account_pool import CursorAccountPool  # noqa: F401
from master.models.windsurf_account_pool import WindsurfAccountPool  # noqa: F401
