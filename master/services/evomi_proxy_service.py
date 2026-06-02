"""Evomi 代理服务.

支持 Evomi 住宅代理，包括：
- 动态代理 URL 生成
- Adblocking 功能
- 按国家/地区分配
- 手机号归属地匹配

Evomi 代理格式：
- 住宅代理: gw.evomi.com:10000
- 认证: 用户名:密码
- 国家参数: cc-US
- Adblocking: adblock-1

示例 URL: socks5://customer-xxx-cc-US-adblock-1:password@gw.evomi.com:10000
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from loguru import logger as log

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

from master.core.config import settings


# =============================================================================
# 常量
# =============================================================================

# Evomi 网关地址
EVOMI_GATEWAY_HOST = "gw.evomi.com"
EVOMI_GATEWAY_PORT = 10000

# 默认国家（无手机号时）
DEFAULT_COUNTRY = "US"

# 手机号国家映射
PHONE_COUNTRY_MAP = {
    # 中国
    "+86": "CN",
    "86": "CN",
    # 美国
    "+1": "US",
    "1": "US",
    # 英国
    "+44": "GB",
    "44": "GB",
    # 日本
    "+81": "JP",
    "81": "JP",
    # 韩国
    "+82": "KR",
    "82": "KR",
    # 德国
    "+49": "DE",
    "49": "DE",
    # 法国
    "+33": "FR",
    "33": "FR",
    # 加拿大
    "+1": "CA",  # 美加同区号，需要进一步判断
    # 澳大利亚
    "+61": "AU",
    "61": "AU",
    # 印度
    "+91": "IN",
    "91": "IN",
    # 巴西
    "+55": "BR",
    "55": "BR",
    # 俄罗斯
    "+7": "RU",
    "7": "RU",
    # 墨西哥
    "+52": "MX",
    "52": "MX",
    # 新加坡
    "+65": "SG",
    "65": "SG",
    # 香港
    "+852": "HK",
    "852": "HK",
    # 台湾
    "+886": "TW",
    "886": "TW",
    # 泰国
    "+66": "TH",
    "66": "TH",
    # 越南
    "+84": "VN",
    "84": "VN",
    # 马来西亚
    "+60": "MY",
    "60": "MY",
    # 印尼
    "+62": "ID",
    "62": "ID",
    # 菲律宾
    "+63": "PH",
    "63": "PH",
}


# =============================================================================
# 数据结构
# =============================================================================


@dataclass
class EvomiProxyConfig:
    """Evomi 代理配置."""

    customer_id: str  # 客户 ID（如 customer-xxx）
    password: str  # 密码
    enable_adblock: bool = True  # 启用 Adblocking
    country: str | None = None  # 国家代码
    city: str | None = None  # 城市
    session_id: str | None = None  # 会话 ID（粘性会话）


@dataclass
class EvomiProxyResult:
    """Evomi 代理生成结果."""

    success: bool
    proxy_url: str | None = None
    country: str | None = None
    city: str | None = None
    error_message: str | None = None


# =============================================================================
# EvomiProxyService
# =============================================================================


class EvomiProxyService:
    """Evomi 代理服务.

    功能：
    - 动态生成代理 URL
    - 支持按国家/城市分配
    - 支持 Adblocking
    - 支持手机号归属地匹配

    Usage:
        service = EvomiProxyService()
        result = await service.generate_proxy(country="US")
        print(result.proxy_url)
    """

    def __init__(
        self,
        customer_id: str | None = None,
        password: str | None = None,
        enable_adblock: bool | None = None,
    ) -> None:
        """初始化 Evomi 代理服务.

        Args:
            customer_id: 客户 ID（可从 settings 读取）
            password: 密码
            enable_adblock: 是否启用 Adblocking
        """
        self._customer_id = customer_id or settings.evomi.customer_id
        self._password = password or settings.evomi.password
        self._enable_adblock = enable_adblock if enable_adblock is not None else settings.evomi.enable_adblock

    def generate_proxy(
        self,
        country: str | None = None,
        city: str | None = None,
        session_id: str | None = None,
    ) -> EvomiProxyResult:
        """生成 Evomi 代理 URL.

        Args:
            country: 国家代码（如 US, CN）
            city: 城市名称
            session_id: 会话 ID（用于粘性会话）

        Returns:
            EvomiProxyResult: 包含代理 URL 的结果
        """
        if not self._customer_id or not self._password:
            return EvomiProxyResult(
                success=False,
                error_message="Evomi credentials not configured",
            )

        # 构建用户名
        username_parts = [self._customer_id]

        # 添加国家参数
        if country:
            username_parts.append(f"cc-{country.upper()}")

        # 添加城市参数
        if city:
            username_parts.append(f"city-{city}")

        # 添加 Adblocking
        if self._enable_adblock:
            username_parts.append("adblock-1")

        # 添加会话 ID（粘性会话）
        if session_id:
            username_parts.append(f"sessid-{session_id}")

        # 组合用户名
        username = "-".join(username_parts)

        # 构建代理 URL
        proxy_url = f"socks5://{username}:{self._password}@{EVOMI_GATEWAY_HOST}:{EVOMI_GATEWAY_PORT}"

        return EvomiProxyResult(
            success=True,
            proxy_url=proxy_url,
            country=country,
            city=city,
        )

    def generate_proxy_for_phone(
        self,
        phone: str,
        session_id: str | None = None,
    ) -> EvomiProxyResult:
        """根据手机号归属地生成代理.

        Args:
            phone: 手机号（含国际区号）
            session_id: 会话 ID

        Returns:
            EvomiProxyResult: 包含代理 URL 的结果
        """
        country = self._detect_phone_country(phone)
        return self.generate_proxy(country=country, session_id=session_id)

    def _detect_phone_country(self, phone: str) -> str:
        """检测手机号归属国家.

        Args:
            phone: 手机号

        Returns:
            str: 国家代码（默认 US）
        """
        # 标准化手机号
        phone = phone.strip()

        # 尝试匹配国际区号
        for prefix, country in sorted(
            PHONE_COUNTRY_MAP.items(),
            key=lambda x: len(x[0]),
            reverse=True,  # 长前缀优先匹配
        ):
            if phone.startswith(prefix):
                # 特殊处理：+1 区号需要区分美国和加拿大
                if prefix in ("+1", "1"):
                    # 加拿大区号范围
                    canadian_area_codes = {
                        "403", "587", "780", "825",  # Alberta
                        "236", "250", "604", "672", "778",  # BC
                        "204", "431",  # Manitoba
                        "506",  # New Brunswick
                        "709",  # Newfoundland
                        "902",  # Nova Scotia
                        "226", "249", "289", "343", "365", "416", "437", "519", "613", "647", "705", "807", "905",  # Ontario
                        "782", "902",  # PEI
                        "418", "438", "450", "514", "579", "581", "819", "873",  # Quebec
                        "306", "639",  # Saskatchewan
                        "867",  # Yukon/NWT/Nunavut
                    }
                    # 提取区号
                    area_code = phone[len(prefix):].lstrip("0")[:3]
                    if area_code in canadian_area_codes:
                        return "CA"
                return country

        # 未匹配到，返回默认国家
        log.warning(f"[Evomi] 手机号 {phone} 未匹配到国家，使用默认 {DEFAULT_COUNTRY}")
        return DEFAULT_COUNTRY


# =============================================================================
# 便捷函数
# =============================================================================


def get_evomi_proxy(
    country: str | None = None,
    phone: str | None = None,
    session_id: str | None = None,
) -> EvomiProxyResult:
    """获取 Evomi 代理的便捷函数.

    优先级：
    1. 手机号归属地
    2. 指定国家
    3. 默认美国

    Args:
        country: 目标国家代码
        phone: 手机号（用于归属地匹配）
        session_id: 会话 ID

    Returns:
        EvomiProxyResult: 代理结果
    """
    service = EvomiProxyService()

    if phone:
        return service.generate_proxy_for_phone(phone, session_id)

    # 无手机号，使用指定国家或默认美国
    target_country = country or DEFAULT_COUNTRY
    return service.generate_proxy(country=target_country, session_id=session_id)


async def get_proxy_for_registration(
    session: "AsyncSession",
    email_asset_id: int | None = None,
    phone: str | None = None,
    credit_card_id: int | None = None,
) -> EvomiProxyResult:
    """为注册任务获取代理.

    优先级：
    1. EmailAsset 关联的固定代理
    2. 手机号归属地匹配（Evomi 动态代理）
    3. 信用卡 billing_country 匹配（Evomi 动态代理）
    4. 默认美国（Evomi 动态代理）

    Args:
        session: 数据库会话
        email_asset_id: 邮箱资产 ID
        phone: 手机号
        credit_card_id: 信用卡 ID

    Returns:
        EvomiProxyResult: 代理结果
    """
    # 1. 检查 EmailAsset 是否有固定代理
    if email_asset_id:
        from master.models.email_asset import EmailAsset

        email_asset = await session.get(EmailAsset, email_asset_id)
        if email_asset and email_asset.proxy_url:
            return EvomiProxyResult(
                success=True,
                proxy_url=email_asset.proxy_url,
            )

    # 2. 使用 Evomi 动态代理
    service = EvomiProxyService()

    # 优先使用手机号归属地
    if phone:
        return service.generate_proxy_for_phone(phone)

    # 使用信用卡 billing_country
    if credit_card_id:
        from master.models.credit_card import CreditCard

        card = await session.get(CreditCard, credit_card_id)
        if card and card.billing_country:
            return service.generate_proxy(country=card.billing_country)

    # 默认美国
    return service.generate_proxy(country=DEFAULT_COUNTRY)