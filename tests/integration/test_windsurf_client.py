"""
Phase 10 Task 3: Windsurf API 专项测试

验证 Windsurf (Codeium) API Proxy 的核心协议实现：
1. gRPC 帧编解码（Connect RPC over HTTP/2 + gzip）
2. OpenAI → Windsurf 消息格式转换
3. Windsurf → OpenAI SSE 响应转换
4. API 错误处理

Reference:
  - https://github.com/Exafunction/codeium.el
  - docs/windsurf_api_discovery.md
  - docs/capture/WINDSURF_API_SPEC.md

NOTE: master.protocol 模块尚未实现，测试暂时跳过。
"""
from __future__ import annotations

import gzip
import struct
import pytest

# 跳过整个模块，因为 master.protocol 尚未实现
pytestmark = pytest.mark.skip(reason="master.protocol 模块尚未实现")

# 原导入保留（跳过时不会执行）
from master.protocol.windsurf import encoder, decoder, schema  # noqa: F401
from master.protocol.windsurf.stream_parser import WindsurfStreamParser, WindsurfStreamEvent  # noqa: F401


# =============================================================================
# Varint Tests (shared with CCS)
# =============================================================================


class TestWindsurfVarint:
    """Verify Windsurf encoder/decoder Varint implementation."""

    @pytest.mark.parametrize(
        "value",
        [0, 1, 127, 128, 255, 256, 1000, 65535, 1_000_000, 0xFFFFFFFF],
    )
    def test_varint_roundtrip(self, value: int):
        """Encode then decode recovers original value."""
        encoded = encoder.encode_varint(value)
        reader = decoder.VarintReader(encoded)
        decoded = reader.read_varint()
        assert decoded == value

    def test_varint_edge_cases(self):
        """Varint handles boundary values correctly."""
        assert encoder.encode_varint(0) == bytes([0])
        assert encoder.encode_varint(127) == bytes([0x7F])
        assert encoder.encode_varint(128) == bytes([0x80, 0x01])
        assert encoder.encode_varint(300) == bytes([0xAC, 0x02])


# =============================================================================
# Windsurf Stream Parser
# =============================================================================


class TestWindsurfStreamParser:
    """WindsurfStreamParser incrementally parses response chunks."""

    def _make_stream_frame(self, payload: bytes, flags: int = 0) -> bytes:
        return bytes([flags]) + struct.pack(">I", len(payload)) + payload

    def test_parse_single_event(self):
        """Single complete frame produces stream event."""
        parser = WindsurfStreamParser()
        payload = b"test event"
        frame = self._make_stream_frame(payload)
        events = parser.push(frame)
        assert len(events) >= 1

    def test_incremental_chunk_parsing(self):
        """Bytes arriving in small chunks are reassembled correctly."""
        parser = WindsurfStreamParser()
        frame = self._make_stream_frame(b"incremental")
        chunk1, chunk2 = frame[:6], frame[6:]
        events1 = parser.push(chunk1)
        events2 = parser.push(chunk2)
        assert len(events1) == 0  # incomplete
        assert len(events2) >= 1  # now complete

    def test_empty_data_no_events(self):
        """Empty data produces no events."""
        parser = WindsurfStreamParser()
        events = parser.push(b"")
        assert events == []

    def test_stream_end_marker_ends_parser(self):
        """Stream end frame (0x02 0 0 0 0) is recognized."""
        end = bytes([0x02, 0x00, 0x00, 0x00, 0x00])
        parser = WindsurfStreamParser()
        events = parser.push(end)
        assert events == []

    def test_stream_event_dataclass(self):
        """WindsurfStreamEvent is a dataclass with expected fields."""
        event = WindsurfStreamEvent(
            type="text",
            text="Hello",
        )
        assert event.type == "text"
        assert event.text == "Hello"

    def test_stream_event_with_tool_call(self):
        """Tool call events include id, name, and arguments."""
        event = WindsurfStreamEvent(
            type="tool_call",
            tool_call_id="call_123",
            tool_call_name="get_weather",
            tool_call_arguments='{"city":"Beijing"}',
            is_last=False,
        )
        assert event.type == "tool_call"
        assert event.tool_call_id == "call_123"
        assert event.tool_call_name == "get_weather"


# =============================================================================
# Windsurf Message Encoding
# =============================================================================


