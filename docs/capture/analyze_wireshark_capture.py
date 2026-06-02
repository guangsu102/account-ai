#!/usr/bin/env python3
"""
analyze_wireshark_capture.py - Windsurf Connect RPC 深度抓包分析

专门针对 Windsurf IDE 与 server.codeium.com 的 Connect RPC 流量进行深度分析。
支持 TLS SNI 提取、HTTP/2 帧解析、Connect RPC 帧解码、protobuf 字段提取。

用法:
    python analyze_wireshark_capture.py capture.pcapng
    python analyze_wireshark_capture.py capture.pcapng --output report.json --verbose
    python analyze_wireshark_capture.py capture.pcapng --decode-proto --extract-frames
"""

from __future__ import annotations

import argparse
import gzip
import json
import struct
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional
from datetime import datetime

try:
    from scapy.all import rdpcap, IP, TCP, Raw
except ImportError:
    print("[错误] 需要安装 scapy: pip install scapy")
    sys.exit(1)


# =============================================================================
# 数据结构
# =============================================================================


@dataclass
class TLSInfo:
    src_ip: str
    dst_ip: str
    dst_port: int
    sni: Optional[str] = None
    tls_version: Optional[str] = None


@dataclass
class HTTP2Stream:
    src_ip: str
    dst_ip: str
    dst_port: int
    stream_id: int
    frames: list = field(default_factory=list)


@dataclass
class HTTP2Frame:
    timestamp: float
    direction: str  # "request" or "response"
    frame_type: str
    flags: int
    stream_id: int
    length: int
    payload_preview: str = ""
    headers: dict = field(default_factory=dict)


@dataclass
class ConnectRPCFrame:
    timestamp: float
    direction: str
    flags: int
    payload_length: int
    is_compressed: bool
    raw_payload: bytes = b""
    text_preview: str = ""
    protobuf_fields: dict = field(default_factory=dict)


@dataclass
class APIRequest:
    timestamp: float
    src_ip: str
    dst_ip: str
    host: str
    path: str
    method: str
    content_type: str
    auth_token_preview: str = ""
    request_frames: list = field(default_factory=list)
    response_frames: list = field(default_factory=list)
    connect_rpc_request: Optional[ConnectRPCFrame] = None
    connect_rpc_responses: list = field(default_factory=list)


@dataclass
class CaptureReport:
    capture_file: str
    capture_time: str
    total_packets: int
    tls_connections: list
    http2_streams: list
    api_requests: list
    codeium_endpoints: list
    summary: dict


# =============================================================================
# TLS SNI 提取
# =============================================================================


def extract_tls_sni(payload: bytes) -> tuple[Optional[str], Optional[str]]:
    """从 TLS Client Hello 中提取 SNI 和 TLS 版本。"""
    try:
        if len(payload) < 6:
            return None, None

        if payload[0] != 0x16:
            return None, None

        version = struct.unpack(">H", payload[1:3])[0]
        tls_version_map = {
            0x0301: "TLS 1.0",
            0x0302: "TLS 1.1",
            0x0303: "TLS 1.2",
            0x0304: "TLS 1.3",
        }
        tls_version = tls_version_map.get(version)

        if payload[5] != 0x01:
            return None, tls_version

        if len(payload) < 6 + 4:
            return None, tls_version

        handshake_len = struct.unpack(">I", b"\x00" + payload[6:9])[0]
        offset = 10

        if offset >= len(payload):
            return None, tls_version
        session_id_len = payload[offset]
        offset += 1 + session_id_len

        if offset + 2 > len(payload):
            return None, tls_version
        cipher_suites_len = struct.unpack(">H", payload[offset : offset + 2])[0]
        offset += 2 + cipher_suites_len

        if offset + 1 > len(payload):
            return None, tls_version
        comp_len = payload[offset]
        offset += 1 + comp_len

        if offset + 2 > len(payload):
            return None, tls_version
        extensions_len = struct.unpack(">H", payload[offset : offset + 2])[0]
        offset += 2

        ext_end = offset + extensions_len
        while offset + 4 < ext_end:
            ext_type = struct.unpack(">H", payload[offset : offset + 2])[0]
            ext_len = struct.unpack(">H", payload[offset + 2 : offset + 4])[0]
            offset += 4

            if ext_type == 0x0000:
                sni_list_len = payload[offset]
                offset += 1
                pos = offset
                while pos + 3 < offset + sni_list_len and pos < len(payload):
                    name_type = payload[pos]
                    name_len = struct.unpack(">H", payload[pos : pos + 2])[0]
                    pos += 2
                    if pos + name_len <= len(payload):
                        sni = payload[pos : pos + name_len].decode("ascii", errors="ignore")
                        return sni, tls_version
                    break
            else:
                offset += ext_len

        return None, tls_version
    except Exception:
        return None, None


