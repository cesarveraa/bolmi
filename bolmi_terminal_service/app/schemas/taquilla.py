from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PageMeta


class TaquillaBase(BaseModel):
    terminal_id: Optional[int] = None
    codigo: Optional[str] = Field(default=None, max_length=40)
    nombre: Optional[str] = Field(default=None, max_length=120)
    tipo: Optional[str] = Field(default="VENTA", max_length=30)
    ble_node_code: Optional[str] = Field(default=None, max_length=60)
    estado: Optional[str] = Field(default="ACTIVO", max_length=20)


class TaquillaCreate(TaquillaBase):
    terminal_id: int
    codigo: str = Field(..., max_length=40)
    nombre: str = Field(..., max_length=120)


class TaquillaUpdate(TaquillaBase):
    pass


class TaquillaOut(TaquillaBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    terminal_id: int
    codigo: str
    nombre: str
    tipo: str
    estado: str
    created_at: datetime
    updated_at: datetime


class TaquillaListResponse(BaseModel):
    items: List[TaquillaOut]
    meta: PageMeta