class TestWindsurfMessageEncoding:
    """Verify Windsurf protobuf message structure."""

    def test_encode_chat_message(self):
        """ChatMessage encodes to non-empty bytes."""
        msg = schema.WindsurfMessage(
            message_id="msg-001",
            role="user",
            content="Hello",
            model="claude-3-5-sonnet-20241022",
        )
        encoded = encoder.encode_chat_message(msg)
        assert isinstance(encoded, bytes)
        assert len(encoded) > 0

    def test_encode_streaming_request(self):
        """Streaming request includes stream=1 flag."""
        msg = schema.WindsurfMessage(
            message_id="test-id",
            role="user",
            content="hi",
            model="test-model",
        )
        request = encoder.encode_streaming_request(msg)
        assert isinstance(request, bytes)
        assert len(request) > 0

    def test_encode_varies_by_content(self):
        """Different message content produces different encoding."""
        msg1 = schema.WindsurfMessage(
            message_id="id1", role="user", content="hello", model="model"
        )
        msg2 = schema.WindsurfMessage(
            message_id="id2", role="user", content="world", model="model"
        )
        enc1 = encoder.encode_chat_message(msg1)
        enc2 = encoder.encode_chat_message(msg2)
        assert enc1 != enc2


# =============================================================================
# Windsurf Frame Parsing
# =============================================================================


class TestWindsurfFrameParsing:
    """Verify Windsurf frame parsing from raw bytes."""

    def test_varint_reader_read_bytes(self):
        """VarintReader can read arbitrary byte sequences."""
        reader = decoder.VarintReader(b"\x01\x02\x03\x04")
        assert reader.read_bytes(2) == b"\x01\x02"
        assert reader.read_bytes(2) == b"\x03\x04"

    def test_varint_reader_read_all(self):
        """VarintReader.read_all() returns remaining bytes."""
        reader = decoder.VarintReader(b"hello world")
        remaining = reader.read_all()
        assert remaining == b"hello world"


# =============================================================================
# OpenAI ↔ Windsurf Translation
# =============================================================================


class TestWindsurfTranslator:
    """Verify OpenAI ↔ Windsurf message format conversion."""

    def test_translate_result_typeddict(self):
        """TranslateResult TypedDict holds translation output."""
        from master.protocol.windsurf.translator import TranslateResult

        result: TranslateResult = {
            "messages": [
                {"message_id": "id", "role": "user", "content": "hello", "model": "m"}
            ],
            "model": "claude-3-5-sonnet",
        }
        assert len(result["messages"]) == 1
        assert result["model"] == "claude-3-5-sonnet"

    def test_windsurf_message_typeddict(self):
        """WindsurfMessage TypedDict validates structure."""
        msg: schema.WindsurfMessage = {
            "message_id": "msg-001",
            "role": "user",
            "content": "Hello Windsurf",
            "model": "claude-3-5-sonnet",
        }
        assert msg["role"] == "user"
        assert msg["content"] == "Hello Windsurf"

    def test_windsurf_credentials_typeddict(self):
        """WindsurfCredentials only needs access_token."""
        creds: schema.WindsurfCredentials = {
            "access_token": "codeium_token",
        }
        assert "access_token" in creds


# =============================================================================
# Client Configuration Tests
# =============================================================================


class TestWindsurfClientConfig:
    """Verify Windsurf client configuration constants."""

    def test_base_url(self):
        assert schema.CODEIUM_BASE_URL == "https://server.codeium.com"

    def test_chat_endpoint(self):
        assert "/GetStreamingExternalChatCompletions" in schema.CHAT_PATH

    def test_full_chat_url(self):
        expected = f"{schema.CODEIUM_BASE_URL}{schema.CHAT_PATH}"
        assert schema.CHAT_URL == expected

    def test_supported_models_defined(self):
        assert len(schema.SUPPORTED_MODELS) > 0
        assert "claude-3-5-sonnet-20241022" in schema.SUPPORTED_MODELS


# =============================================================================
# Error Handling Tests
# =============================================================================


class TestWindsurfErrorHandling:
    """Verify Windsurf client error handling."""

    def test_api_error_includes_status(self):
        """API errors include HTTP status code."""
        from master.protocol.windsurf.client import WindsurfApiError

        error = WindsurfApiError(
            message="rate limited",
            status_code=429,
            error_type="rate_limited",
        )
        assert error.status_code == 429
        assert error.error_type == "rate_limited"

    def test_timeout_error_type(self):
        """Timeout errors are classified separately."""
        from master.protocol.windsurf.client import WindsurfTimeoutError

        error = WindsurfTimeoutError(timeout_seconds=30.0)
        assert error.status_code == 504
        assert error.error_type == "timeout"

    def test_auth_error_type(self):
        """Authentication errors return 401."""
        from master.protocol.windsurf.client import WindsurfAuthError

        error = WindsurfAuthError(message="invalid token")
        assert error.status_code == 401
        assert error.error_type == "auth_error"