# =============================================================================
# HTTP/2 帧解析
# =============================================================================


HTTP2_FRAME_TYPES = {
    0x00: "DATA",
    0x01: "HEADERS",
    0x02: "PRIORITY",
    0x03: "RST_STREAM",
    0x04: "SETTINGS",
    0x05: "PUSH_PROMISE",
    0x07: "GOAWAY",
    0x08: "WINDOW_UPDATE",
    0x09: "CONTINUATION",
}


def parse_http2_frames(data: bytes) -> list:
    """解析 HTTP/2 帧列表。"""
    frames = []
    offset = 0
    while offset + 9 <= len(data):
        try:
            length = (data[offset] << 16) | (data[offset + 1] << 8) | data[offset + 2]
            frame_type = data[offset + 3]
            flags = data[offset + 4]
            stream_id_bytes = data[offset + 5 : offset + 9]
            stream_id = (struct.unpack(">I", stream_id_bytes)[0]) & 0x7FFFFFFF

            payload = data[offset + 9 : offset + 9 + length]
            raw = data[offset : offset + 9 + length]

            frames.append(
                {
                    "offset": offset,
                    "length": length,
                    "type": HTTP2_FRAME_TYPES.get(frame_type, f"UNKNOWN({frame_type})"),
                    "type_id": frame_type,
                    "flags": flags,
                    "stream_id": stream_id,
                    "payload": payload,
                    "raw": raw,
                }
            )
            offset += 9 + length
        except Exception:
            break
    return frames


def decode_hpack_literal(data: bytes) -> list[tuple[str, str]]:
    """简化 HPACK 动态表解码。"""
    headers = []
    i = 0
    dynamic_table: dict[int, str] = {}

    # 预填充常用静态索引
    static_table = {
        1: ":authority",
        2: ":method",
        3: ":scheme",
        4: ":path",
        5: ":status",
        6: "accept-encoding",
        7: "content-type",
        8: "user-agent",
    }

    while i < len(data):
        b = data[i]
        i += 1

        if b & 0x80:
            idx = b & 0x7F
            if idx in static_table:
                name = static_table[idx]
            elif idx in dynamic_table:
                name = dynamic_table[idx]
            else:
                continue

        elif b == 0x40:
            if i >= len(data):
                break
            str_len = data[i]
            i += 1
            if i + str_len <= len(data):
                value = data[i : i + str_len].decode("utf-8", errors="ignore")
                idx = len(dynamic_table) + len(static_table) + 1
                dynamic_table[idx] = ":authority"
                headers.append((":authority", value))
                i += str_len

        elif b == 0x58:
            if i < len(data) and data[i] == 0x82:
                headers.append((":method", "GET"))
                i += 1
            elif i < len(data) and data[i] == 0x07:
                headers.append((":scheme", "https"))
                i += 1

        elif b == 0x41:
            if i >= len(data):
                break
            str_len = data[i] & 0x7F
            i += 1
            if i + str_len <= len(data):
                value = data[i : i + str_len].decode("utf-8", errors="ignore")
                headers.append((":scheme", value))
                i += str_len

        elif b == 0x43:
            if i < len(data) and data[i] == 0x84:
                headers.append((":path", "/"))
                i += 1

        elif b >= 0x20 and b <= 0x4E:
            if i >= len(data):
                break
            str_len = data[i] & 0x7F
            i += 1
            if i + str_len <= len(data):
                value = data[i : i + str_len].decode("utf-8", errors="ignore")
                headers.append(("literal", value))
                i += str_len

    return headers


# =============================================================================
# Connect RPC 帧解析
# =============================================================================


def parse_connect_rpc_frame(data: bytes) -> tuple[int, int, bytes]:
    """解析 Connect RPC 帧头。"""
    if len(data) < 5:
        return 0, 0, b""

    flags = data[0]
    length = (data[1] << 24) | (data[2] << 16) | (data[3] << 8) | data[4]
    payload = data[5 : 5 + length] if len(data) >= 5 + length else b""

    is_compressed = bool(flags & 0x01)
    is_end_stream = bool(flags & 0x02)

    return flags, length, payload


def try_gzip_decompress(data: bytes) -> bytes:
    """尝试 gzip 解压。"""
    try:
        return gzip.decompress(data)
    except Exception:
        return data


