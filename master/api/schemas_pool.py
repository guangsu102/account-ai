"""Pool / 可用账号接口 schemas."""

from datetime import datetime

from pydantic import BaseModel, Field


# ==========================================
# Pool Config — 平台池配置 CRUD（Phase 7 Task 1）
# ==========================================


class PoolConfigUpdateRequest(BaseModel):
    """PUT /pool-config/{platform_id} 请求体：支持部分更新."""

    pool_min_size: int | None = Field(
        default=None,
        ge=1,
        le=100,
        description="池最小保持数量",
    )
    pool_max_size: int | None = Field(
        default=None,
        ge=1,
        le=1000,
        description="池最大容量",
    )
    pool_batch_size: int | None = Field(
        default=None,
        ge=1,
        le=50,
        description="每次补号批次量",
    )
    pool_interval_seconds: int | None = Field(
        default=None,
        ge=60,
        le=86400,
        description="自动补号间隔（秒）",
    )
    pool_enabled: bool | None = Field(
        default=None,
        description="是否启用自动补号",
    )

    model_config = {"json_schema_extra": {
        "examples": [{"pool_min_size": 10, "pool_enabled": True}]
    }}


class PoolConfigItemResponse(BaseModel):
    """GET /pool-config 的单条记录响应."""

    platform_id: int = Field(description="平台 ID")
    platform_key: str = Field(description="平台标识")
    name: str = Field(description="平台名称")
    status: str = Field(description="平台状态")
    pool_min_size: int = Field(description="池最小保持数量")
    pool_max_size: int = Field(description="池最大容量")
    pool_batch_size: int = Field(description="每次补号批次量")
    pool_interval_seconds: int = Field(description="自动补号间隔（秒）")
    pool_enabled: bool = Field(description="是否启用自动补号")
    last_replenishment_at: datetime | None = Field(
        default=None,
        description="最后补号时间",
    )
    replenish_success_count: int = Field(
        default=0,
        description="累计补号成功次数",
    )
    replenish_fail_count: int = Field(
        default=0,
        description="累计补号失败次数",
    )
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PoolConfigListResponse(BaseModel):
    """GET /pool-config 响应体."""

    total: int = Field(description="平台总数")
    pool_configs: list[PoolConfigItemResponse] = Field(description="平台池配置列表")


class PoolStatsResponse(BaseModel):
    """GET /pool-config/{platform_id}/stats 响应体.

    Attributes:
        platform_id: 平台 ID
        platform_key: 平台标识
        pool_size: 当前池中可用账号数（AVAILABLE 状态）
        pool_min_size: 池最小保持数量（配置值）
        pool_max_size: 池最大容量（配置值）
        pool_enabled: 是否启用自动补号
        need_replenishment: 是否需要补号
        total_accounts: 该平台所有状态账号总数
        healthy_ratio: 健康账号（health_score >= 80）占比
        last_replenishment_at: 最后补号时间
        created_at: 配置创建时间
    """

    platform_id: int
    platform_key: str
    pool_size: int = Field(description="当前池中可用账号数")
    pool_min_size: int = Field(description="池最小保持数量")
    pool_max_size: int = Field(description="池最大容量")
    pool_enabled: bool = Field(description="是否启用自动补号")
    need_replenishment: bool = Field(description="池是否低于最小值，需要补号")
    total_accounts: int = Field(description="该平台所有状态账号总数")
    healthy_ratio: float = Field(description="健康账号占比（0.0-1.0）")
    last_replenishment_at: datetime | None = Field(
        default=None,
        description="最后补号时间",
    )
    replenish_success_count: int = Field(
        default=0,
        description="累计补号成功次数（Phase 9）",
    )
    replenish_fail_count: int = Field(
        default=0,
        description="累计补号失败次数（Phase 9）",
    )
    created_at: datetime


class PoolReplenishHistoryItem(BaseModel):
    """补号历史记录项响应体."""

    task_id: int = Field(description="任务 ID")
    status: str = Field(description="任务状态")
    source: str = Field(description="任务来源 (auto_replenish / manual)")
    created_at: datetime = Field(description="创建时间")
    finished_at: datetime | None = Field(default=None, description="完成时间")
    email_asset_id: int | None = Field(default=None, description="关联邮箱资产 ID")
    account_id: int | None = Field(default=None, description="成功后关联的成品账号 ID")
    error_message: str | None = Field(default=None, description="失败原因")

    model_config = {"from_attributes": True}


class PoolReplenishHistoryResponse(BaseModel):
    """补号历史查询响应体."""

    total: int = Field(description="历史记录总数")
    items: list[PoolReplenishHistoryItem] = Field(description="补号历史列表（分页）")


class CursorPoolRefreshResponse(BaseModel):
    """Cursor 池刷新响应体."""

    pool_id: int = Field(description="账号池 ID")
    machine_id: str = Field(description="刷新后 machine_id")
    token_imported_at: datetime = Field(description="Token 导入时间")
    token_expires_at: datetime = Field(description="Token 过期时间")
    refreshed: bool = Field(description="是否刷新成功")
    worker_logs: str | None = Field(default=None, description="Worker 日志尾部")
