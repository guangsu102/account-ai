#!/usr/bin/env python3
"""Quick test: does server.codeium.com accept Windsurf tokens?"""
import asyncio
import gzip
import json
import os
import httpx

TOKEN = os.getenv("WINDSURF_TEST_TOKEN", "sk-ws-01-REDACTED")

def encode_varint(value):
    value = value & 0xFFFFFFFFFFFFFFFF
    chunks = []
    while value >= 0x80:
        chunks.append((value & 0x7F) | 0x80)
        value >>= 7
    chunks.append(value & 0x7F)
    return bytes(chunks)

def ef(fn, wt, val):
    tag = (fn << 3) | wt
    tb = encode_varint(tag)
    if wt == 0:
        return tb + encode_varint(int(val) if isinstance(val, str) else val)
    if wt == 2:
        if isinstance(val, str):
            d = val.encode("utf-8")
        elif isinstance(val, bytes):
            d = val
        else:
            d = b""
        return tb + encode_varint(len(d)) + d
    return b""

def concat(*parts):
    total = sum(len(p) for p in parts)
    r = bytearray(total)
    off = 0
    for p in parts:
        r[off:off+len(p)] = p
        off += len(p)
    return bytes(r)

def wrap_frame(payload):
    compressed = gzip.compress(payload)
    return bytes([0x01, (len(compressed)>>24)&0xFF, (len(compressed)>>16)&0xFF, (len(compressed)>>8)&0xFF, len(compressed)&0xFF]) + compressed

async def test(endpoint, name):
    """Send one probe and report."""
    msg_bytes = concat(ef(1, 2, "user"), ef(2, 2, "hello"))
    chat = concat(ef(1, 2, "test-id"), ef(2, 2, msg_bytes), ef(3, 2, "claude-3-5-sonnet-20241022"))
    req = concat(ef(1, 2, chat), ef(2, 0, 1))
    body = wrap_frame(req)

    headers = {
        "Authorization": f"Bearer {TOKEN}",
        "Content-Type": "application/connect+proto",
        "Accept": "application/connect+proto",
        "Accept-Encoding": "gzip",
    }

    async with httpx.AsyncClient(http2=True, timeout=httpx.Timeout(15.0, connect=5.0)) as client:
        resp = await client.post(endpoint, headers=headers, content=body)

        payload = b""
        if resp.content and len(resp.content) >= 5:
            payload_bytes = resp.content[5:]
            try:
                payload = gzip.decompress(payload_bytes)
            except Exception:
                payload = payload_bytes

        if payload:
            try:
                text = payload.decode("utf-8")
            except Exception:
                text = payload[:80].hex()
        else:
            text = "(empty)"

        err_code = ""
        try:
            parsed = json.loads(text)
            err_code = parsed.get("error", {}).get("code", "")
        except Exception:
            pass

        print(f"{name}: HTTP {resp.status_code} code={err_code!r} | {text[:100]}")
        return resp.status_code, err_code, text

async def main():
    print("Testing server.codeium.com vs server.self-serve.windsurf.com\n")

    # Test 1: server.codeium.com
    ep1 = "https://server.codeium.com/exa.api_server_pb.ApiServerService/GetStreamingExternalChatCompletions"
    print("--- server.codeium.com ---")
    await test(ep1, "  codeium.com")

    # Test 2: server.self-serve.windsurf.com
    ep2 = "https://server.self-serve.windsurf.com/exa.api_server_pb.ApiServerService/GetStreamingExternalChatCompletions"
    print("\n--- server.self-serve.windsurf.com ---")
    await test(ep2, "  self-serve")

    # Test 3: Try HTTP/1.1 to server.codeium.com (in case HTTP/2 is the issue)
    print("\n--- server.codeium.com HTTP/1.1 ---")
    async with httpx.AsyncClient(http2=False, timeout=httpx.Timeout(15.0, connect=5.0)) as client:
        msg_bytes = concat(ef(1, 2, "user"), ef(2, 2, "hello"))
        chat = concat(ef(1, 2, "test-id"), ef(2, 2, msg_bytes), ef(3, 2, "claude-3-5-sonnet-20241022"))
        req = concat(ef(1, 2, chat), ef(2, 0, 1))
        body = wrap_frame(req)
        headers = {
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/connect+proto",
            "Accept": "application/connect+proto",
            "Accept-Encoding": "gzip",
        }
        resp = await client.post(ep1, headers=headers, content=body)
        payload = b""
        if resp.content and len(resp.content) >= 5:
            try:
                payload = gzip.decompress(resp.content[5:])
            except Exception:
                payload = resp.content[5:]
        text = payload.decode("utf-8", errors="replace")[:100] if payload else "(empty)"
        print(f"  HTTP {resp.status_code} | {text}")

    print("\n--- Analysis ---")
    print("If server.codeium.com returns a DIFFERENT error than self-serve,")
    print("then Windsurf uses different APIs for each domain.")

if __name__ == "__main__":
    asyncio.run(main())