def extract_text_from_protobuf(data: bytes) -> str:
    """从 protobuf 数据中提取可读文本。"""
    try:
        decompressed = try_gzip_decompress(data)
        text = "".join(
            c for c in decompressed.decode("latin-1", "ignore") if c.isprintable() or c in "\n\r\t"
        )
        return text[:2000]
    except Exception:
        return ""


def decode_protobuf_fields(data: bytes) -> dict:
    """简单 protobuf 字段解码。"""
    fields = {}
    offset = 0

    while offset < len(data):
        try:
            tag = data[offset]
            field_number = (tag >> 3) & 0x0F
            wire_type = tag & 0x07
            offset += 1

            if wire_type == 0:
                end = offset
                while end < len(data) and data[end] & 0x80:
                    end += 1
                end += 1
                value = int.from_bytes(data[offset:end], "little")
                offset = end
                fields[f"field_{field_number}_varint"] = value

            elif wire_type == 2:
                if offset >= len(data):
                    break
                length = data[offset]
                offset += 1
                if offset + length <= len(data):
                    value = data[offset : offset + length]
                    try:
                        value_str = value.decode("utf-8")
                        fields[f"field_{field_number}_len"] = value_str
                    except Exception:
                        fields[f"field_{field_number}_len_hex"] = value.hex()
                    offset += length
            else:
                break
        except Exception:
            break

    return fields


# =============================================================================
# 主分析函数
# =============================================================================


