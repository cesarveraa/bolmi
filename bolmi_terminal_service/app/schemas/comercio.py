from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PageMeta


class ComercioBase(BaseModel):
    terminal_id: Optional[int] = None
    codigo: Optional[str] = Field(default=None, max_length=40)
    nombre: Optional[str] = Field(default=None, max_length=120)
    categoria: Optional[str] = Field(default="COMERCIO", max_length=40)
    settlement_mode: Optional[str] = Field(default="DIRECT_MERCHANT", max_length=30)
    cuenta_recaudacion_ref: Optional[str] = Field(default=None, max_length=120)
    ble_node_code: Optional[str] = Field(default=None, max_length=60)
    estado: Optional[str] = Field(default="ACTIVO", max_length=20)
    metadata_json: Optional[str] = None


class ComercioCreate(ComercioBase):
    terminal_id: int
    codigo: str = Field(..., max_length=40)
    nombre: str = Field(..., max_length=120)


class ComercioUpdate(ComercioBase):
    pass


class ComercioOut(ComercioBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    terminal_id: int
    codigo: str
    nombre: str
    categoria: str
    settlement_mode: str
    estado: str
    created_at: datetime
    updated_at: datetime


class ComercioListResponse(BaseModel):
    items: List[ComercioOut]
    meta: PageMeta


class ComercioCatalogoItemBase(BaseModel):
    comercio_interno_id: Optional[int] = None
    codigo: Optional[str] = Field(default=None, max_length=40)
    nombre: Optional[str] = Field(default=None, max_length=160)
    tipo_servicio: Optional[str] = Field(default="SERVICIO", max_length=40)
    precio_bs: Optional[float] = Field(default=None, ge=0)
    currency: Optional[str] = Field(default="BOB", min_length=3, max_length=3)
    estado: Optional[str] = Field(default="ACTIVO", max_length=20)
    metadata_json: Optional[str] = None


class ComercioCatalogoItemCreate(ComercioCatalogoItemBase):
    comercio_interno_id: Optional[int] = None
    codigo: str = Field(..., max_length=40)
    nombre: str = Field(..., max_length=160)
    precio_bs: float = Field(..., ge=0)


class ComercioCatalogoItemUpdate(ComercioCatalogoItemBase):
    pass


class ComercioCatalogoItemOut(ComercioCatalogoItemBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    comercio_interno_id: int
    codigo: str
    nombre: str
    tipo_servicio: str
    precio_bs: float
    currency: str
    estado: str
    created_at: datetime
    updated_at: datetime


class ComercioCatalogoItemListResponse(BaseModel):
    items: List[ComercioCatalogoItemOut]
    meta: PageMeta


# ── Merged from ticketing service ──────────────────────────────────────────────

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
