#!/usr/bin/env python3
"""
Windsurf 抓包深度分析
提取 TLS SNI、HTTP/2 请求、API 端点等信息
"""

import sys
from pathlib import Path
from scapy.all import rdpcap, TCP, IP, Raw
import struct

def extract_tls_sni(payload: bytes) -> list:
    """从 TLS payload 中提取 SNI 主机名"""
    sni_list = []
    try:
        # TLS Handshake type = 0x01 (Client Hello)
        if len(payload) < 6:
            return sni_list

        # 跳过 TLS record header (至少 5 字节)
        record_type = payload[0]
        if record_type != 0x16:  # Handshake
            return sni_list

        # TLS Version
        version = struct.unpack('>H', payload[1:3])[0]

        # Handshake type
        handshake_type = payload[5]
        if handshake_type != 0x01:  # Client Hello
            return sni_list

        # Handshake length
        if len(payload) < 6 + 4:
            return sni_list
        handshake_len = struct.unpack('>I', b'\x00' + payload[6:9])[0]

        # Session ID length
        offset = 10
        if offset >= len(payload):
            return sni_list
        session_id_len = payload[offset]
        offset += 1 + session_id_len

        # Cipher suites length
        if offset + 2 > len(payload):
            return sni_list
        cipher_suites_len = struct.unpack('>H', payload[offset:offset+2])[0]
        offset += 2 + cipher_suites_len

        # Compression methods length
        if offset + 1 > len(payload):
            return sni_list
        comp_len = payload[offset]
        offset += 1 + comp_len

        # Extensions
        if offset + 2 > len(payload):
            return sni_list
        extensions_len = struct.unpack('>H', payload[offset:offset+2])[0]
        offset += 2

        ext_end = offset + extensions_len
        while offset + 4 < ext_end:
            ext_type = struct.unpack('>H', payload[offset:offset+2])[0]
            ext_len = struct.unpack('>H', payload[offset+2:offset+4])[0]
            offset += 4

            # SNI extension type = 0x0000
            if ext_type == 0x0000:
                sni_list_len = payload[offset]
                offset += 1
                while offset + 2 < offset + sni_list_len:
                    name_type = payload[offset]
                    name_len = struct.unpack('>H', payload[offset:offset+2])[0]
                    offset += 2
                    name = payload[offset:offset+name_len].decode('ascii', errors='ignore')
                    sni_list.append(name)
                    offset += name_len
            else:
                offset += ext_len

    except Exception as e:
        pass
    return sni_list


