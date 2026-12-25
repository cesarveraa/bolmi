from __future__ import annotations

from datetime import date
from typing import Optional, List

from pydantic import BaseModel, Field, ConfigDict


class SindicatoBase(BaseModel):
    nombre: Optional[str] = Field(default=None, max_length=50)
    fecha_creacion: Optional[date] = None
    presidente: Optional[str] = Field(default=None, max_length=50)
    vicepresidente: Optional[str] = Field(default=None, max_length=50)
    direccion: Optional[str] = Field(default=None, max_length=200)
    telefono: Optional[str] = Field(default=None, max_length=20)
    telefono2: Optional[str] = Field(default=None, max_length=20)
    afiliacion: Optional[str] = Field(default=None, max_length=500)


class SindicatoCreate(SindicatoBase):
    nombre: str = Field(..., max_length=50)


class SindicatoUpdate(SindicatoBase):
    # all optional
    pass


class SindicatoOut(SindicatoBase):
    model_config = ConfigDict(from_attributes=True)

    id: int


class PageMeta(BaseModel):
    page: int
    page_size: int
    total: int


class SindicatoListResponse(BaseModel):
    items: List[SindicatoOut]
    meta: PageMeta
