"""Add sub_status and step_detail fields to task_logs

Revision ID: 0006
Revises: 0005
Create Date: 2026-04-10 00:00:00.000000

Phase 3 Task 2: 权益策略分发与状态机串联

新增字段：
  - sub_status: 子状态 (BINDING_CARD / CARD_BOUND / CARD_REJECTED /
              APPLYING_PROMO / PROMO_APPLIED)
  - step_detail: 当前步骤描述 (用于调试和状态追踪)

用于支持 GETTING_PRO_OR_BINDING 阶段的细粒度状态管理和调试。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "task_logs",
        sa.Column(
            "sub_status",
            sa.String(32),
            nullable=True,
            comment="子状态 (BINDING_CARD / CARD_BOUND / CARD_REJECTED / "
            "APPLYING_PROMO / PROMO_APPLIED)",
        ),
    )
    op.add_column(
        "task_logs",
        sa.Column(
            "step_detail",
            sa.String(256),
            nullable=True,
            comment="当前步骤描述 (用于调试和状态追踪)",
        ),
    )
    # 新增状态值（数据库层面无约束，仅应用层枚举限制）
    op.create_index(
        "ix_task_logs_sub_status",
        "task_logs",
        ["sub_status"],
        unique=False,
        postgresql_where=sa.text("sub_status IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_task_logs_sub_status",
        table_name="task_logs",
        postgresql_where=sa.text("sub_status IS NOT NULL"),
    )
    op.drop_column("task_logs", "step_detail")
    op.drop_column("task_logs", "sub_status")
