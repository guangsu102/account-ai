"""Add pool management fields to platform_configs table

Revision ID: 0004
Revises: 0003
Create Date: 2026-04-10 00:00:00.000000

Phase 7 Task 1: 平台池配置 CRUD 接口

为 platform_configs 表追加 5 个运行时池管理字段：
- pool_min_size: 池最小保持数量
- pool_max_size: 池最大容量
- pool_batch_size: 每次补号批次量
- pool_interval_seconds: 自动补号间隔（秒）
- pool_enabled: 是否启用自动补号
- last_replenishment_at: 最后补号时间（由应用层写入）

这 5 个字段使 PlatformConfig 从"注册配置"扩展为"注册+运行时"双用途配置表。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 追加池管理字段（均允许 NULL，使用服务端默认值）
    op.add_column(
        "platform_configs",
        sa.Column(
            "pool_min_size",
            sa.Integer(),
            nullable=False,
            server_default="5",
            comment="池最小保持数量，低于此值触发自动补号",
        ),
    )
    op.add_column(
        "platform_configs",
        sa.Column(
            "pool_max_size",
            sa.Integer(),
            nullable=False,
            server_default="50",
            comment="池最大容量，达到此值停止补号",
        ),
    )
    op.add_column(
        "platform_configs",
        sa.Column(
            "pool_batch_size",
            sa.Integer(),
            nullable=False,
            server_default="3",
            comment="每次补号批次量",
        ),
    )
    op.add_column(
        "platform_configs",
        sa.Column(
            "pool_interval_seconds",
            sa.Integer(),
            nullable=False,
            server_default="300",
            comment="自动补号间隔（秒），防止频繁补号",
        ),
    )
    op.add_column(
        "platform_configs",
        sa.Column(
            "pool_enabled",
            sa.Boolean(),
            nullable=False,
            server_default="true",
            comment="是否启用自动补号（手动关闭时设为 false）",
        ),
    )
    op.add_column(
        "platform_configs",
        sa.Column(
            "last_replenishment_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="最后补号时间（由应用层更新）",
        ),
    )


def downgrade() -> None:
    op.drop_column("platform_configs", "last_replenishment_at")
    op.drop_column("platform_configs", "pool_enabled")
    op.drop_column("platform_configs", "pool_interval_seconds")
    op.drop_column("platform_configs", "pool_batch_size")
    op.drop_column("platform_configs", "pool_max_size")
    op.drop_column("platform_configs", "pool_min_size")
