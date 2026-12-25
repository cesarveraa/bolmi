from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PageMeta


class ChargeOrderItemIn(BaseModel):
    item_type: str = Field(..., max_length=40)
    description: str = Field(..., max_length=255)
    quantity: int = Field(default=1, ge=1)
    unit_amount_bs: Decimal = Field(..., gt=0)
    total_amount_bs: Decimal = Field(..., gt=0)
    metadata_json: Optional[str] = None


class ChargeOrderCreate(BaseModel):
    external_ref: Optional[str] = Field(default=None, max_length=80)
    tipo: str = Field(..., max_length=40)
    receiver_type: str = Field(..., max_length=40)
    buyer_reference: Optional[str] = Field(default=None, max_length=120)
    terminal_id: Optional[int] = None
    taquilla_id: Optional[int] = None
    empresa_transporte_id: Optional[int] = None
    comercio_interno_id: Optional[int] = None
    parking_stay_id: Optional[int] = None
    caja_sesion_id: Optional[int] = None
    total_amount_bs: Decimal = Field(..., gt=0)
    currency: str = Field(default="BOB", min_length=3, max_length=3)
    pricing_snapshot_json: Optional[str] = None
    split_snapshot_json: Optional[str] = None
    ble_payload_hint_json: Optional[str] = None
    expires_at: Optional[datetime] = None
    items: List[ChargeOrderItemIn] = Field(default_factory=list)


class ChargeOrderStatusChange(BaseModel):
    status: str = Field(..., max_length=30)
    reason: Optional[str] = Field(default=None, max_length=255)


class PaymentBreakdownIn(BaseModel):
    recipient_type: str = Field(..., max_length=40)
    recipient_reference: Optional[str] = Field(default=None, max_length=120)
    amount_bs: Decimal = Field(..., gt=0)
    currency: str = Field(default="BOB", min_length=3, max_length=3)
    status: str = Field(default="PENDING", max_length=30)
    settlement_mode: Optional[str] = Field(default=None, max_length=30)
    destination_account_ref: Optional[str] = Field(default=None, max_length=120)
    liquidation_status: Optional[str] = Field(default="PENDING", max_length=30)
    metadata_json: Optional[str] = None


class ChargeOrderReconcileRequest(BaseModel):
    final_status: str = Field(..., max_length=30)
    reconciliation_note: Optional[str] = Field(default=None, max_length=255)
    payment_token_id: Optional[str] = Field(default=None, max_length=80)
    payment_tx_id: Optional[str] = Field(default=None, max_length=120)
    emit_ticket: bool = False
    ticket_number: Optional[str] = Field(default=None, max_length=80)
    passenger_name: Optional[str] = Field(default=None, max_length=160)
    trip_reference: Optional[str] = Field(default=None, max_length=120)
    breakdown_items: List[PaymentBreakdownIn] = Field(default_factory=list)


class ChargeOrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_type: str
    description: str
    quantity: int
    unit_amount_bs: Decimal
    total_amount_bs: Decimal
    metadata_json: Optional[str] = None


class ChargeOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    external_ref: Optional[str] = None
    tipo: str
    receiver_type: str
    buyer_reference: Optional[str] = None
    terminal_id: Optional[int] = None
    taquilla_id: Optional[int] = None
    empresa_transporte_id: Optional[int] = None
    comercio_interno_id: Optional[int] = None
    parking_stay_id: Optional[int] = None
    caja_sesion_id: Optional[int] = None
    seller_user_id: Optional[int] = None
    usuario_terminal_id: Optional[int] = None
    total_amount_bs: Decimal
    currency: str
    status: str
    status_reason: Optional[str] = None
    payment_token_id: Optional[str] = None
    payment_tx_id: Optional[str] = None
    pricing_snapshot_json: Optional[str] = None
    split_snapshot_json: Optional[str] = None
    ble_payload_hint_json: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    expires_at: Optional[datetime] = None
    reconciled_at: Optional[datetime] = None
    items: List[ChargeOrderItemOut] = Field(default_factory=list)


class ChargeOrderListResponse(BaseModel):
    items: List[ChargeOrderOut]
    meta: PageMeta
