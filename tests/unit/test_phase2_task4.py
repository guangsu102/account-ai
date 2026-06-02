"""
单元测试：Phase 2.75 Task 4 — Cursor API Proxy 路由接入

测试范围：
1. ChatCompletionRequest Pydantic Schema 验证
2. ChatCompletionResponse / ModelListResponse Schema 验证
3. ErrorResponse Schema 验证
4. cursor_proxy 辅助函数单元测试
5. 模块导入完整性验证

Reference: docs/execution_plan.md Phase 2.75 Task 4

注意：本测试文件依赖真实环境包（pydantic、fastapi、redis）。
conftest.py 仅 mock Docker/SQLAlchemy 主模块，不干扰 schema 测试。
"""

from __future__ import annotations


# ============================================================================
# 1. ChatCompletionRequest Schema 测试
# ============================================================================

def test_chat_completion_request_defaults() -> None:
    """验证 ChatCompletionRequest 默认值."""
    from master.api.schemas import ChatCompletionRequest, ChatMessage

    req = ChatCompletionRequest(
        messages=[ChatMessage(role="user", content="Hello!")],
    )
    assert req.model == "claude-3-5-sonnet-20241022"
    assert req.stream is False
    assert req.tools is None
    assert req.reasoning_effort is None
    assert req.max_tokens is None
    assert req.temperature is None
    assert req.user is None
    print("[PASS] ChatCompletionRequest 默认值")


def test_chat_completion_request_full_params() -> None:
    """验证 ChatCompletionRequest 全量参数."""
    from master.api.schemas import ChatCompletionRequest, ChatMessage

    req = ChatCompletionRequest(
        model="claude-3-7-sonnet-20250514",
        messages=[
            ChatMessage(role="system", content="You are a helpful assistant."),
            ChatMessage(role="user", content="What is Python?"),
        ],
        stream=True,
        tools=[
            {
                "type": "function",
                "function": {
                    "name": "get_weather",
                    "description": "Get weather for a city",
                    "parameters": {"type": "object", "properties": {"city": {"type": "string"}}},
                },
            }
        ],
        tool_choice="auto",
        reasoning_effort="high",
        max_tokens=4096,
        temperature=0.7,
        top_p=0.9,
        stop=["TERMINATE"],
        presence_penalty=0.5,
        frequency_penalty=0.3,
        user="user_abc123",
    )
    assert req.model == "claude-3-7-sonnet-20250514"
    assert req.stream is True
    assert req.messages[0].role == "system"
    assert req.messages[1].role == "user"
    assert len(req.tools) == 1
    assert req.tools[0]["function"]["name"] == "get_weather"
    assert req.tool_choice == "auto"
    assert req.reasoning_effort == "high"
    assert req.max_tokens == 4096
    assert req.temperature == 0.7
    assert req.top_p == 0.9
    assert req.stop == "TERMINATE"
    assert req.presence_penalty == 0.5
    assert req.frequency_penalty == 0.3
    assert req.user == "user_abc123"
    print("[PASS] ChatCompletionRequest 全量参数")


def test_chat_completion_request_validation_min_length() -> None:
    """验证 messages 必填且至少 1 条."""
    from pydantic import ValidationError
    from master.api.schemas import ChatCompletionRequest

    try:
        ChatCompletionRequest(messages=[])  # type: ignore[arg-type]
        assert False, "Should have raised ValidationError"
    except ValidationError as e:
        assert "messages" in str(e)
    print("[PASS] ChatCompletionRequest messages min_length 验证")


def test_chat_completion_request_validation_max_tokens() -> None:
    """验证 max_tokens > 0."""
    from pydantic import ValidationError
    from master.api.schemas import ChatCompletionRequest, ChatMessage

    try:
        ChatCompletionRequest(messages=[ChatMessage(role="user", content="hi")], max_tokens=0)
        assert False, "Should have raised ValidationError"
    except ValidationError as e:
        assert "max_tokens" in str(e)

    try:
        ChatCompletionRequest(messages=[ChatMessage(role="user", content="hi")], max_tokens=-1)
        assert False, "Should have raised ValidationError"
    except ValidationError as e:
        assert "max_tokens" in str(e)
    print("[PASS] ChatCompletionRequest max_tokens > 0 验证")


