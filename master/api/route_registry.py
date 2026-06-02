"""API 路由清单与 ownership 约束。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RouteOwner:
    """单个路由的责任人定义。"""

    owner: str
    notes: str = ""


# 仅对 admin 类接口强制一条路由一个 owner。
# 其他路由可按需逐步补齐。
ADMIN_ROUTE_OWNERS: dict[str, RouteOwner] = {
    "/api/v1/admin/pool-health-trend": RouteOwner(owner="backend-admin"),
}
