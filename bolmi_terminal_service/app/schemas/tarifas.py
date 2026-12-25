from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PageMeta


class FareCreate(BaseModel):
    terminal_id: int
    empresa_transporte_id: Optional[int] = None
    code: str = Field(..., max_length=40)
    name: str = Field(..., max_length=160)
    origin_label: Optional[str] = Field(default=None, max_length=120)
    destination_label: Optional[str] = Field(default=None, max_length=120)
    passenger_amount_bs: Decimal = Field(..., ge=0)
    terminal_fee_bs: Decimal = Field(default=Decimal("0.00"), ge=0)
    company_amount_bs: Decimal = Field(default=Decimal("0.00"), ge=0)
    total_amount_bs: Decimal = Field(..., gt=0)
    currency: str = Field(default="BOB", min_length=3, max_length=3)
    status: str = Field(default="ACTIVE", max_length=20)
    metadata_json: Optional[str] = None


class FareUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=160)
    origin_label: Optional[str] = Field(default=None, max_length=120)
    destination_label: Optional[str] = Field(default=None, max_length=120)
    passenger_amount_bs: Optional[Decimal] = Field(default=None, ge=0)
    terminal_fee_bs: Optional[Decimal] = Field(default=None, ge=0)
    company_amount_bs: Optional[Decimal] = Field(default=None, ge=0)
    total_amount_bs: Optional[Decimal] = Field(default=None, gt=0)
    currency: Optional[str] = Field(default=None, min_length=3, max_length=3)
    status: Optional[str] = Field(default=None, max_length=20)
    metadata_json: Optional[str] = None


class FareOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    terminal_id: int
    empresa_transporte_id: Optional[int] = None
    code: str
    name: str
    origin_label: Optional[str] = None
    destination_label: Optional[str] = None
    passenger_amount_bs: Decimal
    terminal_fee_bs: Decimal
    company_amount_bs: Decimal
    total_amount_bs: Decimal
    currency: str
    status: str
    metadata_json: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class FareListResponse(BaseModel):
    items: list[FareOut]
    meta: PageMeta