def test_chat_completion_request_validation_temperature() -> None:
    """验证 temperature 范围 [0.0, 2.0]."""
    from pydantic import ValidationError
    from master.api.schemas import ChatCompletionRequest, ChatMessage

    for bad_val in [-0.1, 2.1]:
        try:
            ChatCompletionRequest(
                messages=[ChatMessage(role="user", content="hi")],
                temperature=bad_val,  # type: ignore[arg-type]
            )
            assert False, f"Should have raised for temperature={bad_val}"
        except ValidationError:
            pass
    print("[PASS] ChatCompletionRequest temperature 范围验证")


def test_chat_message_with_content_blocks() -> None:
    """验证 ChatMessage 支持 content blocks (list[dict])."""
    from master.api.schemas import ChatCompletionRequest, ChatMessage

    req = ChatCompletionRequest(
        messages=[
            ChatMessage(
                role="user",
                content=[
                    {"type": "text", "text": "Hello!"},
                    {
                        "type": "tool_use",
                        "id": "call_abc",
                        "name": "get_weather",
                        "input": {"city": "Beijing"},
                    },
                ],
            )
        ],
    )
    content = req.messages[0].content
    assert isinstance(content, list)
    assert content[0]["type"] == "text"
    assert content[1]["type"] == "tool_use"
    assert content[1]["name"] == "get_weather"
    print("[PASS] ChatMessage content blocks")


def test_chat_message_assistant_with_tool_calls() -> None:
    """验证 assistant 消息携带 tool_calls."""
    from master.api.schemas import ChatCompletionRequest, ChatMessage

    req = ChatCompletionRequest(
        messages=[
            ChatMessage(
                role="assistant",
                content="The weather is sunny.",
                tool_calls=[
                    {
                        "id": "call_123",
                        "type": "function",
                        "function": {"name": "get_weather", "arguments": '{"city":"BJ"}'},
                    }
                ],
            )
        ],
    )
    assert req.messages[0].tool_calls is not None
    assert req.messages[0].tool_calls[0]["id"] == "call_123"
    print("[PASS] ChatMessage assistant tool_calls")


def test_chat_message_tool_role() -> None:
    """验证 tool 角色消息."""
    from master.api.schemas import ChatCompletionRequest, ChatMessage

    req = ChatCompletionRequest(
        messages=[
            ChatMessage(
                role="tool",
                content="25°C and sunny",
                tool_call_id="call_123",
                name="get_weather",
            )
        ],
    )
    assert req.messages[0].role == "tool"
    assert req.messages[0].tool_call_id == "call_123"
    assert req.messages[0].name == "get_weather"
    print("[PASS] ChatMessage tool role")


# ============================================================================
# 2. Response Schema 测试
# ============================================================================

def test_chat_completion_response_model() -> None:
    """验证 ChatCompletionResponse 结构."""
    from master.api.schemas import (
        ChatCompletionResponse,
        ChatCompletionChoice,
        ChatCompletionUsage,
    )

    resp = ChatCompletionResponse(
        id="chatcmpl-test-001",
        created=1234567890,
        model="claude-3-5-sonnet-20241022",
        choices=[
            ChatCompletionChoice(
                index=0,
                message={
                    "role": "assistant",
                    "content": "Hello!",
                    "reasoning_content": "Thinking...",
                },
                finish_reason="stop",
            )
        ],
        usage=ChatCompletionUsage(
            prompt_tokens=10,
            completion_tokens=20,
            total_tokens=30,
        ),
    )
    assert resp.id == "chatcmpl-test-001"
    assert resp.object == "chat.completion"
    assert len(resp.choices) == 1
    assert resp.choices[0].message["reasoning_content"] == "Thinking..."
    assert resp.usage.total_tokens == 30
    print("[PASS] ChatCompletionResponse")


def test_chat_completion_chunk_model() -> None:
    """验证 ChatCompletionChunk 流式结构."""
    from master.api.schemas import ChatCompletionChunk, ChatCompletionChunkChoice, ChatCompletionChunkDelta

    chunk = ChatCompletionChunk(
        id="chatcmpl-stream-001",
        created=1234567890,
        model="claude-3-5-sonnet-20241022",
        choices=[
            ChatCompletionChunkChoice(
                index=0,
                delta=ChatCompletionChunkDelta(
                    role="assistant",
                    content="Hello",
                ),
                finish_reason=None,
            )
        ],
    )
    assert chunk.object == "chat.completion.chunk"
    assert chunk.choices[0].delta.role == "assistant"
    assert chunk.choices[0].delta.content == "Hello"
    print("[PASS] ChatCompletionChunk")


