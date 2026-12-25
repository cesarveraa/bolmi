from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field
from app.schemas.common import PageMeta


class CashSessionOpenRequest(BaseModel):
    terminal_id: Optional[int] = None
    taquilla_id: Optional[int] = None
    opening_amount_bs: Decimal = Field(default=Decimal("0.00"))
    currency: str = Field(default="BOB", min_length=3, max_length=3)
    notes: Optional[str] = Field(default=None, max_length=255)


class CashSessionCloseRequest(BaseModel):
    closing_amount_bs: Decimal
    expected_amount_bs: Optional[Decimal] = None
    difference_amount_bs: Optional[Decimal] = None
    notes: Optional[str] = Field(default=None, max_length=255)


class CashSessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    terminal_id: int
    taquilla_id: Optional[int] = None
    opened_by_user_id: int
    usuario_terminal_id: Optional[int] = None
    opening_amount_bs: Decimal
    closing_amount_bs: Optional[Decimal] = None
    expected_amount_bs: Optional[Decimal] = None
    difference_amount_bs: Optional[Decimal] = None
    currency: str
    status: str
    notes: Optional[str] = None
    opened_at: datetime
    closed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class CashSessionListResponse(BaseModel):
    items: list[CashSessionOut]
    meta: PageMeta
