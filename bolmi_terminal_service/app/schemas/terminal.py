from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PageMeta


class TerminalBase(BaseModel):
    nombre: Optional[str] = Field(default=None, max_length=120)
    codigo: Optional[str] = Field(default=None, max_length=40)
    ciudad: Optional[str] = Field(default=None, max_length=80)
    direccion: Optional[str] = Field(default=None, max_length=200)
    telefono: Optional[str] = Field(default=None, max_length=30)
    estado: Optional[str] = Field(default="ACTIVO", max_length=20)
    metadata_json: Optional[str] = None


class TerminalCreate(TerminalBase):
    nombre: str = Field(..., max_length=120)
    codigo: str = Field(..., max_length=40)


class TerminalUpdate(TerminalBase):
    pass


class TerminalOut(TerminalBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    codigo: str
    estado: str
    created_at: datetime
    updated_at: datetime


class TerminalListResponse(BaseModel):
    items: List[TerminalOut]
    meta: PageMeta
