"""Base API schemas —通用响应包装、Platform、Task、Account、Health."""

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from master.models.enums import TaskStatus

TASK_STATUS_VALUES = [status.value for status in TaskStatus]


# ==========================================
# 通用响应包装
# ==========================================


class ApiResponse(BaseModel):
    """通用 API 响应包装."""

    code: int = Field(default=0, description="状态码: 0=成功, 非0=错误")
    message: str = Field(default="OK", description="描述信息")
    data: dict | list | None = Field(default=None, description="响应数据")


# ==========================================
# Platform 相关 Schema
# ==========================================


class PlatformItemResponse(BaseModel):
    """单个平台配置的响应模型 (对外暴露)."""

    id: int
    platform_key: str
    name: str
    status: str
    captcha_type: str
    upgrade_strategy: str
    promo_code: str | None
    mail_sender: str | None

    model_config = {"from_attributes": True}


class PlatformListResponse(BaseModel):
    """平台列表响应体."""

    total: int = Field(description="启用的平台总数")
    platforms: list[PlatformItemResponse] = Field(description="平台列表")


# ==========================================
# Task 相关 Schema
# ==========================================


class TaskCreateRequest(BaseModel):
    """创建任务的请求体."""

    platform: str = Field(
        description="平台标识，如 cursor / windsurf",
        min_length=1,
        examples=["cursor"],
    )
    webhook_url: str | None = Field(
        default=None,
        description="完成后回调地址 (可选)",
        examples=["https://your-callback.com/webhook"],
    )
    quantity: int = Field(
        default=1,
        ge=1,
        le=100,
        description="本次创建的任务数量",
    )
    phone: str | None = Field(
        default=None,
        description="手机号（含国际区号，用于代理归属地匹配），如 +8613800138000",
        examples=["+8613800138000"],
    )

    model_config = {"json_schema_extra": {"examples": [{"platform": "cursor", "quantity": 3}]}}


class TaskItemResponse(BaseModel):
    """单个任务的响应模型."""

    id: int
    platform_id: int
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class TaskCreateStats(BaseModel):
    """任务创建统计结果."""

    queued_count: int = Field(default=0, description="实际成功入队的任务数量")
    skipped_count: int = Field(default=0, description="因资源不足或幂等冲突被跳过的任务数量")
    failed_count: int = Field(default=0, description="因队列异常等原因失败的任务数量")
    conflict_count: int = Field(default=0, description="因任务已存在于队列中而冲突的任务数量")

    @property
    def total_count(self) -> int:
        return self.queued_count + self.skipped_count + self.failed_count + self.conflict_count


class TaskCreateSuccessResponse(BaseModel):
    """创建任务成功部分响应体."""

    task_ids: list[int] = Field(description="成功创建并入队的任务 ID 列表")
    total: int = Field(description="本次尝试创建的任务总数")


class TaskCreateStats(BaseModel):
    """任务创建统计结果."""

    queued_count: int = Field(default=0, description="实际成功入队的任务数量")
    skipped_count: int = Field(default=0, description="因资源不足或幂等冲突被跳过的任务数量")
    failed_count: int = Field(default=0, description="因队列异常等原因失败的任务数量")
    conflict_count: int = Field(default=0, description="因任务已存在于队列中而冲突的任务数量")

    @property
    def total_count(self) -> int:
        return self.queued_count + self.skipped_count + self.failed_count + self.conflict_count


class TaskCreateResponse(BaseModel):
    """创建任务的响应体."""

    success: TaskCreateSuccessResponse
    stats: TaskCreateStats


class TaskStatusUpdateRequest(BaseModel):
    """更新任务状态的请求体.

    允许 Worker 通过 JSON body 一次性回写主状态与审计字段。

    注意：`status` 只接受正式状态枚举 `TaskStatus`。
    历史脏值（例如 `QUEUED`）不属于接口契约，调用方不应再上报。
    """

    status: str | None = Field(
        default=None,
        description="任务主状态，仅允许正式 TaskStatus 值（不含 QUEUED）",
        examples=TASK_STATUS_VALUES,
    )

    @field_validator("status")
    @classmethod
    def _validate_status(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if value not in TaskStatus._value2member_map_:
            raise ValueError(
                f"Invalid task status: {value}. Allowed values: {', '.join(TASK_STATUS_VALUES)}"
            )
        return value

    container_id: str | None = Field(default=None, description="Worker 容器 ID")
    machine_id: str | None = Field(default=None, description="Cursor 设备标识")
    error_message: str | None = Field(default=None, description="错误信息")
    source: str | None = Field(default=None, description="任务来源")
    refresh_token: str | None = Field(default=None, description="刷新后的访问令牌")
    finished_at: datetime | None = Field(default=None, description="任务结束时间")


class TaskCardCredentialResponse(BaseModel):
    """任务一次性信用卡凭据响应。"""

    task_id: int
    credit_card: dict


class TaskResultIngestRequest(BaseModel):
    """Worker 结果上报请求。"""

    task_id: int
    task_secret: str
    payload: dict


# ==========================================
# Account 相关 Schema
# ==========================================


class AccountItemResponse(BaseModel):
    """单个账号的响应模型 (对外暴露，脱敏)."""

    id: int
    platform_id: int
    email: str
    account_level: str
    trial_end_date: datetime | None
    status: str
    delivered_at: datetime | None
    delivered_to: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class AccountListResponse(BaseModel):
    """账号列表响应体."""

    total: int = Field(description="可用账号总数")
    accounts: list[AccountItemResponse] = Field(description="账号列表")


class AccountDeliverRequest(BaseModel):
    """提卡 (交付账号) 的请求体."""

    api_key: str = Field(
        description="调用方 API Key",
        min_length=8,
    )
    platform: str = Field(
        description="平台标识，如 cursor / windsurf",
        min_length=1,
    )
    account_id: int | None = Field(
        default=None,
        description="指定账号 ID (不传则系统自动分配一个 AVAILABLE 账号)",
    )


# ==========================================
# Health
# ==========================================


class HealthResponse(BaseModel):
    """健康检查响应."""

    status: str = Field(description="服务状态")
    app: str = Field(description="应用名称")
