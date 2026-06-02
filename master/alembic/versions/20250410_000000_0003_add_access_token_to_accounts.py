"""Add access_token field to accounts table

Revision ID: 0003
Revises: 0002
Create Date: 2025-04-10 12:00:00.000000

Phase 2.75: cursor_proxy.py 需要从 Account 表读取 access_token，
通过 relationship 传给 CursorExecutor。

access_token 由 Worker 注册成功后从 Cursor 获取并上报，
格式为 Base64 字符串，由 Cursor 服务器生成。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column(
            "access_token",
            sa.Text(),
            nullable=True,
            comment="Cursor API access_token（由 Worker 注册成功后上报）",
        ),
    )
    op.add_column(
        "accounts",
        sa.Column(
            "access_token_imported_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="access_token 导入时间",
        ),
    )
    op.create_index(
        "ix_accounts_access_token",
        "accounts",
        ["access_token"],
        unique=False,
        postgresql_where=sa.text("access_token IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_accounts_access_token", table_name="accounts")
    op.drop_column("accounts", "access_token_imported_at")
    op.drop_column("accounts", "access_token")
