from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from master.api.cards import CardCreateBody, create_card
from master.core.config import settings


class DummyFernet:
    def encrypt(self, raw: bytes) -> bytes:
        return b"encrypted:" + raw


class DummyDB:
    def __init__(self):
        self.add = lambda card: setattr(self, "card", card)
        self.flush = AsyncMock()
        self.refresh = AsyncMock()
        self.card = None


@pytest.mark.asyncio
async def test_create_card_uppercases_billing_country(monkeypatch):
    monkeypatch.setattr(settings.encryption, "fernet", DummyFernet())
    db = DummyDB()
    request = CardCreateBody(
        card_number="4111 1111 1111 1111",
        expiry_month=12,
        expiry_year=2027,
        cvv="123",
        cardholder_name="Test User",
        billing_zip="100000",
        billing_country="cn",
    )

    response = await create_card(request, "api-key", db)

    assert response.data["billing_country"] == "CN"
    assert db.card.billing_country == "CN"


@pytest.mark.asyncio
async def test_create_card_rejects_invalid_card_number_length(monkeypatch):
    monkeypatch.setattr(settings.encryption, "fernet", DummyFernet())
    db = DummyDB()
    request = CardCreateBody(
        card_number="1234",
        expiry_month=12,
        expiry_year=2027,
        cvv="123",
        cardholder_name="Test User",
        billing_zip="100000",
        billing_country="cn",
    )

    with pytest.raises(HTTPException) as exc_info:
        await create_card(request, "api-key", db)

    assert exc_info.value.status_code == 400
    assert "Invalid card number length" in exc_info.value.detail
