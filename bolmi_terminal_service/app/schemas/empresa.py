from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PageMeta


class EmpresaBase(BaseModel):
    nombre: Optional[str] = Field(default=None, max_length=120)
    codigo: Optional[str] = Field(default=None, max_length=40)
    nit: Optional[str] = Field(default=None, max_length=40)
    telefono: Optional[str] = Field(default=None, max_length=30)
    estado: Optional[str] = Field(default="ACTIVO", max_length=20)


class EmpresaCreate(EmpresaBase):
    nombre: str = Field(..., max_length=120)
    codigo: str = Field(..., max_length=40)


class EmpresaUpdate(EmpresaBase):
    pass


class EmpresaOut(EmpresaBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    codigo: str
    estado: str
    created_at: datetime
    updated_at: datetime


class EmpresaListResponse(BaseModel):
    items: List[EmpresaOut]
    meta: PageMeta