def analyze_pcap_deep(pcap_file: str):
    """深度分析 pcap 文件"""
    print(f"\n{'='*60}")
    print(f"  Windsurf 深度抓包分析")
    print(f"{'='*60}\n")

    packets = rdpcap(pcap_file)
    print(f"总数据包: {len(packets)}\n")

    # 第一步：收集所有 TLS Client Hello 的 SNI
    print(f"{'='*60}")
    print(f"  Step 1: TLS SNI 主机名提取")
    print(f"{'='*60}")
    all_sni = {}
    all_http2_headers = []

    for pkt in packets:
        if TCP in pkt and Raw in pkt:
            payload = bytes(pkt[Raw].load)

            # TLS Client Hello
            if payload[0:1] == b'\x16':  # TLS Handshake
                sni_list = extract_tls_sni(payload)
                for sni in sni_list:
                    if pkt[IP].dst not in all_sni:
                        all_sni[pkt[IP].dst] = set()
                    all_sni[pkt[IP].dst].add(sni)

    if all_sni:
        print(f"\n发现 {len(all_sni)} 个目标域名的 SNI:\n")
        for ip, snis in sorted(all_sni.items()):
            print(f"  IP: {ip}")
            for sni in sorted(snis):
                print(f"    └── {sni}")
    else:
        print("\n  未发现 TLS SNI（可能需要设置 SSLKEYLOGFILE）")

    # 第二步：分析所有 HTTP/2 流
    print(f"\n{'='*60}")
    print(f"  Step 2: HTTP/2 请求头分析")
    print(f"{'='*60}")

    # HTTP/2 固定头部长度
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

    http2_streams = {}

    for pkt in packets:
        if TCP in pkt and Raw in pkt and IP in pkt:
            payload = bytes(pkt[Raw].load)

            # 检查是否是 HTTP/2 帧 (可能前面有 TLS record header)
            for offset in range(min(20, len(payload) - 9)):
                if offset + 9 > len(payload):
                    break

                # HTTP/2 帧格式: Length(3) + Type(1) + Flags(1) + StreamID(4)
                length = (payload[offset] << 16) | (payload[offset+1] << 8) | payload[offset+2]
                frame_type = payload[offset + 3]
                flags = payload[offset + 4]
                stream_id = payload[offset+5:offset+9]
                stream_id_int = (stream_id[0] << 24) | (stream_id[1] << 16) | (stream_id[2] << 8) | stream_id[3]
                stream_id_int &= 0x7FFFFFFF  # 去掉 reserved bit

                # 只分析 HEADERS 帧 (type=0x01)
                if frame_type == 0x01 and length > 0 and length < 10000:
                    frame_data = payload[offset+9:offset+9+length]

                    # HPACK 解码（简化版）
                    headers = []
                    i = 0
                    while i < len(frame_data):
                        b = frame_data[i]
                        i += 1

                        if b & 0x80:  # Indexed header
                            # 简化处理
                            pass
                        elif b == 0x40:  # Literal with incremental indexing - indexed name
                            # :authority
                            idx = frame_data[i]
                            i += 1
                            value_len = frame_data[i]
                            i += 1
                            if i + value_len <= len(frame_data):
                                value = frame_data[i:i+value_len].decode('utf-8', errors='ignore')
                                headers.append((f":authority[idx={idx}]", value))
                                i += value_len
                        elif b == 0x58 or b == 0x41:  # :method or :path
                            # 索引 2 = :method, 4 = :path
                            if frame_data[i] == 0x82:  # POST
                                headers.append((":method", "POST"))
                            elif frame_data[i] == 0x83:  # GET
                                headers.append((":method", "GET"))
                            elif frame_data[i] == 0x85:  # :path
                                pass
                        elif b == 0x01:  # :path literal
                            value_len = frame_data[i] & 0x7F
                            i += 1
                            if i + value_len <= len(frame_data):
                                value = frame_data[i:i+value_len].decode('utf-8', errors='ignore')
                                headers.append((":path", value))
                                i += value_len
                        elif b >= 0x20 and b <= 0x7E:  # 可能的头值
                            pass  # 简化处理
                        elif b < 0x20:  # 动态表更新或其他控制字节
                            pass

                    if headers:
                        key = f"{pkt[IP].dst}:{pkt[TCP].dport}"
                        if key not in http2_streams:
                            http2_streams[key] = []
                        http2_streams[key].append(headers)

    if http2_streams:
        print(f"\n发现 {len(http2_streams)} 个 HTTP/2 端点:\n")
        for endpoint, streams in sorted(http2_streams.items()):
            print(f"\n  端点: {endpoint}")
            for i, headers in enumerate(streams[:5]):
                print(f"    请求 {i+1}:")
                for name, value in headers:
                    print(f"      {name}: {value}")
    else:
        print("\n  未发现 HTTP/2 HEADERS 帧（可能流量已加密）")

    # 第三步：分析所有外部 HTTPS 连接
    print(f"\n{'='*60}")
    print(f"  Step 3: 可疑 API 端点分析")
    print(f"{'='*60}")

    # 过滤掉内网和 DNS 服务器
    excluded_ips = {
        '192.168.0.0/16', '172.16.0.0/12', '10.0.0.0/8',
        '127.0.0.1', '224.0.0.0', '239.255.255.250',  # mDNS
        '1.12.12.12',  # CNNIC
        '114.114.114.114', '119.29.29.29', '223.5.5.5', '223.6.6.6',  # DNS
        '120.232.196.202', '120.233.17.222', '120.233.19.99',  # 运营商 DNS
        '120.240.44.79', '120.241.139.215',  # 运营商
        '120.53.53.53', '123.249.42.199',  # 腾讯 DNS
        '172.16.173.78',  # Hyper-V
        '192.168.100.1',  # 光猫
        '194.146.86.250',  # NTP
    }

    suspicious_ips = []
    for pkt in packets:
        if IP in pkt and TCP in pkt:
            dst_ip = pkt[IP].dst
            dport = pkt[TCP].dport

            # 排除已知服务器
            if dst_ip in excluded_ips:
                continue

            # 只关注 HTTPS 端口
            if dport == 443:
                suspicious_ips.append((dst_ip, dport, pkt[IP].src))

    # 去重
    unique_ips = list(set(suspicious_ips))

    print(f"\n发现 {len(unique_ips)} 个可疑的 HTTPS 目标:\n")
    for ip, port, src in sorted(unique_ips):
        sni = all_sni.get(ip, set())
        sni_info = ", ".join(sorted(sni)) if sni else "未知"
        print(f"  {ip}:{port}  (SNI: {sni_info})")

    # 第四步：尝试 DNS 逆向查询
    print(f"\n{'='*60}")
    print(f"  Step 4: IP 反向分析")
    print(f"{'='*60}")
    print("\n尝试反向解析可疑 IP...\n")

    import socket
    for ip in sorted(set([ip for ip, _, _ in unique_ips])):
        try:
            # 尝试反向 DNS
            hostname, _, _ = socket.gethostbyaddr(ip)
            print(f"  {ip} -> {hostname}")
        except:
            # 检查是否是已知云服务
            if ip.startswith('34.') or ip.startswith('35.'):
                print(f"  {ip} -> 可能是 Google Cloud/AWS")
            elif ip.startswith('13.') or ip.startswith('52.'):
                print(f"  {ip} -> 可能是 AWS")
            elif ip.startswith('20.') or ip.startswith('40.'):
                print(f"  {ip} -> 可能是 Azure")
            elif ip.startswith('104.') or ip.startswith('140.'):
                print(f"  {ip} -> 可能是 Google Cloud")
            elif ip.startswith('123.207.'):
                print(f"  {ip} -> 可能是腾讯云")
            else:
                print(f"  {ip} -> 无法解析")

    # 保存结果
    output_file = pcap_file.replace('.pcapng', '_deep_analysis.txt')
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write("Windsurf 深度抓包分析\n")
        f.write("="*60 + "\n\n")
        f.write(f"可疑 HTTPS 端点:\n")
        for ip, port, src in sorted(unique_ips):
            sni = all_sni.get(ip, set())
            sni_info = ", ".join(sorted(sni)) if sni else "未知"
            f.write(f"  {ip}:{port}  (SNI: {sni_info})\n")

    print(f"\n{'='*60}")
    print(f"  分析完成")
    print(f"{'='*60}")
    print(f"结果已保存到: {output_file}")


if __name__ == "__main__":
    pcap_file = sys.argv[1] if len(sys.argv) > 1 else r"C:\temp\windsurf_capture.pcapng"
    analyze_pcap_deep(pcap_file)