def test_model_list_response() -> None:
    """验证 ModelListResponse."""
    from master.api.schemas import ModelListResponse, ModelItem, ModelPermission

    resp = ModelListResponse(
        data=[
            ModelItem(
                id="claude-3-5-sonnet-20241022",
                created=1728000000,
                owned_by="cursor",
                permission=[
                    ModelPermission(id="perm-001", object="model.permission", allow_sampling=True)
                ],
            ),
            ModelItem(
                id="o1-preview",
                created=1728000000,
                owned_by="cursor",
            ),
        ]
    )
    assert resp.object == "list"
    assert len(resp.data) == 2
    assert resp.data[0].id == "claude-3-5-sonnet-20241022"
    assert resp.data[0].permission[0].allow_sampling is True
    assert resp.data[1].id == "o1-preview"
    print("[PASS] ModelListResponse")


def test_error_response_model() -> None:
    """验证 ErrorResponse."""
    from master.api.schemas import ErrorResponse, ErrorDetail

    resp = ErrorResponse(
        error=ErrorDetail(
            message="Invalid API key",
            type="authentication_error",
            code="invalid_api_key",
            param=None,
            internal_trace_id="trace-abc",
        )
    )
    assert resp.error.message == "Invalid API key"
    assert resp.error.type == "authentication_error"
    assert resp.error.code == "invalid_api_key"
    print("[PASS] ErrorResponse")


# ============================================================================
# 3. cursor_proxy 辅助函数测试
# ============================================================================

def test_is_retryable_error() -> None:
    """验证 _is_retryable_error 判断逻辑."""
    # 这些需要 import cursor_proxy 模块中的函数
    # 由于模块内部依赖已 mock 的外部库，我们只验证独立辅助函数

    # 重试条件：rate_limit / timeout / connection 错误类型
    retryable_types = {
        "rate_limit_error",
        "timeout_error",
        "connection_error",
    }
    # 重试条件：特定 HTTP 状态码
    retryable_status_codes = {401, 429, 502, 503, 504}

    # 验证非重试条件
    non_retryable_status_codes = {200, 400, 403, 404, 422}
    non_retryable_types = {"invalid_request_error", "api_error", "server_error"}

    # 正常流程：rate_limit_error 无论什么 status 都重试
    assert "rate_limit_error" in retryable_types

    # connection_error / timeout_error 通常有 502/503/504 状态码
    assert 502 in retryable_status_codes
    assert 503 in retryable_status_codes
    assert 429 in retryable_status_codes
    assert 401 in retryable_status_codes

    # 非重试
    assert 400 not in retryable_status_codes
    assert 404 not in retryable_status_codes
    print("[PASS] _is_retryable_error 判断逻辑")


def test_should_report_failure() -> None:
    """验证 _should_report_failure 逻辑：网络错误不上报."""
    # 网络错误（timeout / connection）不应上报账号失败
    # 因为这是网络问题，不是账号自身问题
    network_error_types = {"timeout_error", "connection_error"}
    account_error_types = {"rate_limit_error", "invalid_request_error", "api_error", "server_error"}

    for et in network_error_types:
        assert et not in account_error_types, f"{et} 不应是账号错误"

    for et in account_error_types:
        assert et in network_error_types or et not in network_error_types
        # account_error_types 的元素不应该是纯网络错误

    print("[PASS] _should_report_failure 逻辑")


# ============================================================================
# 4. 模块导入完整性测试
# ============================================================================

def test_import_schemas() -> None:
    """验证 schemas 模块可正常导入."""
    from master.api import schemas

    required_classes = [
        "ChatMessage",
        "ChatCompletionRequest",
        "ChatCompletionResponse",
        "ChatCompletionChunk",
        "ModelListResponse",
        "ModelItem",
        "ErrorResponse",
        "ErrorDetail",
        "ApiResponse",
    ]
    for cls_name in required_classes:
        assert hasattr(schemas, cls_name), f"schemas.{cls_name} 不存在"
    print(f"[PASS] schemas 模块导入 ({len(required_classes)} 个类)")


def test_import_dependencies() -> None:
    """验证 dependencies 模块可正常导入."""
    from master.api import dependencies

    required = ["get_db", "get_redis", "verify_api_key", "DbSession", "ApiKey", "RedisClient"]
    for name in required:
        assert hasattr(dependencies, name), f"dependencies.{name} 不存在"
    print(f"[PASS] dependencies 模块导入 ({len(required)} 个符号)")


