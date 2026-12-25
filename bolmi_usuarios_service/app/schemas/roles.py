from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class RoleBase(BaseModel):
    rol: Optional[str] = Field(None, max_length=20)
    descripcion: Optional[str] = Field(None, max_length=500)
    estado: Optional[str] = Field(None, max_length=20)


class RoleCreate(RoleBase):
    rol: str = Field(..., max_length=20)


class RoleUpdate(RoleBase):
    pass


class RoleOut(RoleBase):
    id: int

    class Config:
        from_attributes = True
