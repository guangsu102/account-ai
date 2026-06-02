"""信用卡资产管理路由.

提供信用卡资产的完整 CRUD 接口（仅管理员可用）：

  - GET    /api/v1/cards        — 列表查询，支持分页 + 状态筛选
  - POST   /api/v1/cards        — 手动导入新卡片（加密存储卡号/CVV）
  - GET    /api/v1/cards/{id}   — 卡片详情（不暴露明文卡号/CVV）
  - POST   /api/v1/cards/{id}/disable  — 禁用卡片（标记为 BLOCKED）
  - POST   /api/v1/cards/{id}/enable  — 启用卡片（重置为 AVAILABLE）

敏感字段（card_number、CVV）以 Fernet 对称加密存储，解密方法仅供内部
Worker 容器调用时使用，API 层不返回明文。

路由前缀: /api/v1/cards
"""

from datetime import UTC, datetime

from cryptography.fernet import Fernet
from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from master.api.dependencies import ApiKey, DbSession
from master.api.schemas import ApiResponse
from master.core.config import settings
from master.core.logging import log
from master.models.credit_card import CreditCard
from master.models.enums import CardSource, CreditCardStatus


router = APIRouter(prefix="/cards")


# ==========================================
# Schemas
# ==========================================


class CardCreateBody(BaseModel):
    """POST /api/v1/cards 请求体."""
    card_number: str = Field(
        description="完整卡号（13-19位数字）",
        min_length=13,
        max_length=23,
    )
    expiry_month: int = Field(ge=1, le=12, description="有效期月 MM")
    expiry_year: int = Field(ge=2020, le=2099, description="有效期年 YYYY")
    cvv: str = Field(min_length=3, max_length=4, description="CVV")
    cardholder_name: str = Field(min_length=1, max_length=255, description="持卡人姓名")
    billing_zip: str = Field(min_length=1, max_length=20, description="账单邮编")
    billing_country: str = Field(
        min_length=2,
        max_length=2,
        description="账单国家 ISO 3166-1 alpha-2",
    )
    source: str = Field(
        default=CardSource.MANUAL,
        description="来源: MANUAL / VIRTUAL_CARD_API",
    )


class CardItemBody(BaseModel):
    """GET /api/v1/cards 单条响应（不暴露敏感字段）."""
    id: int
    card_bin: str = Field(description="卡头前6位")
    last_four: str = Field(description="卡号后4位")
    expiry_month: int
    expiry_year: int
    cardholder_name: str
    billing_zip: str
    billing_country: str
    status: str
    fail_count: int
    source: str
    valid_from: datetime
    expires_at: datetime
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CardListBody(BaseModel):
    """GET /api/v1/cards 列表响应."""
    total: int = Field(description="卡片总数")
    available_count: int = Field(description="AVAILABLE 数量")
    in_use_count: int = Field(description="IN_USE 数量")
    used_count: int = Field(description="USED 数量")
    blocked_count: int = Field(description="BLOCKED 数量")
    cards: list[CardItemBody] = Field(description="卡片列表")


# ==========================================
# Helpers
# ==========================================


def _encrypt(raw: str, fernet: Fernet) -> str:
    """Fernet 加密明文字符串."""
    return fernet.encrypt(raw.encode()).decode()


def _card_number_to_bin_and_last4(card_number: str) -> tuple[str, str]:
    """从卡号提取 BIN 和后四位."""
    digits = "".join(filter(str.isdigit, card_number))
    return digits[:6], digits[-4:]


def _build_item(card: CreditCard) -> dict:
    """将 CreditCard ORM 对象序列化为响应字典."""
    return CardItemBody.model_validate(card).model_dump()


# ==========================================
# GET /api/v1/cards — 列表查询
# ==========================================


