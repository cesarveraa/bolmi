from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PageMeta


class BillingRequestCreate(BaseModel):
    order_id: int
    invoice_mode: str = Field(default="PHYSICAL", max_length=20)
    invoice_document_type: Optional[str] = Field(default=None, max_length=20)
    invoice_document_number: Optional[str] = Field(default=None, max_length=40)
    invoice_display_name: Optional[str] = Field(default=None, max_length=160)
    invoice_tax_id: Optional[str] = Field(default=None, max_length=50)
    delivery_email: Optional[str] = Field(default=None, max_length=150)
    delivery_phone: Optional[str] = Field(default=None, max_length=20)
    external_system_name: Optional[str] = Field(default=None, max_length=120)


class BillingReportRequest(BaseModel):
    status: str = Field(..., max_length=30)
    external_reference: Optional[str] = Field(default=None, max_length=120)
    external_payload_json: Optional[str] = None
    last_error: Optional[str] = None


class BillingRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    orden_cobro_id: int
    buyer_user_id: Optional[int] = None
    buyer_email: Optional[str] = None
    requested_by_context: str
    invoice_mode: str
    invoice_document_type: Optional[str] = None
    invoice_document_number: Optional[str] = None
    invoice_display_name: Optional[str] = None
    invoice_tax_id: Optional[str] = None
    delivery_email: Optional[str] = None
    delivery_phone: Optional[str] = None
    status: str
    external_system_name: Optional[str] = None
    external_reference: Optional[str] = None
    external_payload_json: Optional[str] = None
    last_error: Optional[str] = None
    requested_at: datetime
    reported_at: Optional[datetime] = None
    updated_at: datetime


class BillingRequestListResponse(BaseModel):
    items: list[BillingRequestOut]
    meta: PageMeta
