"""代理池数据模型.

管理注册任务使用的代理 IP，支持：
- 按地区匹配代理
- 代理健康检测
- 代理轮换
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Float, func
from sqlalchemy.orm import Mapped, mapped_column

from master.core.database import Base


class ProxyPool(Base):
    """代理池表.

    存储可用代理 IP 列表，支持按地区匹配和健康检测。

    Attributes:
        id: 主键
        url: 代理 URL (如 socks5://user:pass@host:port)
        protocol: 协议类型 (socks5 / http / https)
        country: 国家代码 (ISO 2 位，如 US, CN)
        region: 地区 (如 CA, NY, TX)
        city: 城市
        is_active: 是否可用
        last_check_at: 最后检测时间
        success_rate: 成功率 (0.0 ~ 1.0)
        total_requests: 总请求数
        success_requests: 成功请求数
        avg_response_time_ms: 平均响应时间（毫秒）
        created_at: 创建时间
        updated_at: 更新时间
    """

    __tablename__ = "proxy_pools"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    url: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
        unique=True,
        index=True,
    )
    protocol: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="socks5",
    )
    country: Mapped[str | None] = mapped_column(
        String(2),
        nullable=True,
        index=True,
        comment="国家代码 (ISO 2 位)",
    )
    region: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
        comment="地区/州",
    )
    city: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Integer,
        default=True,
        nullable=False,
        index=True,
    )
    last_check_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    success_rate: Mapped[float] = mapped_column(
        Float,
        default=1.0,
        nullable=False,
    )
    total_requests: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    success_requests: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    avg_response_time_ms: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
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
        Index("ix_proxy_pools_country_region", "country", "region"),
        Index("ix_proxy_pools_active_success", "is_active", "success_rate"),
    )

    def __repr__(self) -> str:
        return f"<ProxyPool(id={self.id}, country={self.country}, protocol={self.protocol})>"

    @property
    def host(self) -> str:
        """从 URL 提取主机地址."""
        try:
            # 解析 URL 提取 host
            import re
            match = re.search(r"@([^:]+):", self.url)
            if match:
                return match.group(1)
            match = re.search(r"://([^:]+):", self.url)
            if match:
                return match.group(1)
            return ""
        except Exception:
            return ""

    @property
    def port(self) -> int:
        """从 URL 提取端口."""
        try:
            import re
            match = re.search(r":(\d+)(?:@|/|$)", self.url)
            if match:
                return int(match.group(1))
            return 0
        except Exception:
            return 0