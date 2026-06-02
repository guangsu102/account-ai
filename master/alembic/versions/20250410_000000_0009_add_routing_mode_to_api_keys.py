"""Legacy API key routing mode migration placeholder.

Revision ID: 0009
Revises: 0008
Create Date: 2026-04-10 00:00:00.000000

Customer API key routing is handled by New-API and channel services in V2.
This no-op revision preserves the Alembic chain for existing deployments.
"""

from typing import Sequence, Union


revision: str = "0009"
down_revision: Union[str, None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
