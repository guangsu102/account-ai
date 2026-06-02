"""Add credit management fields and user binding table

Revision ID: 0002
Revises: 0001
Create Date: 2025-04-10 00:00:00.000000

Phase 2.75 新增字段：
- cursor_account_pools: credit_base, credit_total_spent, credit_overage_pct,
  cycle_request_count, cycle_high_burn_count, cycle_low_burn_count
- 新增 cursor_user_bindings 表（会话亲和性）
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ============================================================
    # cursor_account_pools: 新增额度管理字段
    # ============================================================
    op.add_column(
        "cursor_account_pools",
        sa.Column("credit_base", sa.Integer(), nullable=False, server_default="2000"),
    )
    op.add_column(
        "cursor_account_pools",
        sa.Column("credit_total_spent", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "cursor_account_pools",
        sa.Column(
            "credit_overage_pct",
            sa.Numeric(precision=3, scale=2),
            nullable=False,
            server_default="0.50",
        ),
    )
    op.add_column(
        "cursor_account_pools",
        sa.Column("cycle_request_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "cursor_account_pools",
        sa.Column("cycle_high_burn_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "cursor_account_pools",
        sa.Column("cycle_low_burn_count", sa.Integer(), nullable=False, server_default="0"),
    )

    # ============================================================
    # cursor_user_bindings: 会话亲和性绑定表
    # ============================================================
    op.create_table(
        "cursor_user_bindings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(length=255), nullable=False),
        sa.Column("account_pool_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("unbind_reason", sa.String(length=128), nullable=True),
        sa.ForeignKeyConstraint(["account_pool_id"], ["cursor_account_pools.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_cursor_user_bindings_user_id",
        "cursor_user_bindings",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_cursor_user_bindings_user_account",
        "cursor_user_bindings",
        ["user_id", "account_pool_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_table("cursor_user_bindings")
    op.drop_column("cursor_account_pools", "cycle_low_burn_count")
    op.drop_column("cursor_account_pools", "cycle_high_burn_count")
    op.drop_column("cursor_account_pools", "cycle_request_count")
    op.drop_column("cursor_account_pools", "credit_overage_pct")
    op.drop_column("cursor_account_pools", "credit_total_spent")
    op.drop_column("cursor_account_pools", "credit_base")
