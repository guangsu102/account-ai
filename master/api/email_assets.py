"""邮箱资产管理路由.

提供邮箱资产的完整 CRUD 接口（仅管理员可用）：

  - GET    /api/v1/email-assets       — 列表查询，支持分页 + 平台筛选
  - POST   /api/v1/email-assets       — 新增邮箱（加密存储密码）
  - GET    /api/v1/email-assets/{id}  — 邮箱详情
  - POST   /api/v1/email-assets/{id}/test — 测试 IMAP 连接
  - POST   /api/v1/email-assets/{id}/disable — 禁用邮箱
  - POST   /api/v1/email-assets/{id}/enable  — 启用邮箱

敏感字段（email_password）以 Fernet 对称加密存储，API 层不返回明文密码。
测试连接仅验证 IMAP 连通性，不持久化任何数据。

路由前缀: /api/v1/email-assets
"""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from master.api.dependencies import ApiKey, DbSession
from master.api.schemas import ApiResponse
from master.core.config import settings
from master.core.logging import log
from master.models.email_asset import EmailAsset
from master.models.enums import EmailAssetStatus


router = APIRouter(prefix="/email-assets")


# ==========================================
# Schemas
# ==========================================


class EmailCreateBody(BaseModel):
    """POST /api/v1/email-assets 请求体."""
    email: str = Field(description="邮箱地址", min_length=5, max_length=255)
    password: str = Field(description="邮箱密码（IMAP 登录密码）", min_length=1)
    imap_host: str = Field(description="IMAP 服务器地址", min_length=1)
    imap_port: int = Field(default=993, ge=1, le=65535, description="IMAP 端口")
    platform_key: str | None = Field(
        default=None,
        description="限定平台 (cursor / windsurf)，null=通用",
    )
    proxy_url: str | None = Field(
        default=None,
        description="该邮箱使用的 HTTP/SOCKS5 代理 URL",
    )


class EmailItemBody(BaseModel):
    """GET /api/v1/email-assets 单条响应（不暴露密码）."""
    id: int
    email: str
    imap_host: str
    imap_port: int
    platform_key: str | None
    proxy_url: str | None
    status: str
    fail_count: int
    assigned_at: datetime | None
    last_used_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class EmailListBody(BaseModel):
    """GET /api/v1/email-assets 列表响应."""
    total: int = Field(description="邮箱总数")
    available_count: int = Field(description="AVAILABLE 数量")
    assigned_count: int = Field(description="ASSIGNED 数量")
    in_use_count: int = Field(description="IN_USE 数量")
    exhausted_count: int = Field(description="EXHAUSTED 数量")
    emails: list[EmailItemBody] = Field(description="邮箱列表")


# ==========================================
# Helpers
# ==========================================


def _encrypt(raw: str) -> str:
    """Fernet 加密明文字符串."""
    fernet = settings.encryption.fernet
    return fernet.encrypt(raw.encode()).decode()


def _build_item(email_asset: EmailAsset) -> dict:
    """将 EmailAsset ORM 对象序列化为响应字典."""
    return EmailItemBody.model_validate(email_asset).model_dump()


async def _test_imap_connection(
    email: str,
    password: str,
    imap_host: str,
    imap_port: int,
) -> tuple[bool, str]:
    """测试 IMAP 连接（同步，超时 10s）.

    Returns:
        (ok, message)
    """
    import socket

    # 先测试端口连通性
    try:
        sock = socket.socket()
        sock.settimeout(5)
        sock.connect((imap_host, imap_port))
        sock.close()
    except Exception as e:
        return False, f"Cannot connect to {imap_host}:{imap_port} — {e}"

    # 尝试 IMAP 登录
    try:
        import imaplib

        with imaplib.IMAP4_SSL(host=imap_host, port=imap_port) as conn:
            conn.login(email, password)
            conn.logout()
        return True, "Connection successful"
    except Exception as e:
        return False, f"IMAP error: {e}"


# ==========================================
# GET /api/v1/email-assets — 列表查询
# ==========================================


