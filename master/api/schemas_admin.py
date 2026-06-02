"""Admin schemas — Worker 回调与内部任务状态查询."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


# ==========================================
# Worker 回调接口 — Schema（Phase 3 新增）
# ==========================================


class WorkerCallbackRequest(BaseModel):
    """Worker 回调请求体.

    Worker 在注册流程的关键节点或完成时回调 Master，更新任务状态并上报凭证。
    """

    status: str = Field(
        description="任务状态 (REGISTERING / WAITING_CODE / GETTING_PRO / SUCCESS / FAILED / CRASHED / CODE_FAILED)",
    )
    sub_status: str | None = Field(
        default=None,
        description="子状态 (BINDING_CARD / CARD_BOUND / CARD_REJECTED / APPLYING_PROMO / PROMO_APPLIED)",
    )
    credentials: dict[str, Any] | None = Field(
        default=None,
        description="提取到的凭证字典 (SUCCESS 时必填)",
    )
    card_info: dict[str, Any] | None = Field(
        default=None,
        description="绑卡信息 (card_bin / last_four，用于熔断检测)",
    )
    screenshot_base64: str | None = Field(
        default=None,
        description="崩溃或失败时的截图 (Base64)",
    )
    error_message: str | None = Field(
        default=None,
        description="失败原因 (FAILED / CRASHED 时填写)",
    )
    step_detail: str | None = Field(
        default=None,
        description="当前步骤描述 (用于调试日志)",
    )
    fingerprint: dict[str, Any] | None = Field(
        default=None,
        description="设备指纹数据（注册时采集，SUCCESS 时由 Worker 上报）",
    )

    model_config = {"json_schema_extra": {
        "examples": [
            {
                "status": "SUCCESS",
                "credentials": {
                    "platform_key": "cursor",
                    "access_token": "user_xxx::...",
                    "machine_id": "abcd1234",
                    "token_imported_at": "2026-04-10T12:00:00Z",
                },
                "step_detail": "Token extracted successfully",
            },
            {
                "status": "FAILED",
                "error_message": "Verification email timeout",
                "step_detail": "IMAP polling exhausted after 20 retries",
            },
        ]
    }}


class WorkerCallbackResponse(BaseModel):
    """Worker 回调响应体."""

    code: int = Field(default=0, description="状态码")
    message: str = Field(default="OK", description="描述信息")
    data: dict[str, Any] | None = Field(
        default=None,
        description="返回数据 (account_id / pool_id 等)",
    )


class TaskProgressResponse(BaseModel):
    """GET /internal/task/{task_id}/progress 响应体."""

    task_id: int
    status: str
    sub_status: str | None
    step_detail: str | None
    started_at: datetime | None
    finished_at: datetime | None
    elapsed_seconds: float | None

