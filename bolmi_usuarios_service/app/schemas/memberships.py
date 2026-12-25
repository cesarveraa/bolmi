from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class MembershipCreate(BaseModel):
    # Por defecto se asigna al sindicato del principal (si no mandas sindicato_id)
    sindicato_id: Optional[int] = None
    rol_id: int
    tipo: Optional[str] = Field("ADMIN", max_length=20)


class MembershipUpdate(BaseModel):
    rol_id: Optional[int] = None
    tipo: Optional[str] = Field(None, max_length=20)


class MembershipOut(BaseModel):
    id: int
    tipo: str
    rol_id: int
    rol: Optional[str] = None
    sindicato_id: int
    sindicato_nombre: Optional[str] = None
    usuario_id: int

    class Config:
        from_attributes = True