@router.get(
    "",
    response_model=ApiResponse,
    summary="列出邮箱资产",
    description="返回邮箱资产列表，支持分页 + 平台筛选。统计分组数量一并返回。",
)
async def list_email_assets(
    _: ApiKey,
    db: DbSession,
    platform: str | None = Query(
        default=None,
        description="按平台筛选 (cursor / windsurf)",
    ),
    status_filter: str | None = Query(
        default=None,
        alias="status",
        description="按状态筛选 (AVAILABLE / ASSIGNED / IN_USE / EXHAUSTED)",
    ),
    page: int = Query(default=1, ge=1, description="页码"),
    page_size: int = Query(default=20, ge=1, le=100, description="每页数量"),
) -> ApiResponse:
    """列出邮箱资产.

    Args:
        _: API Key 认证（管理员）
        db: 数据库会话
        platform: 按平台筛选
        status_filter: 按状态筛选
        page: 页码
        page_size: 每页数量

    Returns:
        ApiResponse: 邮箱列表 + 统计分组
    """
    from sqlalchemy import func, select

    where_parts = []
    if platform:
        where_parts.append(EmailAsset.platform_key == platform)
    if status_filter:
        where_parts.append(EmailAsset.status == status_filter)

    if where_parts:
        where_clause = where_parts[0]
        for w in where_parts[1:]:
            where_clause = where_clause & w
    else:
        where_clause = EmailAsset.id == EmailAsset.id

    count_q = select(func.count(EmailAsset.id)).where(where_clause)
    total = (await db.execute(count_q)).scalar() or 0

    rows_q = (
        select(EmailAsset)
        .where(where_clause)
        .order_by(EmailAsset.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(rows_q)).scalars().all()

    # 分组统计
    stats_q = (
        select(EmailAsset.status, func.count(EmailAsset.id))
        .group_by(EmailAsset.status)
    )
    stats_rows = (await db.execute(stats_q)).all()
    counts = {"AVAILABLE": 0, "ASSIGNED": 0, "IN_USE": 0, "EXHAUSTED": 0}
    for row in stats_rows:
        counts[row[0]] = row[1]

    emails = [_build_item(e) for e in rows]
    data = EmailListBody(
        total=total,
        available_count=counts.get("AVAILABLE", 0),
        assigned_count=counts.get("ASSIGNED", 0),
        in_use_count=counts.get("IN_USE", 0),
        exhausted_count=counts.get("EXHAUSTED", 0),
        emails=emails,
    ).model_dump()

    return ApiResponse(code=0, message="OK", data=data)


# ==========================================
# POST /api/v1/email-assets — 新增邮箱
# ==========================================


@router.post(
    "",
    response_model=ApiResponse,
    status_code=status.HTTP_201_CREATED,
    summary="新增邮箱资产",
    description="新增一个邮箱资产（Fernet 加密存储密码）。",
)
async def create_email_asset(
    request: EmailCreateBody,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """新增邮箱资产.

    Args:
        request: 邮箱信息
        _: API Key 认证（管理员）
        db: 数据库会话

    Returns:
        ApiResponse: 新创建的邮箱记录

    Raises:
        HTTPException: 邮箱地址已存在
    """
    from sqlalchemy import select

    dup = (
        await db.execute(
            select(EmailAsset).where(EmailAsset.email == request.email)
        )
    ).scalar_one_or_none()
    if dup:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Email '{request.email}' already exists",
        )

    email_asset = EmailAsset(
        email=request.email,
        email_password_encrypted=_encrypt(request.password),
        imap_host=request.imap_host,
        imap_port=request.imap_port,
        platform_key=request.platform_key,
        proxy_url=request.proxy_url,
        status=EmailAssetStatus.AVAILABLE,
    )

    db.add(email_asset)
    await db.flush()
    await db.refresh(email_asset)

    log.info(
        f"Email asset created: id={email_asset.id} email={request.email} "
        f"platform={request.platform_key or 'generic'}"
    )

    return ApiResponse(
        code=0,
        message="Email asset created",
        data=_build_item(email_asset),
    )


# ==========================================
# GET /api/v1/email-assets/{id} — 邮箱详情
# ==========================================


@router.get(
    "/{email_id:int}",
    response_model=ApiResponse,
    summary="邮箱资产详情",
    description="返回指定邮箱资产的详情（不暴露密码）。",
)
async def get_email_asset(
    email_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """获取邮箱资产详情.

    Args:
        email_id: 邮箱资产 ID
        _: API Key 认证（管理员）
        db: 数据库会话

    Returns:
        ApiResponse: 邮箱详情

    Raises:
        HTTPException: 邮箱不存在
    """
    email_asset = await db.get(EmailAsset, email_id)
    if not email_asset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Email asset {email_id} not found",
        )
    return ApiResponse(code=0, message="OK", data=_build_item(email_asset))


# ==========================================
# POST /api/v1/email-assets/{id}/test — 测试连接
# ==========================================


@router.post(
    "/{email_id:int}/test",
    response_model=ApiResponse,
    summary="测试 IMAP 连接",
    description="使用存储的凭证测试 IMAP 连接（不修改任何数据）。",
)
async def test_email_connection(
    email_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """测试邮箱 IMAP 连接.

    Args:
        email_id: 邮箱资产 ID
        _: API Key 认证（管理员）
        db: 数据库会话

    Returns:
        ApiResponse: 含 ok + message 字段

    Raises:
        HTTPException: 邮箱不存在
    """
    email_asset = await db.get(EmailAsset, email_id)
    if not email_asset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Email asset {email_id} not found",
        )

    password = email_asset.decrypt_password(settings.encryption.fernet)
    ok, message = await _test_imap_connection(
        email=email_asset.email,
        password=password,
        imap_host=email_asset.imap_host,
        imap_port=email_asset.imap_port,
    )

    log.info(
        f"Email connection test: id={email_id} email={email_asset.email} "
        f"result={'OK' if ok else 'FAIL'} — {message}"
    )

    return ApiResponse(
        code=0 if ok else 1,
        message=message,
        data={"ok": ok, "message": message},
    )


# ==========================================
# POST /api/v1/email-assets/{id}/disable — 禁用邮箱
# ==========================================


@router.post(
    "/{email_id:int}/disable",
    response_model=ApiResponse,
    summary="禁用邮箱",
    description="将邮箱状态标记为 EXHAUSTED，不再参与分配。",
)
async def disable_email_asset(
    email_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """禁用邮箱资产.

    Args:
        email_id: 邮箱资产 ID
        _: API Key 认证（管理员）
        db: 数据库会话

    Returns:
        ApiResponse: 更新后的邮箱记录

    Raises:
        HTTPException: 邮箱不存在
    """
    email_asset = await db.get(EmailAsset, email_id)
    if not email_asset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Email asset {email_id} not found",
        )
    email_asset.status = EmailAssetStatus.EXHAUSTED
    await db.flush()
    await db.refresh(email_asset)

    log.info(f"Email disabled: id={email_id} email={email_asset.email}")

    return ApiResponse(code=0, message="Email disabled", data=_build_item(email_asset))


# ==========================================
# POST /api/v1/email-assets/{id}/enable — 启用邮箱
# ==========================================


@router.post(
    "/{email_id:int}/enable",
    response_model=ApiResponse,
    summary="启用邮箱",
    description="将 EXHAUSTED 邮箱重置为 AVAILABLE。",
)
async def enable_email_asset(
    email_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """启用邮箱资产.

    Args:
        email_id: 邮箱资产 ID
        _: API Key 认证（管理员）
        db: 数据库会话

    Returns:
        ApiResponse: 更新后的邮箱记录

    Raises:
        HTTPException: 邮箱不存在
    """
    email_asset = await db.get(EmailAsset, email_id)
    if not email_asset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Email asset {email_id} not found",
        )
    email_asset.status = EmailAssetStatus.AVAILABLE
    email_asset.fail_count = 0
    email_asset.assigned_at = None
    await db.flush()
    await db.refresh(email_asset)

    log.info(f"Email enabled: id={email_id} email={email_asset.email}")

    return ApiResponse(code=0, message="Email enabled", data=_build_item(email_asset))
