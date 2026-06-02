"""数据模型状态枚举定义."""

from enum import StrEnum


class EmailAssetStatus(StrEnum):
    """邮箱资产状态枚举."""

    AVAILABLE = "AVAILABLE"
    ASSIGNED = "ASSIGNED"  # 已分配给某个任务（使用中）
    IN_USE = "IN_USE"      # 使用中（临时状态）
    EXHAUSTED = "EXHAUSTED"


class CreditCardStatus(StrEnum):
    """信用卡状态枚举."""

    AVAILABLE = "AVAILABLE"
    IN_USE = "IN_USE"
    USED = "USED"
    BLOCKED = "BLOCKED"


class AccountStatus(StrEnum):
    """成品账号状态枚举."""

    AVAILABLE = "AVAILABLE"
    DELIVERED = "DELIVERED"
    BANNED = "BANNED"
    EXPIRED = "EXPIRED"


class TaskStatus(StrEnum):
    """任务流水状态枚举.

    状态流转图:
        PENDING
           ↓
        INIT
           ↓
        REGISTERING
           ↓
        RUNNING
           ↓
        WAITING_CODE ──────────────────┐
           ↓                        ↓
    CODE_FAILED ←──────────────┘
           ↓
        FAILED
        │
        ▼ (Phase 3 新增)
        GETTING_PRO_OR_BINDING ──────────────────────────┐
           ├─ SUCCESS (凭证提取完成)                      │
           └─ FAILED (权益激活失败)                       │
    """

    PENDING = "PENDING"
    QUEUED = "QUEUED"
    INIT = "INIT"
    REGISTERING = "REGISTERING"
    RUNNING = "RUNNING"
    WAITING_CODE = "WAITING_CODE"
    CODE_FAILED = "CODE_FAILED"
    GETTING_PRO_OR_BINDING = "GETTING_PRO_OR_BINDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    CRASHED = "CRASHED"


class TaskSubStatus(StrEnum):
    """GETTING_PRO_OR_BINDING 阶段的子状态枚举 (Phase 3 新增).

    在权益激活/绑卡过程中记录具体子状态，用于调试和熔断判断。
    """

    BINDING_CARD = "BINDING_CARD"
    CARD_BOUND = "CARD_BOUND"
    CARD_REJECTED = "CARD_REJECTED"
    APPLYING_PROMO = "APPLYING_PROMO"
    PROMO_APPLIED = "PROMO_APPLIED"


class CardSource(StrEnum):
    """信用卡来源枚举."""

    MANUAL = "MANUAL"
    VIRTUAL_CARD_API = "VIRTUAL_CARD_API"


class UpgradeStrategy(StrEnum):
    """权益获取策略枚举.

    定义不同平台的账号权益获取方式。
    """

    REQUIRE_CARD = "REQUIRE_CARD"
    PROMO_CODE = "PROMO_CODE"
    NONE = "NONE"


class CaptchaType(StrEnum):
    """验证码类型枚举."""

    NONE = "NONE"
    TURNSTILE = "TURNSTILE"
    RECAPTCHA = "RECAPTCHA"
    HCAPTCHA = "HCAPTCHA"
    IMAGE = "IMAGE"


class PlatformStatus(StrEnum):
    """平台配置状态枚举."""

    ENABLED = "ENABLED"
    DISABLED = "DISABLED"


class AccountLevel(StrEnum):
    """账号等级枚举."""

    FREE = "FREE"
    PRO_TRIAL = "PRO_TRIAL"
    PRO = "PRO"


POOL_MIN_SIZE_RANGE = (1, 100)
POOL_MAX_SIZE_RANGE = (1, 1000)
