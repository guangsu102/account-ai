#!/usr/bin/env python3
"""
Windsurf 抓包分析脚本
分析 pcapng 文件，提取 Windsurf 的 HTTP/HTTPS 流量
"""

import sys
from pathlib import Path

try:
    from scapy.all import rdpcap, TCP, IP, Raw
    from scapy.layers.http import HTTPRequest, HTTPResponse
except ImportError:
    print("正在安装 scapy...")
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "scapy"], check=True)
    from scapy.all import rdpcap, TCP, IP, Raw
    from scapy.layers.http import HTTPRequest, HTTPResponse


def analyze_pcap(pcap_file: str) -> dict:
    """分析 pcap 文件，提取 HTTP/HTTPS 流量"""
    print(f"\n{'='*60}")
    print(f"  Windsurf 抓包分析")
    print(f"{'='*60}\n")

    try:
        packets = rdpcap(pcap_file)
        print(f"总数据包数量: {len(packets)}\n")
    except Exception as e:
        print(f"读取 pcap 文件失败: {e}")
        print("提示: 可能需要管理员权限运行")
        return {}

    # 收集所有流量
    http_requests = []
    http_responses = []
    https_connections = set()
    external_ips = set()

    # 统计
    stats = {
        "total_packets": len(packets),
        "tcp_packets": 0,
        "http_requests": 0,
        "http_responses": 0,
        "unique_dest_ips": set(),
        "unique_dest_ports": set(),
    }

    for pkt in packets:
        if IP in pkt:
            stats["unique_dest_ips"].add(pkt[IP].dst)
            stats["unique_dest_ips"].add(pkt[IP].src)

            if TCP in pkt:
                stats["tcp_packets"] += 1
                dport = pkt[TCP].dport
                sport = pkt[TCP].sport
                stats["unique_dest_ports"].add(dport)
                stats["unique_dest_ports"].add(sport)

                # HTTPS 流量 (443端口)
                if dport == 443 or sport == 443:
                    https_connections.add(pkt[IP].dst)

                # HTTP 流量 (80端口)
                if dport == 80 or sport == 80:
                    if Raw in pkt:
                        try:
                            payload = pkt[Raw].load.decode('utf-8', errors='ignore')
                            if 'HTTP' in payload or '{' in payload or '[' in payload:
                                src_ip = pkt[IP].src
                                dst_ip = pkt[IP].dst
                                info = {
                                    "src": f"{src_ip}:{sport}",
                                    "dst": f"{dst_ip}:{dport}",
                                    "payload": payload[:500]
                                }
                                if 'HTTP' in payload and 'HTTP/' not in payload.split('\r\n')[0]:
                                    http_requests.append(info)
                        except:
                            pass

    print(f"{'='*60}")
    print(f"  统计概览")
    print(f"{'='*60}")
    print(f"总数据包:    {stats['total_packets']}")
    print(f"TCP 数据包: {stats['tcp_packets']}")
    print(f"目标 IP 数量: {len(stats['unique_dest_ips'])}")
    print(f"端口数量:   {len(stats['unique_dest_ports'])}")

    # 显示目标 IP（可能是 API 服务器）
    print(f"\n{'='*60}")
    print(f"  目标 IP 地址")
    print(f"{'='*60}")
    for ip in sorted(stats["unique_dest_ips"]):
        print(f"  {ip}")

    # 显示端口分布
    print(f"\n{'='*60}")
    print(f"  端口分布")
    print(f"{'='*60}")
    port_counts = {}
    for pkt in packets:
        if TCP in pkt:
            dport = pkt[TCP].dport
            port_counts[dport] = port_counts.get(dport, 0) + 1
    for port, count in sorted(port_counts.items(), key=lambda x: x[1], reverse=True)[:20]:
        print(f"  端口 {port}: {count} 个数据包")

    # 重点分析 HTTPS 连接
    print(f"\n{'='*60}")
    print(f"  HTTPS 连接 (端口 443)")
    print(f"{'='*60}")
    for ip in sorted(https_connections):
        print(f"  {ip}")

    # 尝试提取 HTTP 明文内容
    print(f"\n{'='*60}")
    print(f"  HTTP 明文流量 (端口 80)")
    print(f"{'='*60}")
    if http_requests:
        for i, req in enumerate(http_requests[:10]):
            print(f"\n--- 请求 {i+1} ---")
            print(f"源: {req['src']}")
            print(f"目标: {req['dst']}")
            print(f"内容:\n{req['payload'][:800]}")
    else:
        print("  未发现 HTTP 明文流量")

    # 尝试读取 TLS Client Hello (SNI)
    print(f"\n{'='*60}")
    print(f"  TLS Client Hello (SNI 主机名)")
    print(f"{'='*60}")
    sni_hosts = set()
    for pkt in packets:
        if TCP in pkt and Raw in pkt:
            payload = bytes(pkt[Raw].load)
            # 查找 TLS Client Hello
            if b'\x16\x03' in payload[:10]:  # TLS handshake
                # 查找 SNI 扩展 (0x00 0x00)
                try:
                    idx = payload.find(b'\x00\x00')
                    if idx > 0 and idx < 100:
                        # 提取 Server Name
                        length = payload[idx+3]
                        if idx + 4 + length <= len(payload):
                            sni = payload[idx+4:idx+4+length].decode('ascii', errors='ignore')
                            if 'windsurf' in sni.lower() or 'codeium' in sni.lower() or 'cursor' in sni.lower():
                                sni_hosts.add(sni)
                except:
                    pass

    if sni_hosts:
        for host in sorted(sni_hosts):
            print(f"  {host}")
    else:
        print("  未发现 Windsurf/Codeium 相关 SNI")

    # 保存完整分析结果
    output_file = pcap_file.replace('.pcapng', '_analysis.txt')
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(f"Windsurf 抓包分析结果\n")
        f.write(f"="*60 + "\n\n")
        f.write(f"文件: {pcap_file}\n")
        f.write(f"数据包总数: {stats['total_packets']}\n\n")
        f.write(f"目标 IP 地址:\n")
        for ip in sorted(stats["unique_dest_ips"]):
            f.write(f"  {ip}\n")
        f.write(f"\n端口分布:\n")
        for port, count in sorted(port_counts.items(), key=lambda x: x[1], reverse=True):
            f.write(f"  {port}: {count}\n")
        f.write(f"\nHTTPS 连接:\n")
        for ip in sorted(https_connections):
            f.write(f"  {ip}\n")

    print(f"\n{'='*60}")
    print(f"  分析完成")
    print(f"{'='*60}")
    print(f"详细结果已保存到: {output_file}")

    return stats


if __name__ == "__main__":
    pcap_file = sys.argv[1] if len(sys.argv) > 1 else r"C:\temp\windsurf_capture.pcapng"

    if not Path(pcap_file).exists():
        print(f"文件不存在: {pcap_file}")
        sys.exit(1)

    analyze_pcap(pcap_file)
