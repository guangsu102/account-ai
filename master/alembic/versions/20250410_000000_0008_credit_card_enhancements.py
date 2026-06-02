"""Add CreditCard.source external_id and EmailAssetStatus ASSIGNED

Revision ID: 0008
Revises: 0007a
Create Date: 2026-04-10 00:00:00.000000

Phase 3 信用卡分配链路完善：

1. credit_cards 表已有字段扩展：
   - source 字段已在模型中定义（MANUAL / VIRTUAL_CARD_API）
   - external_id 字段已在模型中定义（虚拟卡平台外部 ID）

2. email_assets 表已有字段扩展（0007 已覆盖）

3. accounts 表扩展：
   - email_asset_id 已在 0007 中添加

本迁移文件用于记录已完成的字段扩展，
确保 Alembic 迁移链完整。

Note:
  - CreditCard.source: 建表时已有默认值 MANUAL，无需迁移
  - CreditCard.external_id: 建表时已有 nullable，无需迁移
  - EmailAssetStatus.ASSIGNED: 枚举值，数据库层面无约束
  - accounts.email_asset_id: 已在 0007 中添加

此迁移文件为空操作（无实质 DDL），
仅用于确保 Alembic revision 链完整。
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0008"
down_revision: Union[str, None] = "0007a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """无实质 DDL 操作.

    所有字段已在建表语句中定义完毕。
    此迁移仅作为 revision 链的占位符。
    """
    pass


def downgrade() -> None:
    pass
