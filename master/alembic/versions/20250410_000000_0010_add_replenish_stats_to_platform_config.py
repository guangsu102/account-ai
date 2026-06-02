"""Add replenish stats to platform_configs table.

Revision ID: 0010
Revises: 0009
Create Date: 2026-04-24 00:00:00.000000

Phase 9: 自动账号池补充

为 platform_configs 表新增补号统计字段：
  - replenish_success_count: 累计补号成功次数
  - replenish_fail_count: 累计补号失败次数

这两个字段由 callback.py 的 _handle_success() 在任务成功时递增。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0010"
down_revision: Union[str, None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "platform_configs",
        sa.Column(
            "replenish_success_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "platform_configs",
        sa.Column(
            "replenish_fail_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.create_index(
        "ix_platform_configs_replenish_stats",
        "platform_configs",
        ["replenish_success_count", "replenish_fail_count"],
    )


def downgrade() -> None:
    op.drop_index("ix_platform_configs_replenish_stats", "platform_configs")
    op.drop_column("platform_configs", "replenish_fail_count")
    op.drop_column("platform_configs", "replenish_success_count")