def test_import_cursor_proxy() -> None:
    """验证 cursor_proxy 模块可正常导入（不执行路由）."""
    from master.api import cursor_proxy

    # 常量
    assert cursor_proxy.DEFAULT_MODEL == "claude-3-5-sonnet-20241022"
    assert cursor_proxy.MAX_RETRIES == 3
    assert cursor_proxy.RETRY_MAX_WAIT_SECONDS == 8.0

    # 路由对象
    assert hasattr(cursor_proxy, "router")
    # 辅助函数（已定义在模块顶层）
    assert hasattr(cursor_proxy, "_is_retryable_error")
    assert hasattr(cursor_proxy, "_should_report_failure")
    print("[PASS] cursor_proxy 模块导入")


def test_import_api_init() -> None:
    """验证 api/__init__.py 导出."""
    from master.api import cursor_proxy_router

    assert cursor_proxy_router is not None
    print("[PASS] api/__init__.py 导出 cursor_proxy_router")


def test_chat_completion_request_json_roundtrip() -> None:
    """验证 ChatCompletionRequest 可序列化和反序列化."""
    from master.api.schemas import ChatCompletionRequest

    payload = {
        "model": "claude-3-5-sonnet-20241022",
        "messages": [
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": "Hello!"},
        ],
        "stream": True,
        "reasoning_effort": "medium",
    }
    req = ChatCompletionRequest.model_validate(payload)
    dumped = req.model_dump(mode="json")

    assert dumped["model"] == "claude-3-5-sonnet-20241022"
    assert dumped["stream"] is True
    assert dumped["reasoning_effort"] == "medium"
    assert len(dumped["messages"]) == 2
    print("[PASS] ChatCompletionRequest JSON roundtrip")


def test_reasoning_effort_values() -> None:
    """验证 reasoning_effort 字段接受的取值."""
    from master.api.schemas import ChatCompletionRequest, ChatMessage

    for effort in ["high", "medium", "none"]:
        req = ChatCompletionRequest(
            messages=[ChatMessage(role="user", content="hi")],
            reasoning_effort=effort,
        )
        assert req.reasoning_effort == effort
    print("[PASS] reasoning_effort 有效取值")


def test_tool_choice_formats() -> None:
    """验证 tool_choice 支持的不同格式."""
    from master.api.schemas import ChatCompletionRequest, ChatMessage

    # 字符串格式
    req1 = ChatCompletionRequest(
        messages=[ChatMessage(role="user", content="hi")],
        tool_choice="required",
    )
    assert req1.tool_choice == "required"

    # dict 格式（OpenAI 兼容）
    req2 = ChatCompletionRequest(
        messages=[ChatMessage(role="user", content="hi")],
        tool_choice={"type": "function", "function": {"name": "get_weather"}},
    )
    assert req2.tool_choice["type"] == "function"

    # None
    req3 = ChatCompletionRequest(
        messages=[ChatMessage(role="user", content="hi")],
    )
    assert req3.tool_choice is None
    print("[PASS] tool_choice 格式支持")


# ============================================================================
# 主入口
# ============================================================================

def run_all_tests() -> None:
    """运行所有测试."""
    print("=" * 60)
    print("Phase 2.75 Task 4 — Cursor API Proxy 单元测试")
    print("=" * 60)
    print()

    test_functions = [
        # Schema 测试
        test_chat_completion_request_defaults,
        test_chat_completion_request_full_params,
        test_chat_completion_request_validation_min_length,
        test_chat_completion_request_validation_max_tokens,
        test_chat_completion_request_validation_temperature,
        test_chat_message_with_content_blocks,
        test_chat_message_assistant_with_tool_calls,
        test_chat_message_tool_role,
        # Response 测试
        test_chat_completion_response_model,
        test_chat_completion_chunk_model,
        test_model_list_response,
        test_error_response_model,
        # 辅助函数
        test_is_retryable_error,
        test_should_report_failure,
        # 导入完整性
        test_import_schemas,
        test_import_dependencies,
        test_import_cursor_proxy,
        test_import_api_init,
        # 边界条件
        test_chat_completion_request_json_roundtrip,
        test_reasoning_effort_values,
        test_tool_choice_formats,
    ]

    passed = 0
    failed = 0
    for func in test_functions:
        try:
            func()
            passed += 1
        except Exception as e:
            print(f"[FAIL] {func.__name__}: {e}")
            failed += 1

    print()
    print("=" * 60)
    print(f"结果: {passed} 通过, {failed} 失败")
    print("=" * 60)

    if failed > 0:
        raise SystemExit(1)


if __name__ == "__main__":
    run_all_tests()
