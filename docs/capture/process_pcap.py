#!/usr/bin/env python3
"""
process_pcap.py - 处理 Wireshark pcap 文件，提取 Windsurf/Cursor API 流量

用法:
    python process_pcap.py capture.pcap
    python process_pcap.py capture.pcap --output report.json
"""

import argparse
import json
import sys
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from typing import Optional
import struct
import gzip

try:
    from scapy.all import rdpcap, IP, TCP, Raw
    SCAPY_AVAILABLE = True
except ImportError:
    SCAPY_AVAILABLE = False
    print("[警告] scapy 未安装，请运行: pip install scapy")


@dataclass
class HTTP2Frame:
    """HTTP/2 帧结构"""
    length: int
    type: int
    flags: int
    stream_id: int
    payload: bytes
    raw: bytes

    @property
    def type_name(self) -> str:
        names = {0: "DATA", 1: "HEADERS", 2: "SETTINGS", 3: "PING",
                 4: "GOAWAY", 5: "WINDOW_UPDATE", 6: "CONTINUATION", 7: "PING"}
        return names.get(self.type, f"UNKNOWN({self.type})")


@dataclass
class APICall:
    """API 调用记录"""
    timestamp: float
    src_ip: str
    dst_ip: str
    dst_host: str
    path: str
    method: str
    content_type: str
    protocol: str  # HTTP/1.1, h2 (HTTP/2)
    request_data: Optional[bytes] = None
    request_headers: dict = field(default_factory=dict)
    response_data: Optional[bytes] = None
    response_headers: dict = field(default_factory=dict)
    is_websocket: bool = False
    is_tls: bool = False
    tls_sni: Optional[str] = None


def parse_http2_frames(data: bytes) -> list[HTTP2Frame]:
    """解析 HTTP/2 帧"""
    frames = []
    offset = 0
    while offset < len(data) - 9:
        try:
            # HTTP/2 frame header: 3 bytes length + 1 byte type + 1 byte flags + 4 bytes stream id
            length = (data[offset] << 16) | (data[offset+1] << 8) | data[offset+2]
            frame_type = data[offset + 3]
            flags = data[offset + 4]
            stream_id = struct.unpack(">I", data[offset+5:offset+9])[0] & 0x7FFFFFFF
            payload = data[offset+9:offset+9+length]
            raw = data[offset:offset+9+length]

            frames.append(HTTP2Frame(
                length=length,
                type=frame_type,
                flags=flags,
                stream_id=stream_id,
                payload=payload,
                raw=raw
            ))
            offset += 9 + length
        except Exception:
            break
    return frames


def try_gzip_decompress(data: bytes) -> bytes:
    """尝试 gzip 解压"""
    try:
        return gzip.decompress(data)
    except Exception:
        return data


def parse_connect_rpc_headers(data: bytes) -> dict[str, str]:
    """解析 Connect RPC 请求头（简单实现）"""
    headers = {}
    try:
        text = data.decode('utf-8', errors='ignore')
        for line in text.split('\r\n')[:30]:
            if ':' in line:
                key, value = line.split(':', 1)
                headers[key.strip().lower()] = value.strip()
    except Exception:
        pass
    return headers


def extract_text_from_protobuf(data: bytes) -> str:
    """从 Protobuf 数据中提取可读文本"""
    try:
        # 尝试解压
        decompressed = try_gzip_decompress(data)
        # 提取可打印字符
        text = ''.join(c for c in decompressed.decode('latin-1', errors='ignore') if c.isprintable() or c in '\n\r\t')
        return text[:2000]  # 限制长度
    except Exception:
        return ""


def parse_pcap_scapy(pcap_file: str) -> list[APICall]:
    """使用 Scapy 解析 pcap 文件"""
    calls = []

    try:
        packets = rdpcap(pcap_file)
    except Exception as e:
        print(f"[错误] 无法读取 pcap 文件: {e}")
        return []

    # 追踪 HTTP/2 连接
    http2_streams = defaultdict(list)
    connections = {}

    for pkt in packets:
        if not pkt.haslayer(IP):
            continue

        ip_src = pkt[IP].src
        ip_dst = pkt[IP].dst

        if not pkt.haslayer(TCP):
            continue

        sport = pkt[TCP].sport
        dport = pkt[TCP].dport

        # 只关注目标端口 443
        if dport not in [443, 8443]:
            continue

        # 查找 SNI (TLS Client Hello)
        tls_sni = None
        is_tls = False
        if pkt.haslayer(Raw):
            raw_data = bytes(pkt[Raw].load)
            if len(raw_data) > 5 and raw_data[0] == 0x16:  # TLS Handshake
                is_tls = True
                # 简单提取 SNI
                try:
                    text = raw_data.decode('latin-1', errors='ignore')
                    if 'server_name' in text.lower():
                        idx = text.lower().find('server_name')
                        snip = text[idx:idx+100]
                        # 提取域名
                        for part in snip.split('\\x'):
                            if len(part) >= 6:
                                try:
                                    domain = bytes.fromhex(part[:6]).decode('ascii', errors='ignore')
                                    if '.' in domain and len(domain) > 4:
                                        tls_sni = domain
                                        break
                                except:
                                    pass
                except:
                    pass

        # 存储连接信息
        conn_key = f"{ip_src}:{sport}-{ip_dst}:{dport}"
        if pkt.haslayer(Raw):
            data = bytes(pkt[Raw].load)
            if len(data) > 0:
                connections[conn_key] = {
                    'src': ip_src,
                    'dst': ip_dst,
                    'dport': dport,
                    'tls_sni': tls_sni,
                    'is_tls': is_tls
                }

                # 检测 HTTP 请求
                try:
                    text = data[:500].decode('utf-8', errors='ignore')

                    if text.startswith('POST ') or text.startswith('GET ') or text.startswith('PRI '):
                        lines = text.split('\r\n')
                        if len(lines) >= 2:
                            first_line = lines[0].split(' ')
                            method = first_line[0]
                            path = first_line[1] if len(first_line) > 1 else "/"

                            # 解析 headers
                            headers = {}
                            for line in lines[1:]:
                                if ':' in line:
                                    k, v = line.split(':', 1)
                                    headers[k.strip().lower()] = v.strip()

                            host = headers.get('host', ip_dst)

                            # 过滤目标域名
                            target_domains = ['codeium.com', 'cursor.sh', 'windsurf.com']
                            if any(d in host for d in target_domains):
                                call = APICall(
                                    timestamp=pkt.time,
                                    src_ip=ip_src,
                                    dst_ip=ip_dst,
                                    dst_host=host,
                                    path=path,
                                    method=method,
                                    content_type=headers.get('content-type', ''),
                                    protocol='h2' if ':443' in host or is_tls else 'HTTP/1.1',
                                    request_data=data[:1000],
                                    request_headers=headers,
                                    tls_sni=tls_sni,
                                    is_tls=is_tls
                                )
                                calls.append(call)
                                print(f"[+] 捕获请求: {method} https://{host}{path}")
                except:
                    pass

                # 检测 HTTP/2 帧 (以 PRI 开始的是 HTTP/2  preface)
                if data[:24].hex().startswith('505249202a20485454502f32'):
                    call = APICall(
                        timestamp=pkt.time,
                        src_ip=ip_src,
                        dst_ip=ip_dst,
                        dst_host=connections[conn_key].get('tls_sni', ip_dst),
                        path="/",
                        method="HTTP/2",
                        content_type="application/connect+proto",
                        protocol="h2",
                        request_data=data[:500],
                        tls_sni=tls_sni,
                        is_tls=True
                    )
                    calls.append(call)
                    print(f"[+] 捕获 HTTP/2 连接: {ip_dst}")

    return calls


