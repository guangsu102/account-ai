"""Add queue fields to task_logs

Revision ID: 0007
Revises: 0006
Create Date: 2026-04-10 00:00:00.000000

Phase 4 Task 1: 异步任务队列配置

新增字段：
  - container_id: Worker 容器 ID（用于追踪容器生命周期）
  - machine_id: Cursor 设备标识（仅 cursor 平台）
  - source: 任务来源 (manual / auto_replenish)

用于支持 Redis 异步队列的完整生命周期追踪。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007"
down_revision: Union[str, None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 容器 ID：Worker 容器启动后填充
    op.add_column(
        "task_logs",
        sa.Column(
            "container_id",
            sa.String(128),
            nullable=True,
            comment="Worker 容器 ID（用于追踪容器生命周期）",
        ),
    )
    # Cursor 设备标识
    op.add_column(
        "task_logs",
        sa.Column(
            "machine_id",
            sa.String(64),
            nullable=True,
            comment="Cursor 设备标识（CCS 协议必需参数）",
        ),
    )
    # 任务来源
    op.add_column(
        "task_logs",
        sa.Column(
            "source",
            sa.String(32),
            nullable=True,
            server_default="manual",
            comment="任务来源: manual=手动创建, auto_replenish=自动补号",
        ),
    )
    # 索引
    op.create_index(
        "ix_task_logs_container_id",
        "task_logs",
        ["container_id"],
        unique=False,
        postgresql_where=sa.text("container_id IS NOT NULL"),
    )
    op.create_index(
        "ix_task_logs_source",
        "task_logs",
        ["source"],
        unique=False,
        postgresql_where=sa.text("source IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_task_logs_source",
        table_name="task_logs",
        postgresql_where=sa.text("source IS NOT NULL"),
    )
    op.drop_index(
        "ix_task_logs_container_id",
        table_name="task_logs",
        postgresql_where=sa.text("container_id IS NOT NULL"),
    )
    op.drop_column("task_logs", "source")
    op.drop_column("task_logs", "machine_id")
    op.drop_column("task_logs", "container_id")