@router.get(
    "",
    response_model=ApiResponse,
    summary="列出信用卡资产",
    description="返回信用卡列表，支持分页 + 状态筛选。统计分组数量一并返回。",
)
async def list_cards(
    _: ApiKey,
    db: DbSession,
    status_filter: str | None = Query(
        default=None,
        alias="status",
        description="按状态筛选 (AVAILABLE / IN_USE / USED / BLOCKED)",
    ),
    page: int = Query(default=1, ge=1, description="页码"),
    page_size: int = Query(default=20, ge=1, le=100, description="每页数量"),
) -> ApiResponse:
    """列出信用卡资产.

    Args:
        _: API Key 认证（管理员）
        db: 数据库会话
        status_filter: 按状态筛选
        page: 页码
        page_size: 每页数量

    Returns:
        ApiResponse: 卡片列表 + 统计分组
    """
    from sqlalchemy import func, select

    where_clause = CreditCard.id == CreditCard.id
    if status_filter:
        where_clause = CreditCard.status == status_filter

    count_q = select(func.count(CreditCard.id)).where(where_clause)
    total = (await db.execute(count_q)).scalar() or 0

    rows_q = (
        select(CreditCard)
        .where(where_clause)
        .order_by(CreditCard.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(rows_q)).scalars().all()

    # 分组统计
    stats_q = (
        select(CreditCard.status, func.count(CreditCard.id))
        .group_by(CreditCard.status)
    )
    stats_rows = (await db.execute(stats_q)).all()
    counts = {"AVAILABLE": 0, "IN_USE": 0, "USED": 0, "BLOCKED": 0}
    for row in stats_rows:
        counts[row[0]] = row[1]

    cards = [_build_item(c) for c in rows]
    data = CardListBody(
        total=total,
        available_count=counts.get("AVAILABLE", 0),
        in_use_count=counts.get("IN_USE", 0),
        used_count=counts.get("USED", 0),
        blocked_count=counts.get("BLOCKED", 0),
        cards=cards,
    ).model_dump()

    return ApiResponse(code=0, message="OK", data=data)


# ==========================================
# POST /api/v1/cards — 手动导入新卡片
# ==========================================


@router.post(
    "",
    response_model=ApiResponse,
    status_code=status.HTTP_201_CREATED,
    summary="导入信用卡",
    description="手动导入一张信用卡（Fernet 加密存储卡号和 CVV）。",
)
async def create_card(
    request: CardCreateBody,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """导入新信用卡.

    Args:
        request: 卡片信息（明文卡号/CVV 会被加密）
        _: API Key 认证（管理员）
        db: 数据库会话

    Returns:
        ApiResponse: 新创建的卡片记录（不包含明文敏感信息）

    Raises:
        HTTPException: 有效期不合规或卡号长度错误
    """
    digits = "".join(filter(str.isdigit, request.card_number))
    if len(digits) < 13 or len(digits) > 19:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid card number length (need 13-19 digits)",
        )

    card_bin, last_four = _card_number_to_bin_and_last4(digits)
    fernet = settings.encryption.fernet

    now = datetime.now(UTC)
    card = CreditCard(
        card_number_encrypted=_encrypt(digits, fernet),
        card_bin=card_bin,
        last_four=last_four,
        expiry_month=request.expiry_month,
        expiry_year=request.expiry_year,
        cvv_encrypted=_encrypt(request.cvv, fernet),
        cardholder_name=request.cardholder_name,
        billing_zip=request.billing_zip,
        billing_country=request.billing_country.upper(),
        status=CreditCardStatus.AVAILABLE,
        source=request.source,
        valid_from=now,
        expires_at=datetime(now.year + 1, request.expiry_month, 1, tzinfo=UTC),
    )

    db.add(card)
    await db.flush()
    await db.refresh(card)

    log.info(
        f"Card imported: id={card.id} last_four={last_four} "
        f"card_bin={card_bin} by admin"
    )

    return ApiResponse(
        code=0,
        message="Card created",
        data=_build_item(card),
    )


# ==========================================
# GET /api/v1/cards/{id} — 卡片详情
# ==========================================


@router.get(
    "/{card_id:int}",
    response_model=ApiResponse,
    summary="卡片详情",
    description="返回指定卡片的详情（不暴露明文卡号/CVV）。",
)
async def get_card(
    card_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """获取卡片详情.

    Args:
        card_id: 卡片 ID
        _: API Key 认证（管理员）
        db: 数据库会话

    Returns:
        ApiResponse: 卡片详情

    Raises:
        HTTPException: 卡片不存在
    """
    card = await db.get(CreditCard, card_id)
    if not card:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Card {card_id} not found",
        )
    return ApiResponse(code=0, message="OK", data=_build_item(card))


# ==========================================
# POST /api/v1/cards/{id}/disable — 禁用卡片
# ==========================================


@router.post(
    "/{card_id:int}/disable",
    response_model=ApiResponse,
    summary="禁用卡片",
    description="将卡片状态标记为 BLOCKED，不再参与分配。",
)
async def disable_card(
    card_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """禁用卡片.

    Args:
        card_id: 卡片 ID
        _: API Key 认证（管理员）
        db: 数据库会话

    Returns:
        ApiResponse: 更新后的卡片

    Raises:
        HTTPException: 卡片不存在
    """
    card = await db.get(CreditCard, card_id)
    if not card:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Card {card_id} not found",
        )
    card.status = CreditCardStatus.BLOCKED
    await db.flush()
    await db.refresh(card)

    log.info(f"Card disabled: id={card_id} last_four={card.last_four}")

    return ApiResponse(code=0, message="Card disabled", data=_build_item(card))


# ==========================================
# POST /api/v1/cards/{id}/enable — 启用卡片
# ==========================================


@router.post(
    "/{card_id:int}/enable",
    response_model=ApiResponse,
    summary="启用卡片",
    description="将 BLOCKED 卡片重置为 AVAILABLE。",
)
async def enable_card(
    card_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """启用卡片.

    Args:
        card_id: 卡片 ID
        _: API Key 认证（管理员）
        db: 数据库会话

    Returns:
        ApiResponse: 更新后的卡片

    Raises:
        HTTPException: 卡片不存在
    """
    card = await db.get(CreditCard, card_id)
    if not card:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Card {card_id} not found",
        )
    card.status = CreditCardStatus.AVAILABLE
    card.fail_count = 0
    card.last_fail_at = None
    await db.flush()
    await db.refresh(card)

    log.info(f"Card enabled: id={card_id} last_four={card.last_four}")

    return ApiResponse(code=0, message="Card enabled", data=_build_item(card))
