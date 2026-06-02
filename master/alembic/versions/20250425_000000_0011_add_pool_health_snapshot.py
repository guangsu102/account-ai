"""Add pool health snapshot table.

Revision ID: 0011
Revises: 0010
Create Date: 2026-04-25 14:57:00.000000

存储账号池每日健康分快照，供 Dashboard 趋势图展示真实数据。

快照由 PoolHealthSnapshotScheduler 每小时执行一次。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0011"
down_revision: Union[str, None] = "0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pool_health_snapshots",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "platform_key",
            sa.String(length=32),
            nullable=False,
            comment="平台标识: cursor / windsurf",
        ),
        sa.Column(
            "snapshot_date",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="快照日期（北京时间零点）",
        ),
        sa.Column(
            "snapshot_hour",
            sa.Integer(),
            nullable=False,
            comment="快照小时（0-23）",
        ),
        sa.Column(
            "account_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="快照时刻账号总数",
        ),
        sa.Column(
            "healthy_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="健康账号数（health_score >= 80）",
        ),
        sa.Column(
            "avg_health_score",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="平均健康分（0-100）",
        ),
        sa.Column(
            "total_credit_remaining",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="Cursor 总剩余额度（美分）",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        "ix_pool_health_snapshots_platform_date",
        "pool_health_snapshots",
        ["platform_key", "snapshot_date"],
        unique=True,
    )
    op.create_index(
        "ix_pool_health_snapshots_created_at",
        "pool_health_snapshots",
        ["created_at"],
    )
    op.create_index(
        "ix_pool_health_snapshots_platform_key",
        "pool_health_snapshots",
        ["platform_key"],
    )


def downgrade() -> None:
    op.drop_table("pool_health_snapshots")