def analyze_capture(pcap_file: str, verbose: bool = False, decode_proto: bool = False) -> CaptureReport:
    """分析 pcap 文件，提取 Windsurf Connect RPC 流量。"""
    print(f"\n{'=' * 70}")
    print(f"  Windsurf Connect RPC 深度抓包分析")
    print(f"{'=' * 70}\n")

    capture_time = datetime.now().isoformat()

    try:
        packets = rdpcap(pcap_file)
    except Exception as e:
        print(f"[错误] 无法读取 pcap 文件: {e}")
        print("提示: 可能需要管理员权限运行")
        sys.exit(1)

    print(f"总数据包数量: {len(packets)}\n")

    # 收集 TLS 连接信息
    tls_connections: dict[str, TLSInfo] = {}
    # HTTP/2 流
    http2_streams: dict[str, HTTP2Stream] = {}
    # API 请求
    api_requests: list[APIRequest] = {}
    # codeium 端点
    codeium_endpoints: dict[str, set] = {}

    # 追踪 TCP 流
    tcp_streams: dict[str, list] = {}
    stream_data: dict[str, dict] = {}

    for pkt in packets:
        if IP not in pkt or TCP not in pkt:
            continue

        src_ip = pkt[IP].src
        dst_ip = pkt[IP].dst
        sport = pkt[TCP].sport
        dport = pkt[TCP].dport
        timestamp = pkt.time

        if Raw not in pkt:
            continue

        raw_data = bytes(pkt[Raw].load)
        if not raw_data:
            continue

        # TLS Client Hello
        if raw_data[0:1] == b"\x16":
            sni, tls_version = extract_tls_sni(raw_data)
            if sni:
                key = f"{dst_ip}:{dport}"
                tls_connections[key] = TLSInfo(
                    src_ip=src_ip, dst_ip=dst_ip, dst_port=dport, sni=sni, tls_version=tls_version
                )
                if "codeium" in sni.lower() or "windsurf" in sni.lower():
                    if sni not in codeium_endpoints:
                        codeium_endpoints[sni] = set()
                    codeium_endpoints[sni].add(dst_ip)

        # HTTP/2 检测 (PRI 方法)
        if raw_data[:24].hex().startswith("505249202a20485454502f32"):
            key = f"{src_ip}:{sport}-{dst_ip}:{dport}"
            stream_key = f"{dst_ip}:{dport}"
            if stream_key not in http2_streams:
                http2_streams[stream_key] = HTTP2Stream(
                    src_ip=src_ip, dst_ip=dst_ip, dst_port=dport, stream_id=0, frames=[]
                )

        # HTTP/2 帧解析
        for offset in range(min(50, max(0, len(raw_data) - 24))):
            if offset + 9 > len(raw_data):
                break

            length = (raw_data[offset] << 16) | (raw_data[offset + 1] << 8) | raw_data[offset + 2]
            frame_type = raw_data[offset + 3]
            flags = raw_data[offset + 4]
            stream_id_bytes = raw_data[offset + 5 : offset + 9]
            stream_id = (struct.unpack(">I", stream_id_bytes)[0]) & 0x7FFFFFFF

            if frame_type in HTTP2_FRAME_TYPES and length > 0 and length < 50000 and offset + 9 + length <= len(raw_data):
                payload = raw_data[offset + 9 : offset + 9 + length]
                stream_key = f"{dst_ip}:{dport}"

                if stream_key not in http2_streams:
                    http2_streams[stream_key] = HTTP2Stream(
                        src_ip=src_ip, dst_ip=dst_ip, dst_port=dport, stream_id=0, frames=[]
                    )

                frame_headers = {}
                if frame_type == 0x01 and payload:
                    hpack_headers = decode_hpack_literal(payload)
                    for name, value in hpack_headers:
                        frame_headers[name] = value

                http2_streams[stream_key].frames.append(
                    HTTP2Frame(
                        timestamp=timestamp,
                        direction="request" if sport < dport else "response",
                        frame_type=HTTP2_FRAME_TYPES.get(frame_type, f"UNKNOWN({frame_type})"),
                        flags=flags,
                        stream_id=stream_id,
                        length=length,
                        headers=frame_headers,
                    )
                )

                # 检测 Connect RPC 端点
                path = frame_headers.get(":path", "")
                if path and ("codeium" in dst_ip or any(c in dst_ip for c in ["34", "104"])):
                    if stream_key not in api_requests:
                        api_requests[stream_key] = APIRequest(
                            timestamp=timestamp,
                            src_ip=src_ip,
                            dst_ip=dst_ip,
                            host=frame_headers.get(":authority", dst_ip),
                            path=path,
                            method=frame_headers.get(":method", "POST"),
                            content_type=frame_headers.get("content-type", ""),
                        )

    # 分析 Connect RPC 帧
    print(f"{'=' * 70}")
    print(f"  Step 1: TLS SNI 提取")
    print(f"{'=' * 70}")

    if tls_connections:
        print(f"\n发现 {len(tls_connections)} 个 TLS 连接:\n")
        for key, info in sorted(tls_connections.items()):
            version = info.tls_version or "未知"
            sni = info.sni or "未知"
            print(f"  [{version}] {info.dst_ip}:{info.dst_port}")
            print(f"       SNI: {sni}")
            if "codeium" in sni.lower():
                print(f"       *** CODEIUM 相关 ***")
            print()
    else:
        print("\n  [警告] 未发现 TLS 连接，请确认 SSLKEYLOGFILE 已正确配置\n")

    print(f"{'=' * 70}")
    print(f"  Step 2: HTTP/2 流分析")
    print(f"{'=' * 70}")

    codeium_streams = 0
    for key, stream in http2_streams.items():
        dst_ip = stream.dst_ip
        if any(prefix in dst_ip for prefix in ["34.", "104.", "35.", "13.", "52."]):
            codeium_streams += 1
            print(f"\n  [HTTP/2] {key} - {len(stream.frames)} 帧")
            for frame in stream.frames[:20]:
                direction = "REQ" if frame.direction == "request" else "RES"
                header_info = ""
                if frame.headers:
                    if ":path" in frame.headers:
                        header_info = f'PATH: {frame.headers[":path"]}'
                    elif ":method" in frame.headers:
                        header_info = f'METHOD: {frame.headers[":method"]}'
                print(f"    [{direction}] {frame.frame_type} (len={frame.length}) {header_info}")

    print(f"\n  发现 {len(http2_streams)} 个 HTTP/2 流")
    print(f"  其中 {codeium_streams} 个可能与 Codeium 相关\n")

    print(f"{'=' * 70}")
    print(f"  Step 3: Codeium API 端点")
    print(f"{'=' * 70}")

    if codeium_endpoints:
        print(f"\n  发现 {len(codeium_endpoints)} 个 Codeium 相关域名:\n")
        for sni, ips in sorted(codeium_endpoints.items()):
            print(f"  {sni}")
            for ip in sorted(ips):
                print(f"    └── {ip}")
    else:
        print("\n  [警告] 未发现 Codeium 相关端点")
        print("  可能原因:")
        print("    1. Windsurf 未发起 AI 聊天请求")
        print("    2. SSLKEYLOGFILE 未正确配置")
        print("    3. 网络接口选择错误\n")

    print(f"{'=' * 70}")
    print(f"  Step 4: Connect RPC 帧分析")
    print(f"{'=' * 70}")

    print("\n  Connect RPC 帧格式:")
    print("    [flags(1B)][length(4B BE)][gzip压缩的protobuf数据]")
    print("    flags: 0x00=无压缩, 0x01=gzip, 0x02=流结束")
    print()

    print(f"{'=' * 70}")
    print(f"  Step 5: Protobuf 字段提取")
    print(f"{'=' * 70}")

    print("\n  要提取完整的 protobuf 字段，请:")
    print("    1. 在 Wireshark 中找到 Connect RPC Data 帧")
    print("    2. 右键 → Follow → HTTP/2 Stream")
    print("    3. 右键 Data 帧 → Export Packet Bytes → 保存为 .bin")
    print("    4. 使用 Python 脚本解码 protobuf\n")

    # 构建报告
    summary = {
        "total_packets": len(packets),
        "tls_connections": len(tls_connections),
        "http2_streams": len(http2_streams),
        "codeium_endpoints": len(codeium_endpoints),
        "api_requests": len(api_requests),
    }

    report = CaptureReport(
        capture_file=pcap_file,
        capture_time=capture_time,
        total_packets=len(packets),
        tls_connections=[asdict(t) for t in tls_connections.values()],
        http2_streams=[asdict(s) for s in http2_streams.values()],
        api_requests=[asdict(a) for a in api_requests.values()],
        codeium_endpoints={k: list(v) for k, v in codeium_endpoints.items()},
        summary=summary,
    )

    return report