def main():
    parser = argparse.ArgumentParser(description='处理 Wireshark pcap 文件，提取 API 流量')
    parser.add_argument('pcap_file', help='pcap 文件路径')
    parser.add_argument('--output', '-o', help='输出 JSON 文件路径')
    parser.add_argument('--verbose', '-v', action='store_true', help='详细输出')
    args = parser.parse_args()

    if not SCAPY_AVAILABLE:
        print("\n[错误] 需要安装 scapy 库:")
        print("  pip install scapy")
        return 1

    pcap_path = Path(args.pcap_file)
    if not pcap_path.exists():
        print(f"[错误] 文件不存在: {args.pcap_file}")
        return 1

    print(f"\n[*] 开始解析: {args.pcap_file}")
    print(f"[*] 文件大小: {pcap_path.stat().st_size / 1024 / 1024:.2f} MB\n")

    calls = parse_pcap_scapy(args.pcap_file)

    print(f"\n[*] 共发现 {len(calls)} 个 API 调用")

    # 按域名分组统计
    by_host = defaultdict(list)
    for call in calls:
        by_host[call.dst_host].append(call)

    print("\n" + "=" * 60)
    print("按域名统计:")
    print("=" * 60)
    for host, host_calls in sorted(by_host.items()):
        print(f"\n{host} ({len(host_calls)} 次调用)")
        for call in host_calls[:5]:  # 最多显示 5 个
            print(f"  - {call.method} {call.path}")

    # 生成报告
    report = {
        'summary': {
            'total_calls': len(calls),
            'capture_file': str(args.pcap_file),
            'capture_size_mb': round(pcap_path.stat().st_size / 1024 / 1024, 2),
        },
        'by_host': {host: len(calls) for host, calls in by_host.items()},
        'calls': [asdict(c) for c in calls]
    }

    # 输出到文件
    if args.output:
        with open(args.output, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        print(f"\n[+] 报告已保存: {args.output}")
    else:
        # 默认保存到 pcap_file_report.json
        report_path = pcap_path.with_name(f"{pcap_path.stem}_report.json")
        with open(report_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        print(f"\n[+] 报告已保存: {report_path}")

    # 重点关注 Windsurf/Cursor 相关
    print("\n" + "=" * 60)
    print("重点 API 分析:")
    print("=" * 60)

    key_calls = [c for c in calls if 'codeium' in c.dst_host.lower() or 'cursor' in c.dst_host.lower()]

    if key_calls:
        print(f"\n发现 {len(key_calls)} 个 Windsurf/Cursor 相关 API 调用\n")
        for call in key_calls:
            print(f"目标: {call.dst_host}")
            print(f"  方法: {call.method} {call.path}")
            print(f"  协议: {call.protocol}")
            print(f"  Content-Type: {call.content_type}")
            print(f"  TLS SNI: {call.tls_sni or 'N/A'}")
            if call.request_headers:
                print(f"  请求头:")
                for k, v in list(call.request_headers.items())[:10]:
                    print(f"    {k}: {v[:100]}")
            print()
    else:
        print("\n[警告] 未发现 Windsurf/Cursor 相关 API 调用")
        print("\n可能原因:")
        print("  1. Windsurf 未运行或未发起聊天请求")
        print("  2. SSLKEYLOGFILE 未正确设置")
        print("  3. Wireshark 未加载 SSLKEYLOGFILE")
        print("\n请检查:")
        print("  1. SSLKEYLOGFILE=C:\\temp\\ssl_key.log 环境变量")
        print("  2. Wireshark: Edit -> Preferences -> TLS -> (Pre)-Master-Secret log filename")
        print("  3. 重新启动 Windsurf 并发起聊天")

    return 0


if __name__ == '__main__':
    sys.exit(main())
