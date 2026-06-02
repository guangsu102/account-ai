#!/usr/bin/env python3
"""
Windsurf Capture Processor

用于解析 mitmproxy 抓包文件，提取 Windsurf API 请求信息。

Usage:
    python process_capture.py capture.flow [--output report.json]

Requirements:
    pip install mitmproxy
"""

import argparse
import json
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional

try:
    from mitmproxy import flowfilter
    from mitmproxy.addons import export
    from mitmproxy.tools import dump
    from mitmproxy.options import Options
except ImportError:
    print("错误: 需要安装 mitmproxy")
    print("运行: pip install mitmproxy")
    sys.exit(1)


class CaptureProcessor:
    """抓包文件处理器"""

    # Windsurf 相关域名
    TARGET_DOMAINS = {
        "server.codeium.com": "Codeium API 服务器",
        "unleash.codeium.com": "特性开关服务",
        "windsurf-telemetry.codeium.com": "遥测服务",
        "codeium.com": "Codeium 主站",
        "windsurf.com": "Windsurf 主站",
    }

    # 感兴趣的路径模式
    INTERESTING_PATTERNS = [
        "/exa.api_server_pb/",
        "/exa.language_server_pb/",
        "/api/v1/",
        "/api/frontend/",
        "/language_server",
        "/chat",
        "/completion",
        "/GetChat",
        "/GetCompletions",
        "/Streaming",
    ]

    def __init__(self, capture_file: str):
        self.capture_file = Path(capture_file)
        self.flows = []
        self.report = {
            "capture_file": str(self.capture_file),
            "processed_at": datetime.now().isoformat(),
            "summary": {},
            "flows": [],
            "api_endpoints": [],
        }

    def load_flows(self) -> int:
        """加载抓包文件中的所有流量"""
        print(f"正在加载抓包文件: {self.capture_file}")

        try:
            from mitmproxy import flow

            flows = []
            with open(self.capture_file, "rb") as f:
                reader = flow.FlowReader(f)
                try:
                    flows = list(reader.stream())
                except Exception as e:
                    print(f"警告: 读取部分流量时出错: {e}")

            self.flows = flows
            print(f"成功加载 {len(self.flows)} 个流量")
            return len(self.flows)

        except Exception as e:
            print(f"错误: 无法加载抓包文件: {e}")
            return 0

    def filter_windsurf_flows(self) -> list:
        """过滤出与 Windsurf 相关的流量"""
        print("正在过滤 Windsurf 相关流量...")

        windsurf_flows = []
        for f in self.flows:
            if not hasattr(f, "request") or not f.request:
                continue

            host = f.request.pretty_host
            if any(domain in host for domain in self.TARGET_DOMAINS):
                windsurf_flows.append(f)

        print(f"找到 {len(windsurf_flows)} 个 Windsurf 相关流量")
        return windsurf_flows

    def filter_api_flows(self) -> list:
        """过滤出 API 请求流量"""
        print("正在过滤 API 请求...")

        api_flows = []
        for f in self.flows:
            if not hasattr(f, "request") or not f.request:
                continue

            path = f.request.pretty_url
            if any(pattern.lower() in path.lower() for pattern in self.INTERESTING_PATTERNS):
                api_flows.append(f)

        print(f"找到 {len(api_flows)} 个 API 请求")
        return api_flows

    def extract_flow_info(self, f) -> dict:
        """提取单个流量的详细信息"""
        info = {
            "id": id(f),
            "timestamp": getattr(f, "timestamp_start", None),
            "method": f.request.method if hasattr(f, "request") and f.request else None,
            "url": f.request.pretty_url if hasattr(f, "request") and f.request else None,
            "host": f.request.pretty_host if hasattr(f, "request") and f.request else None,
            "path": f.request.path if hasattr(f, "request") and f.request else None,
            "status_code": f.response.status_code if hasattr(f, "response") and f.response else None,
            "request_headers": dict(f.request.headers) if hasattr(f, "request") and f.request else {},
            "response_headers": dict(f.response.headers) if hasattr(f, "response") and f.response else {},
            "request_content_type": f.request.headers.get("content-type", ""),
            "response_content_type": f.response.headers.get("content-type", "") if hasattr(f, "response") and f.response else "",
            "is_stream": f.request.headers.get("accept") == "text/event-stream",
        }

        # 提取请求体
        if hasattr(f, "request") and f.request.content:
            try:
                info["request_body"] = f.request.content.decode("utf-8", errors="replace")
            except:
                info["request_body"] = f.request.content.hex()

        # 提取响应体
        if hasattr(f, "response") and f.response.content:
            try:
                info["response_body"] = f.response.content.decode("utf-8", errors="replace")
            except:
                info["response_body"] = f.response.content.hex()

        # 标记服务类型
        host = info["host"] or ""
        if "server.codeium.com" in host:
            if "/api_server_pb/" in (info["path"] or ""):
                info["service"] = "ApiServerService (Connect RPC)"
            elif "/language_server_pb/" in (info["path"] or ""):
                info["service"] = "LanguageServerService"
            else:
                info["service"] = "Codeium API"
        elif "unleash.codeium.com" in host:
            info["service"] = "Unleash (Feature Flags)"
        elif "telemetry" in host:
            info["service"] = "Telemetry"
        else:
            info["service"] = "Other"

        return info

    def process(self) -> dict:
        """处理抓包文件并生成报告"""
        # 加载流量
        count = self.load_flows()
        if count == 0:
            return self.report

        # 过滤流量
        windsurf_flows = self.filter_windsurf_flows()
        api_flows = self.filter_api_flows()

        # 生成摘要
        self.report["summary"] = {
            "total_flows": len(self.flows),
            "windsurf_flows": len(windsurf_flows),
            "api_flows": len(api_flows),
        }

        # 按服务分组
        services = {}
        for f in self.flows:
            info = self.extract_flow_info(f)
            if info["service"]:
                if info["service"] not in services:
                    services[info["service"]] = []
                services[info["service"]].append(info)

        self.report["flows_by_service"] = services

        # 提取 API 端点
        api_endpoints = []
        seen = set()
        for f in api_flows:
            info = self.extract_flow_info(f)
            endpoint = f"{info['method']} {info['path']}"
            if endpoint not in seen:
                seen.add(endpoint)
                api_endpoints.append({
                    "method": info["method"],
                    "path": info["path"],
                    "service": info["service"],
                    "url": info["url"],
                })

        self.report["api_endpoints"] = api_endpoints

        return self.report

    def print_summary(self):
        """打印摘要信息"""
        print("\n" + "=" * 60)
        print("抓包分析摘要")
        print("=" * 60)

        summary = self.report.get("summary", {})
        print(f"总流量数: {summary.get('total_flows', 0)}")
        print(f"Windsurf 相关: {summary.get('windsurf_flows', 0)}")
        print(f"API 请求: {summary.get('api_flows', 0)}")

        print("\nAPI 端点:")
        for endpoint in self.report.get("api_endpoints", [])[:20]:
            print(f"  [{endpoint['service']}] {endpoint['method']} {endpoint['path']}")

        if len(self.report.get("api_endpoints", [])) > 20:
            print(f"  ... 还有 {len(self.report['api_endpoints']) - 20} 个端点")

        print("\n按服务分组:")
        services = self.report.get("flows_by_service", {})
        for service, flows in services.items():
            print(f"  {service}: {len(flows)} 个请求")

    def export_json(self, output_file: str):
        """导出为 JSON 文件"""
        output = Path(output_file)
        with open(output, "w", encoding="utf-8") as f:
            json.dump(self.report, f, ensure_ascii=False, indent=2)
        print(f"\n报告已保存到: {output}")

    def export_markdown(self, output_file: str):
        """导出为 Markdown 文件"""
        output = Path(output_file)

        lines = [
            "# Windsurf 抓包分析报告",
            "",
            f"**抓包文件**: `{self.capture_file}`",
            f"**处理时间**: {self.report['processed_at']}",
            "",
            "---",
            "",
            "## 摘要",
            "",
            f"- 总流量数: {self.report['summary'].get('total_flows', 0)}",
            f"- Windsurf 相关: {self.report['summary'].get('windsurf_flows', 0)}",
            f"- API 请求: {self.report['summary'].get('api_flows', 0)}",
            "",
            "---",
            "",
            "## API 端点",
            "",
            "| 方法 | 路径 | 服务 |",
            "|------|------|------|",
        ]

        for endpoint in self.report.get("api_endpoints", []):
            lines.append(f"| {endpoint['method']} | `{endpoint['path']}` | {endpoint['service']} |")

        lines.extend([
            "",
            "---",
            "",
            "## 详细请求",
            "",
        ])

        services = self.report.get("flows_by_service", {})
        for service, flows in services.items():
            lines.extend([
                f"### {service}",
                "",
                f"共 {len(flows)} 个请求",
                "",
            ])

            for i, flow_info in enumerate(flows[:10]):  # 最多显示 10 个
                lines.extend([
                    f"#### 请求 {i + 1}: {flow_info['method']} {flow_info['path']}",
                    "",
                    f"**URL**: {flow_info['url']}",
                    f"**状态码**: {flow_info['status_code']}",
                    "",
                    "**请求 Headers**:",
                    "```http",
                ])

                for k, v in flow_info.get("request_headers", {}).items():
                    lines.append(f"{k}: {v}")

                lines.append("```")

                if flow_info.get("request_body"):
                    lines.extend([
                        "",
                        "**请求 Body**:",
                        "```json",
                        flow_info["request_body"][:2000],  # 限制长度
                        "```",
                    ])

                lines.extend([
                    "",
                    "**响应 Headers**:",
                    "```http",
                ])

                for k, v in flow_info.get("response_headers", {}).items():
                    lines.append(f"{k}: {v}")

                lines.append("```")

                if flow_info.get("response_body"):
                    lines.extend([
                        "",
                        "**响应 Body** (前 2000 字符):",
                        "```",
                        str(flow_info["response_body"])[:2000],
                        "```",
                    ])

                lines.append("")

            if len(flows) > 10:
                lines.append(f"_... 还有 {len(flows) - 10} 个请求_")
                lines.append("")

        with open(output, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

        print(f"\nMarkdown 报告已保存到: {output}")


def main():
    parser = argparse.ArgumentParser(
        description="Windsurf 抓包文件处理器",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
    python process_capture.py capture.flow
    python process_capture.py capture.flow --output report.json
    python process_capture.py capture.flow --format markdown --output report.md
        """,
    )

    parser.add_argument("capture_file", help="mitmproxy 抓包文件 (.flow)")
    parser.add_argument("--output", "-o", help="输出文件路径")
    parser.add_argument("--format", "-f", choices=["json", "markdown", "all"],
                        default="all", help="输出格式 (默认: all)")
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="显示详细信息")

    args = parser.parse_args()

    if not Path(args.capture_file).exists():
        print(f"错误: 文件不存在: {args.capture_file}")
        sys.exit(1)

    # 处理抓包文件
    processor = CaptureProcessor(args.capture_file)
    processor.process()
    processor.print_summary()

    # 导出结果
    if args.output:
        base = Path(args.output)
        if args.format in ("json", "all"):
            json_file = base.with_suffix(".json") if base.suffix not in (".json", ".md") else base
            processor.export_json(str(json_file))
        if args.format in ("markdown", "all"):
            md_file = base.with_suffix(".md") if base.suffix in (".json", ".md") else base.with_suffix(".md")
            processor.export_markdown(str(md_file))
    elif args.format in ("markdown", "all"):
        # 默认输出到同目录
        base = Path(args.capture_file)
        processor.export_markdown(str(base.with_suffix(".md")))

    print("\n处理完成！")


if __name__ == "__main__":
    main()
