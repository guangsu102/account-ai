"""Pool Health Snapshot 数据模型.

每天定时快照账号池的平均健康分、账号数量等聚合指标，供 Dashboard 趋势图展示。

快照频率：每小时执行一次，每日最后一个快照视为当天的日均健康分。
"""

from datetime import UTC, datetime

from sqlalchemy import DateTime, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from master.core.database import Base


class PoolHealthSnapshot(Base):
    """账号池健康分快照表.

    由 PoolHealthSnapshotScheduler 定时写入，记录每天账号池的关键指标趋势。

    聚合规则（每小时执行一次）：
      - 从 cursor_account_pools / windsurf_account_pools 实时聚合
      - 以快照时间戳的 date 部分去重（同一天多条取最后一条）
    """

    __tablename__ = "pool_health_snapshots"
    __table_args__ = (
        Index(
            "ix_pool_health_snapshots_platform_date",
            "platform_key",
            "snapshot_date",
            unique=True,
        ),
        Index("ix_pool_health_snapshots_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    platform_key: Mapped[str] = mapped_column(
        String(32), nullable=False, index=True, comment="平台标识: cursor / windsurf"
    )

    snapshot_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        comment="快照日期（北京时间零点）",
    )

    snapshot_hour: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="快照小时（0-23）"
    )

    account_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="快照时刻账号总数"
    )

    healthy_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="健康账号数（health_score >= 80）"
    )

    avg_health_score: Mapped[float] = mapped_column(
        Integer, nullable=False, default=0, comment="平均健康分（0-100）"
    )

    total_credit_remaining: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="Cursor 总剩余额度（美分）"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
