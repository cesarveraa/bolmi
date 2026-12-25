from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PageMeta


class ComercioVentaItemIn(BaseModel):
    catalog_item_id: Optional[int] = None
    description: Optional[str] = Field(default=None, max_length=255)
    quantity: int = Field(default=1, ge=1)
    unit_amount_bs: Optional[Decimal] = Field(default=None, gt=0)
    metadata_json: Optional[str] = None


class ComercioVentaCreate(BaseModel):
    terminal_id: Optional[int] = None
    comercio_interno_id: int
    caja_sesion_id: Optional[int] = None
    buyer_reference: Optional[str] = Field(default=None, max_length=120)
    items: List[ComercioVentaItemIn] = Field(default_factory=list)


class ComercioVentaItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    catalog_item_id: Optional[int] = None
    description: str
    quantity: int
    unit_amount_bs: Decimal
    total_amount_bs: Decimal
    metadata_json: Optional[str] = None


class ComercioVentaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    terminal_id: int
    comercio_interno_id: int
    caja_sesion_id: Optional[int] = None
    orden_cobro_id: Optional[int] = None
    seller_user_id: Optional[int] = None
    usuario_terminal_id: Optional[int] = None
    total_amount_bs: Decimal
    currency: str
    status: str
    sale_snapshot_json: Optional[str] = None
    created_at: datetime
    reconciled_at: Optional[datetime] = None
    items: List[ComercioVentaItemOut] = Field(default_factory=list)


class ComercioVentaListResponse(BaseModel):
    items: List[ComercioVentaOut]
    meta: PageMeta
