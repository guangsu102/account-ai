"""Chat Completion API schemas — OpenAI 兼容格式."""

from typing import Any

from pydantic import BaseModel, Field


# ==========================================
# Cursor API Proxy — Chat Completions
# ==========================================


class ChatMessage(BaseModel):
    """OpenAI 格式的单条消息."""

    role: str = Field(description="角色: system / user / assistant / tool")
    content: str | list[dict[str, Any]] | None = Field(
        default=None,
        description="消息内容，支持纯文本或 content blocks",
    )
    name: str | None = Field(default=None, description="用户名称 (可选)")
    tool_call_id: str | None = Field(default=None, description="工具调用 ID (tool 角色必填)")
    tool_calls: list[dict[str, Any]] | None = Field(
        default=None,
        description="工具调用列表 (assistant 角色可选)",
    )
    tool_call: dict[str, Any] | None = Field(
        default=None,
        description="单个工具调用 (assistant 角色)",
    )


class ChatCompletionRequest(BaseModel):
    """OpenAI Chat Completions 请求体 (兼容 Cursor)."""

    model: str = Field(
        default="claude-3-5-sonnet-20241022",
        description="模型名称",
    )
    messages: list[ChatMessage] = Field(
        description="消息历史列表，至少包含一条 user 消息",
        min_length=1,
    )
    stream: bool = Field(
        default=False,
        description="是否启用流式响应 (SSE)",
    )
    tools: list[dict[str, Any]] | None = Field(
        default=None,
        description="工具定义列表 (Cursor MCP Tools)",
    )
    tool_choice: str | dict[str, Any] | None = Field(
        default=None,
        description="工具调用策略: auto / none / required 或对象",
    )
    reasoning_effort: str | None = Field(
        default=None,
        description="思维链强度 (Cursor 特有): high / medium / none",
    )
    max_tokens: int | None = Field(
        default=None,
        description="最大生成 token 数",
        gt=0,
    )
    temperature: float | None = Field(
        default=None,
        description="采样温度",
        ge=0.0,
        le=2.0,
    )
    top_p: float | None = Field(
        default=None,
        description="核采样概率",
        ge=0.0,
        le=1.0,
    )
    stop: str | list[str] | None = Field(
        default=None,
        description="停止词",
    )
    presence_penalty: float | None = Field(
        default=None,
        ge=-2.0,
        le=2.0,
    )
    frequency_penalty: float | None = Field(
        default=None,
        ge=-2.0,
        le=2.0,
    )
    user: str | None = Field(
        default=None,
        description="用户标识 (用于会话亲和性)",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "model": "claude-3-5-sonnet-20241022",
                    "messages": [{"role": "user", "content": "Hello!"}],
                    "stream": False,
                    "reasoning_effort": "medium",
                }
            ]
        }
    }


class ChatCompletionChoice(BaseModel):
    """单条完成选项."""

    index: int = Field(description="选项索引")
    message: dict[str, Any] = Field(description="assistant 消息内容")
    finish_reason: str | None = Field(
        default=None,
        description="结束原因: stop / length / tool_calls / content_filter",
    )


class ChatCompletionUsage(BaseModel):
    """Token 用量 (Cursor API 精确用量需解析 protobuf 后从 CCS 获取)."""

    prompt_tokens: int = Field(default=0, description="提示 token 数")
    completion_tokens: int = Field(default=0, description="生成 token 数")
    total_tokens: int = Field(default=0, description="总 token 数")


class ChatCompletionResponse(BaseModel):
    """OpenAI Chat Completions 非流式响应."""

    id: str = Field(description="完成 ID")
    object: str = Field(default="chat.completion", description="对象类型")
    created: int = Field(description="Unix 时间戳 (秒)")
    model: str = Field(description="实际使用模型")
    choices: list[ChatCompletionChoice] = Field(description="完成选项列表")
    usage: ChatCompletionUsage = Field(default_factory=ChatCompletionUsage)

    model_config = {"from_attributes": True}


class ChatCompletionChunkDelta(BaseModel):
    """流式响应中的 delta 字段 (用于 SSE)."""

    role: str | None = Field(default=None, description="角色 (仅首个 chunk)")
    content: str | None = Field(default=None, description="正文内容块")
    reasoning_content: str | None = Field(
        default=None,
        description="思维链内容块 (Cursor 特有)",
    )
    tool_calls: list[dict[str, Any]] | None = Field(
        default=None,
        description="工具调用块 (累积)",
    )


class ChatCompletionChunkChoice(BaseModel):
    """流式响应的单个选项."""

    index: int = Field(description="选项索引")
    delta: ChatCompletionChunkDelta = Field(description="增量数据")
    finish_reason: str | None = Field(default=None)


class ChatCompletionChunk(BaseModel):
    """OpenAI Chat Completions 流式 chunk 响应 (SSE data 字段)."""

    id: str = Field(description="完成 ID")
    object: str = Field(default="chat.completion.chunk")
    created: int = Field(description="Unix 时间戳")
    model: str = Field(description="模型名称")
    choices: list[ChatCompletionChunkChoice] = Field(description="chunk 选项列表")

    model_config = {"from_attributes": True}


class ModelPermission(BaseModel):
    """模型权限信息."""

    id: str = Field(description="权限 ID")
    object: str = Field(default="model.permission")
    created: int = Field(default=0)
    allow_create_engine: bool = Field(default=False)
    allow_sampling: bool = Field(default=True)
    allow_logprobs: bool = Field(default=True)
    allow_search_indices: bool = Field(default=False)
    allow_view: bool = Field(default=True)
    allow_fine_tuning: bool = Field(default=False)
    organization: str = Field(default="*")
    group: str | None = Field(default=None)
    is_blocking: bool = Field(default=False)


class ModelItem(BaseModel):
    """模型元数据."""

    id: str = Field(description="模型 ID")
    object: str = Field(default="model")
    created: int = Field(description="创建时间戳")
    owned_by: str = Field(default="cursor", description="模型所有者")
    permission: list[ModelPermission] = Field(default_factory=list)
    root: str | None = Field(default=None)
    parent: str | None = Field(default=None)

    model_config = {"from_attributes": True}


class ModelListResponse(BaseModel):
    """GET /v1/models 响应."""

    object: str = Field(default="list")
    data: list[ModelItem]

    model_config = {"from_attributes": True}


class ErrorDetail(BaseModel):
    """错误详情."""

    message: str = Field(description="错误信息")
    type: str = Field(default="invalid_request_error")
    code: str | None = Field(default=None)
    param: str | None = Field(default=None)
    internal_trace_id: str | None = Field(default=None)


class ErrorResponse(BaseModel):
    """API 错误响应 (OpenAI 兼容格式)."""

    error: ErrorDetail
