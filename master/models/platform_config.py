"""平台配置数据模型.

定义每个支持平台的注册参数、验证码类型、权益获取策略。
所有账号和任务均通过 platform_id 关联到具体平台。
"""

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from master.core.database import Base
from master.models.enums import CaptchaType, PlatformStatus, UpgradeStrategy


class PlatformConfig(Base):
    """平台配置表.

    多平台架构的核心主表。每个 AI 平台在这里注册自己的配置，
    Account 和 TaskLog 通过 platform_id FK 关联本表。

    Attributes:
        id: 主键
        platform_key: 平台唯一标识，如 "cursor", "windsurf" (用于 API 参数)
        name: 平台显示名称，如 "Cursor AI", "Windsurf"
        status: ENABLED / DISABLED
        register_url: 注册页面 URL
        captcha_type: 验证码类型 (TURNSTILE / RECAPTCHA / HCAPTCHA / IMAGE / NONE)
        upgrade_strategy: 权益获取策略 (REQUIRE_CARD / PROMO_CODE / NONE)
        captcha_api_key: 该平台专属的打码平台 API Key (可选，覆盖全局)
        mail_sender: 邮箱发件人特征 (用于 IMAP 过滤，如 noreply@cursor.com)
        mail_keyword: 验证码邮件关键词 (如 "Your verification code is")
        promo_code: 该平台的邀请码 (PROMO_CODE 策略时使用)
        rpa_script_path: RPA 脚本路径 (如 "worker/bot/plugins/cursor_bot.py")
        extra_config: 平台特殊配置 (JSONB，如代理地区要求等)
        created_at: 创建时间
        updated_at: 更新时间
    """

    __tablename__ = "platform_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    platform_key: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16),
        default=PlatformStatus.ENABLED,
        nullable=False,
    )
    register_url: Mapped[str] = mapped_column(String(512), nullable=False)
    captcha_type: Mapped[str] = mapped_column(
        String(32),
        default=CaptchaType.NONE,
        nullable=False,
    )
    upgrade_strategy: Mapped[str] = mapped_column(
        String(32),
        default=UpgradeStrategy.NONE,
        nullable=False,
    )
    captcha_api_key: Mapped[str | None] = mapped_column(String(256), nullable=True)
    mail_sender: Mapped[str | None] = mapped_column(String(256), nullable=True)
    mail_keyword: Mapped[str | None] = mapped_column(String(256), nullable=True)
    promo_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    rpa_script_path: Mapped[str | None] = mapped_column(String(256), nullable=True)
    extra_config: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # === 运行时池管理配置（Phase 7 Task 1）===
    pool_min_size: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=5,
        comment="池最小保持数量，低于此值触发自动补号",
    )
    pool_max_size: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=50,
        comment="池最大容量，达到此值停止补号",
    )
    pool_batch_size: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3,
        comment="每次补号批次量",
    )
    pool_interval_seconds: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=300,
        comment="自动补号间隔（秒）",
    )
    pool_enabled: Mapped[bool] = mapped_column(
        default=True,
        nullable=False,
        comment="是否启用自动补号",
    )
    last_replenishment_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="最后补号时间（由应用层更新）",
    )
    # === 补号统计（Phase 9）===
    replenish_success_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        comment="累计补号成功次数",
    )
    replenish_fail_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        comment="累计补号失败次数",
    )
    # ====================================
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
        Index("ix_platform_configs_status", "status"),
    )

    def __repr__(self) -> str:
        return f"<PlatformConfig(id={self.id}, key={self.platform_key}, name={self.name})>"
