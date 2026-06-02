"""Legacy API key quota migration placeholder.

Revision ID: 0005
Revises: 0004
Create Date: 2026-04-10 00:00:00.000000

V2 delegates customer API keys, quota plans, and usage accounting to New-API.
This revision is kept as a no-op so existing Alembic chains remain valid.
"""

from typing import Sequence, Union


revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
