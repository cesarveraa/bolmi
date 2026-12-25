from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, Field


class PermisoBase(BaseModel):
    nombre: Optional[str] = Field(default=None, max_length=50)
    descripcion: Optional[str] = Field(default=None, max_length=500)
    emision: Optional[date] = None
    vencimiento: Optional[date] = None
    estado: Optional[str] = Field(default="ACTIVO", max_length=20)


class PermisoCreate(PermisoBase):
    nombre: str = Field(..., max_length=50)


class PermisoUpdate(PermisoBase):
    pass


class PermisoOut(PermisoBase):
    id: int

    class Config:
        from_attributes = True
