"""邮箱资产数据模型.

用于接收注册验证码的邮箱账号管理。

属性扩展记录（Phase 3 / Task 4）:
  - email_password: 加密存储 (Fernet)，Worker 端解密使用
  - platform_key: 支持按平台分配（如 cursor 专属邮箱）
  - proxy_url: 该邮箱对应的代理 IP（注册时使用）
  - assigned_at: 最近分配时间（用于轮询分配策略）
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from master.core.database import Base
from master.models.enums import EmailAssetStatus


class EmailAsset(Base):
    """邮箱资产表.

    存储用于接收注册验证码的邮箱账号。

    Attributes:
        id: 主键
        email: 邮箱地址 (唯一)
        email_password_encrypted: 加密后的密码 (Fernet，对应 Fernet 解密后为明文邮箱密码)
        imap_host: IMAP 服务器地址
        imap_port: IMAP 端口，默认 993
        platform_key: 平台标识（可选，null=通用平台）
        proxy_url: 该邮箱对应的 HTTP/SOCKS5 代理 URL
        status: 状态: AVAILABLE / ASSIGNED / IN_USE / EXHAUSTED
        fail_count: 连续失败次数
        assigned_at: 最近一次分配时间（用于轮询分配策略）
        last_used_at: 上次使用时间
        created_at: 创建时间
        updated_at: 更新时间
    """

    __tablename__ = "email_assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
        index=True,
    )
    email_password_encrypted: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
        comment="Fernet 加密后的邮箱密码",
    )
    imap_host: Mapped[str] = mapped_column(String(255), nullable=False)
    imap_port: Mapped[int] = mapped_column(Integer, default=993, nullable=False)
    # ── Task 4 新增字段 ────────────────────────────────
    platform_key: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        index=True,
        comment="平台标识（null=通用，如 cursor/windsurf）",
    )
    proxy_url: Mapped[str | None] = mapped_column(
        String(512),
        nullable=True,
        comment="该邮箱对应的代理 URL",
    )
    status: Mapped[str] = mapped_column(
        String(32),
        default=EmailAssetStatus.AVAILABLE,
        nullable=False,
    )
    fail_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    assigned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="最近一次分配时间",
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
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
        Index("ix_email_assets_status_platform", "status", "platform_key"),
        Index("ix_email_assets_status_assigned", "status", "assigned_at"),
    )

    def decrypt_password(self, fernet) -> str:
        """解密邮箱密码.

        Args:
            fernet: cryptography.fernet.Fernet 实例

        Returns:
            解密后的明文邮箱密码
        """
        return fernet.decrypt(self.email_password_encrypted.encode()).decode()

    def __repr__(self) -> str:
        return (
            f"<EmailAsset(id={self.id}, email={self.email}, "
            f"status={self.status}, platform={self.platform_key})>"
        )
