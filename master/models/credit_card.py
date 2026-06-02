"""信用卡资产数据模型.

一卡一账号，时效性约束 (valid_from ~ expires_at)。

属性扩展记录（Phase 3 / Task 4 信用卡分配链路）:
  - decrypt_card_info(): 解密卡号+CVV 用于注入 Worker 容器（容器销毁后自动消失）
  - source=VIRTUAL_CARD_API: 支持虚拟卡平台 API 对接
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from master.core.database import Base
from master.models.enums import CardSource, CreditCardStatus


@dataclass
class CardInfo:
    """信用卡明文信息（仅在容器内存中使用，不持久化）.

    用于传递给 Worker 容器填写信用卡表单。
    容器销毁后自动消失，敏感数据不落盘。
    """

    card_id: int
    card_number: str      # 完整卡号
    expiry_month: int     # MM
    expiry_year: int      # YYYY
    cvv: str             # 3-4 位
    cardholder_name: str
    billing_zip: str
    billing_country: str  # ISO 3166-1 alpha-2
    card_bin: str        # 前6位（用于日志，不传递到浏览器）
    last_four: str       # 后4位（用于日志）


class CreditCard(Base):
    """信用卡资产表.

    一卡一账号，时效性约束 (valid_from ~ expires_at)。

    Attributes:
        id: 主键
        card_number_encrypted: 加密后的完整卡号 (Fernet)
        card_bin: 卡头前6位 (风控熔断依据)
        last_four: 卡号后4位 (展示用)
        expiry_month: 有效期月 MM
        expiry_year: 有效期年 YYYY
        cvv_encrypted: 加密后的 CVV
        cardholder_name: 持卡人姓名
        billing_zip: 账单邮编
        billing_country: 账单国家 ISO code
        status: AVAILABLE / IN_USE / USED / BLOCKED
        fail_count: 同一 card_bin 下累计失败次数
        last_fail_at: 上次失败时间 (用于 BIN 熔断冷却)
        source: 来源: MANUAL / VIRTUAL_CARD_API
        external_id: 外部虚拟卡平台 ID
        valid_from: 生效时间
        expires_at: 过期时间 (通常为创建后 +1h)
        created_at: 创建时间
        updated_at: 更新时间
    """

    __tablename__ = "credit_cards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    card_number_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    card_bin: Mapped[str] = mapped_column(String(8), nullable=False, index=True)
    last_four: Mapped[str] = mapped_column(String(4), nullable=False)
    expiry_month: Mapped[int] = mapped_column(Integer, nullable=False)
    expiry_year: Mapped[int] = mapped_column(Integer, nullable=False)
    cvv_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    cardholder_name: Mapped[str] = mapped_column(String(255), nullable=False)
    billing_zip: Mapped[str] = mapped_column(String(20), nullable=False)
    billing_country: Mapped[str] = mapped_column(String(2), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        default=CreditCardStatus.AVAILABLE,
        nullable=False,
    )
    fail_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_fail_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    source: Mapped[str] = mapped_column(
        String(64),
        default=CardSource.MANUAL,
        nullable=False,
    )
    external_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_credit_cards_card_bin_status", "card_bin", "status"),
        Index("ix_credit_cards_status_expires", "status", "expires_at"),
    )

    def decrypt_card_info(self, fernet) -> CardInfo:
        """解密信用卡明文信息.

        Args:
            fernet: cryptography.fernet.Fernet 实例

        Returns:
            CardInfo: 信用卡明文数据（仅在容器内存中使用）
        """
        return CardInfo(
            card_id=self.id,
            card_number=fernet.decrypt(self.card_number_encrypted.encode()).decode(),
            expiry_month=self.expiry_month,
            expiry_year=self.expiry_year,
            cvv=fernet.decrypt(self.cvv_encrypted.encode()).decode(),
            cardholder_name=self.cardholder_name,
            billing_zip=self.billing_zip,
            billing_country=self.billing_country,
            card_bin=self.card_bin,
            last_four=self.last_four,
        )

    def __repr__(self) -> str:
        return (
            f"<CreditCard(id={self.id}, last_four={self.last_four}, "
            f"status={self.status}, source={self.source})>"
        )
