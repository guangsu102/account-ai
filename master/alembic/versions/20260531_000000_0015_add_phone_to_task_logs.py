"""add phone field to task_logs

Revision ID: 20260531_000000_0015
Revises: 20260531_000000_0014
Create Date: 2026-05-31

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20260531_000000_0015'
down_revision = '20260531_000000_0014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 添加 phone 字段到 task_logs 表
    op.add_column(
        'task_logs',
        sa.Column('phone', sa.String(32), nullable=True, comment='手机号（含国际区号，用于代理归属地匹配）'),
    )


def downgrade() -> None:
    op.drop_column('task_logs', 'phone')