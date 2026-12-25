from __future__ import annotations

from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class TicketSaleQuoteItemIn(BaseModel):
    fare_id: int
    quantity: int = Field(default=1, ge=1, le=20)


class TicketSaleQuoteRequest(BaseModel):
    terminal_id: Optional[int] = None
    empresa_transporte_id: Optional[int] = None
    items: list[TicketSaleQuoteItemIn] = Field(default_factory=list)


class TicketSaleQuoteItemOut(BaseModel):
    fare_id: int
    code: str
    name: str
    quantity: int
    passenger_amount_bs: Decimal
    terminal_fee_bs: Decimal
    company_amount_bs: Decimal
    total_amount_bs: Decimal


class TicketSaleQuoteOut(BaseModel):
    terminal_id: int
    empresa_transporte_id: Optional[int] = None
    currency: str
    items: list[TicketSaleQuoteItemOut]
    total_amount_bs: Decimal
    pricing_snapshot_json: str
    split_snapshot_json: str


class TicketSaleOrderCreate(BaseModel):
    terminal_id: Optional[int] = None
    taquilla_id: Optional[int] = None
    caja_sesion_id: Optional[int] = None
    empresa_transporte_id: Optional[int] = None
    external_ref: Optional[str] = Field(default=None, max_length=80)
    buyer_reference: Optional[str] = Field(default=None, max_length=120)
    passenger_name: Optional[str] = Field(default=None, max_length=160)
    trip_reference: Optional[str] = Field(default=None, max_length=120)
    items: list[TicketSaleQuoteItemIn] = Field(default_factory=list)
