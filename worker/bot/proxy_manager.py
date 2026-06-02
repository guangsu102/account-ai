"""代理 IP 管理器.

职责:
- 管理代理 IP 池 (支持 HTTP/SOCKS5)
- 根据信用卡账单属地匹配对应地区的代理 IP
- 在 Worker 容器内以环境变量注入任务数据
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from worker.bot.models import BrowserProfile


@dataclass
class ProxyEntry:
    """单个代理节点配置."""

    url: str
    country: str = ""
    region: str = ""
    isp: str = ""
    # 认证信息 (从 URL user:pass@host:port 解析)
    username: str = ""
    password: str = ""
    _parsed: bool = field(default=False, repr=False)

    def __post_init__(self) -> None:
        if not self._parsed:
            self._parse_auth()
            self._parsed = True

    def _parse_auth(self) -> None:
        """从 URL 中提取认证信息."""
        pattern = r"^(https?|socks5)://([^:]+):([^@]+)@(.+)$"
        match = re.match(pattern, self.url)
        if match:
            self.username = match.group(2)
            self.password = match.group(3)
            self.url = f"{match.group(1)}://{match.group(4)}"


class ProxyManager:
    """代理 IP 管理器.

    支持两种模式:
    1. 环境变量注入: 从 PROXY_POOL 环境变量读取逗号分隔的代理列表
    2. 直接配置: 调用 assign_proxy() 分配

    匹配策略:
    - 优先返回 country 与 card_billing_country 相同的代理
    - 其次返回 region 匹配的
    - 均无则返回任意可用代理
    """

    def __init__(
        self,
        pool: list[ProxyEntry] | None = None,
        *,
        default_country: str = "US",
    ) -> None:
        """初始化代理管理器.

        Args:
            pool: 代理 IP 列表 (默认从 PROXY_POOL 环境变量解析)
            default_country: 默认国家代码
        """
        self._pool: list[ProxyEntry] = []
        self._used: set[str] = set()

        if pool:
            self._pool = pool
        else:
            self._load_from_env()

        self._default_country = default_country

    def _load_from_env(self) -> None:
        """从 PROXY_POOL 环境变量解析代理列表."""
        raw = os.getenv("PROXY_POOL", "")
        if not raw:
            return

        for line in raw.split(","):
            url = line.strip()
            if url:
                self._pool.append(ProxyEntry(url=url))

    def assign_proxy(
        self,
        card_country: str = "",
        card_region: str = "",
    ) -> ProxyEntry | None:
        """从池中分配一个代理 IP.

        Args:
            card_country: 信用卡账单国家 (ISO 3166-1 alpha-2)
            card_region: 信用卡账单地区/州

        Returns:
            ProxyEntry 实例，或 None (池为空)
        """
        target_country = (card_country or self._default_country).upper()
        target_region = (card_region or "").upper()

        candidates: list[ProxyEntry] = []
        fallback: list[ProxyEntry] = []

        for entry in self._pool:
            if entry.url in self._used:
                continue

            if entry.country.upper() == target_country:
                candidates.append(entry)
            else:
                fallback.append(entry)

        if candidates:
            chosen = candidates[0]
        elif fallback:
            chosen = fallback[0]
        else:
            return None

        self._used.add(chosen.url)
        return chosen

    def build_profile(
        self,
        card_country: str = "",
        card_region: str = "",
    ) -> "BrowserProfile":
        """分配代理并构建 BrowserProfile.

        Args:
            card_country: 信用卡账单国家
            card_region: 信用卡账单地区

        Returns:
            配置了代理的 BrowserProfile
        """
        from worker.bot.models import BrowserProfile

        proxy = self.assign_proxy(card_country, card_region)

        profile = BrowserProfile()

        if proxy:
            profile.proxy_url = proxy.url
            profile.proxy_username = proxy.username
            profile.proxy_password = proxy.password

            # 设置浏览器时区和地理位置匹配代理地区
            country_to_tz: dict[str, str] = {
                "US": "America/New_York",
                "GB": "Europe/London",
                "DE": "Europe/Berlin",
                "FR": "Europe/Paris",
                "JP": "Asia/Tokyo",
                "SG": "Asia/Singapore",
                "AU": "Australia/Sydney",
                "CA": "America/Toronto",
            }
            country_to_geo: dict[str, tuple[float, float]] = {
                "US": (37.0902, -95.7129),
                "GB": (55.3781, -3.4360),
                "DE": (51.1657, 10.4515),
                "FR": (46.2276, 2.2137),
                "JP": (36.2048, 138.2529),
                "SG": (1.3521, 103.8198),
                "AU": (-25.2744, 133.7751),
                "CA": (56.1304, -106.3468),
            }

            country = (proxy.country or card_country or self._default_country).upper()
            profile.timezone_id = country_to_tz.get(country, "UTC")
            coords = country_to_geo.get(country)
            if coords:
                profile.geolocation_latitude = coords[0]
                profile.geolocation_longitude = coords[1]
                profile.locale = _country_to_locale(country)

        return profile

    def release_proxy(self, url: str) -> None:
        """释放代理回池 (Worker 容器退出时调用)."""
        self._used.discard(url)

    @property
    def pool_size(self) -> int:
        return len(self._pool)

    @property
    def available_count(self) -> int:
        return len(self._pool) - len(self._used)


def _country_to_locale(country: str) -> str:
    """ISO 3166-1 alpha-2 -> BCP 47 locale."""
    locale_map: dict[str, str] = {
        "US": "en-US",
        "GB": "en-GB",
        "DE": "de-DE",
        "FR": "fr-FR",
        "JP": "ja-JP",
        "SG": "en-SG",
        "AU": "en-AU",
        "CA": "en-CA",
    }
    return locale_map.get(country.upper(), "en-US")