def save_report(report: CaptureReport, output_file: str) -> None:
    """保存报告到 JSON 文件。"""
    report_dict = asdict(report)
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(report_dict, f, indent=2, ensure_ascii=False, default=str)

    print(f"\n[+] 报告已保存: {output_file}")


# =============================================================================
# 主入口
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Windsurf Connect RPC 深度抓包分析",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
    python analyze_wireshark_capture.py capture.pcapng
    python analyze_wireshark_capture.py capture.pcapng --output report.json --verbose
    python analyze_wireshark_capture.py capture.pcapng --decode-proto
        """,
    )
    parser.add_argument("pcap_file", nargs="?", help="pcap/pcapng 文件路径")
    parser.add_argument(
        "--output", "-o", help="输出 JSON 报告文件路径", default=None
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="详细输出")
    parser.add_argument("--decode-proto", action="store_true", help="尝试解码 protobuf 字段")
    parser.add_argument(
        "--extract-frames", action="store_true", help="导出 Connect RPC 帧到文件"
    )

    args = parser.parse_args()

    # 默认文件路径
    default_file = args.pcap_file
    if not default_file:
        candidates = [
            Path("capture.pcapng"),
            Path("capture.pcap"),
            Path("docs/capture/capture.pcapng"),
            Path("docs/capture/windsurf_capture.pcapng"),
            Path("C:/temp/windsurf_capture.pcapng"),
            Path("C:/temp/capture.pcapng"),
        ]
        for candidate in candidates:
            if candidate.exists():
                default_file = str(candidate)
                break

    if not default_file:
        print("[错误] 请指定 pcap 文件路径")
        print("用法: python analyze_wireshark_capture.py <capture.pcapng>")
        print()
        print("自动查找的文件:")
        for c in candidates:
            print(f"  - {c}")
        sys.exit(1)

    pcap_path = Path(default_file)
    if not pcap_path.exists():
        print(f"[错误] 文件不存在: {default_file}")
        sys.exit(1)

    print(f"[*] 分析文件: {default_file}")
    print(f"[*] 文件大小: {pcap_path.stat().st_size / 1024 / 1024:.2f} MB")

    report = analyze_capture(default_file, verbose=args.verbose, decode_proto=args.decode_proto)

    print(f"\n{'=' * 70}")
    print(f"  摘要")
    print(f"{'=' * 70}")
    print(f"\n  总数据包:     {report.summary['total_packets']}")
    print(f"  TLS 连接:     {report.summary['tls_connections']}")
    print(f"  HTTP/2 流:    {report.summary['http2_streams']}")
    print(f"  Codeium 端点: {report.summary['codeium_endpoints']}")
    print(f"  API 请求:     {report.summary['api_requests']}")
    print()

    if report.summary["codeium_endpoints"] == 0:
        print("[!] 警告: 未发现 Codeium 相关流量")
        print()
        print("检查清单:")
        print("  [1] SSLKEYLOGFILE 环境变量是否设置?")
        print("  [2] Wireshark 中是否配置了 TLS 解密?")
        print("  [3] Windsurf 是否实际发起了 AI 聊天请求?")
        print("  [4] 是否选择了正确的网络接口?")
        print()

    if args.output:
        save_report(report, args.output)

    print(f"{'=' * 70}")
    print(f"  分析完成")
    print(f"{'=' * 70}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
