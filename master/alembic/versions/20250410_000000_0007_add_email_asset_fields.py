"""Add email_assets platform_key/proxy_url and account email_asset_id

Revision ID: 0007a
Revises: 0007
Create Date: 2026-04-10 00:00:00.000000

Phase 3 Task 4: 全量凭证自动提取

1. email_assets 表扩展：
   - platform_key: 平台标识（null=通用，支持 cursor/windsurf 专属邮箱）
   - proxy_url: 该邮箱对应的代理 URL（注册时使用）
   - assigned_at: 最近一次分配时间（用于轮询分配策略）

2. accounts 表扩展：
   - email_asset_id: FK → email_assets.id（关联使用的邮箱资产）

3. EmailAssetStatus 枚举扩展：
   - ASSIGNED: 已分配给某个任务（介于 AVAILABLE 和 IN_USE 之间）
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007a"
down_revision: Union[str, None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── email_assets 表扩展 ───────────────────────────
    op.add_column(
        "email_assets",
        sa.Column(
            "platform_key",
            sa.String(32),
            nullable=True,
            index=True,
            comment="平台标识（null=通用，如 cursor/windsurf）",
        ),
    )
    op.add_column(
        "email_assets",
        sa.Column(
            "proxy_url",
            sa.String(512),
            nullable=True,
            comment="该邮箱对应的代理 URL",
        ),
    )
    op.add_column(
        "email_assets",
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="最近一次分配时间",
        ),
    )
    # 复合索引：状态 + 平台、状态 + 分配时间
    op.create_index(
        "ix_email_assets_status_platform",
        "email_assets",
        ["status", "platform_key"],
        unique=False,
    )
    op.create_index(
        "ix_email_assets_status_assigned",
        "email_assets",
        ["status", "assigned_at"],
        unique=False,
    )

    # ── accounts 表扩展 ─────────────────────────────
    op.add_column(
        "accounts",
        sa.Column(
            "email_asset_id",
            sa.Integer(),
            sa.ForeignKey("email_assets.id", ondelete="RESTRICT"),
            nullable=True,
            comment="关联的邮箱资产 ID (Task 4)",
        ),
    )
    op.create_index(
        "ix_accounts_email_asset_id",
        "accounts",
        ["email_asset_id"],
        unique=False,
        postgresql_where=sa.text("email_asset_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_accounts_email_asset_id",
        table_name="accounts",
        postgresql_where=sa.text("email_asset_id IS NOT NULL"),
    )
    op.drop_column("accounts", "email_asset_id")
    op.drop_index("ix_email_assets_status_assigned", table_name="email_assets")
    op.drop_index("ix_email_assets_status_platform", table_name="email_assets")
    op.drop_column("email_assets", "assigned_at")
    op.drop_column("email_assets", "proxy_url")
    op.drop_column("email_assets", "platform_key")
