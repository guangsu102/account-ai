"""Normalize legacy QUEUED task statuses.

Revision ID: 0012
Revises: 0011
Create Date: 2026-05-26 00:00:00.000000

历史版本曾在 task_logs.status 中写入 QUEUED，但它并不是正式任务状态机的一部分。
本迁移将存量脏数据统一回收为 PENDING，避免后续状态流转与枚举校验继续出错。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0012"
down_revision: Union[str, None] = "0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        sa.text(
            """
            UPDATE task_logs
            SET status = 'PENDING'
            WHERE status = 'QUEUED'
            """
        )
    )


def downgrade() -> None:
    # 无法可靠区分这些 PENDING 是否由本迁移从 QUEUED 归一而来，因此不回写。
    pass
