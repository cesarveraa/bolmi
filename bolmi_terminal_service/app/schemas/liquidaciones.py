from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PageMeta


class PaymentBreakdownOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    orden_cobro_id: int
    recipient_type: str
    recipient_reference: Optional[str] = None
    amount_bs: Decimal
    currency: str
    status: str
    settlement_mode: Optional[str] = None
    destination_account_ref: Optional[str] = None
    liquidation_status: str
    liquidation_reference: Optional[str] = None
    settled_at: Optional[datetime] = None
    metadata_json: Optional[str] = None
    created_at: datetime


class PaymentBreakdownListResponse(BaseModel):
    items: List[PaymentBreakdownOut]
    meta: PageMeta


class LiquidationStatusUpdate(BaseModel):
    liquidation_status: str = Field(..., max_length=30)
    liquidation_reference: Optional[str] = Field(default=None, max_length=120)
    destination_account_ref: Optional[str] = Field(default=None, max_length=120)
