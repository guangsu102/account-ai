"""Captcha solver types — enums, dataclasses, type aliases.

No business logic here, only types.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


# ── Type aliases ──────────────────────────────────────────────────────────────

CaptchaToken = str
CaptchaProvider = str  # "2captcha" | "yescaptcha" | "anticaptcha"
CaptchaApiKey = str


# ── Enums ──────────────────────────────────────────────────────────────────────


class CaptchaType(str, Enum):
    """验证码类型枚举."""

    NONE = "none"
    TURNSTILE = "turnstile"  # Cloudflare Turnstile
    RECAPTCHA_V2 = "recaptcha_v2"  # Google reCAPTCHA v2 (checkbox)
    RECAPTCHA_V3 = "recaptcha_v3"  # Google reCAPTCHA v3 (invisible)
    HCAPTCHA = "hcaptcha"  # hCaptcha
    IMAGE = "image"  # 图片验证码 (OCR)

    def __str__(self) -> str:
        return self.value


class ProviderName(str, Enum):
    """打码平台提供商名称."""

    TWO_CAPTCHA = "2captcha"
    YES_CAPTCHA = "yescaptcha"
    ANTI_CAPTCHA = "anti-captcha"


# ── Dataclasses ───────────────────────────────────────────────────────────────


@dataclass
class CaptchaConfig:
    """验证码任务配置.

    描述单个验证码的识别请求参数。

    Attributes:
        captcha_type: 验证码类型
        sitekey: 网站的 sitekey (从页面元素 data-sitekey 属性获取)
        page_url: 验证码所在页面完整 URL
        recaptcha_action: reCAPTCHA v3 的 action 名称 (可选)
        recaptcha_min_score: reCAPTCHA v3 最低分数阈值 (默认 0.3)
        proxy_url: 当前浏览器使用的代理 (部分打码平台支持)
        user_agent: 当前浏览器 User-Agent (用于代理模式)
        provider: 打码平台名称 (默认 2captcha)
        api_key: 打码平台 API Key
        timeout_seconds: 最大等待时间 (秒，默认 120)
        poll_interval_seconds: 轮询间隔 (秒，默认 5)
        metadata: 额外元数据 (如图片 base64 数据等)
    """

    captcha_type: CaptchaType = CaptchaType.NONE
    sitekey: str = ""
    page_url: str = ""
    recaptcha_action: str = ""
    recaptcha_min_score: float = 0.3
    proxy_url: str = ""
    user_agent: str = ""
    provider: CaptchaProvider = "2captcha"
    api_key: CaptchaApiKey = ""
    timeout_seconds: int = 120
    poll_interval_seconds: int = 5
    metadata: dict[str, Any] = field(default_factory=dict)

    image_base64: str = ""
    image_chars: str = "abcdefghijklmnopqrstuvwxyz0123456789"
    image_len: int = 4


@dataclass
class CaptchaSiteInfo:
    """从页面检测到的验证码站点信息."""

    captcha_type: CaptchaType = CaptchaType.NONE
    sitekey: str = ""
    iframe_url: str = ""
    element_selector: str = ""
