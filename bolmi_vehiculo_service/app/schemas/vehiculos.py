from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field


class EspecificacionesBase(BaseModel):
    marca: Optional[str] = Field(default=None, max_length=50)
    modelo: Optional[str] = Field(default=None, max_length=50)
    tipo_combustible: Optional[str] = Field(default=None, max_length=50)
    anio: Optional[str] = Field(default=None, max_length=10)
    estado: Optional[str] = Field(default="ACTIVO", max_length=20)


class EspecificacionesCreate(EspecificacionesBase):
    pass


class EspecificacionesUpdate(EspecificacionesBase):
    pass


class EspecificacionesOut(EspecificacionesBase):
    id: int

    class Config:
        from_attributes = True


class VehiculoBase(BaseModel):
    matricula: str = Field(..., max_length=15)
    departamento: Optional[str] = Field(default=None, max_length=50)
    kilometraje: Optional[int] = None
    estado: Optional[str] = Field(default="ACTIVO", max_length=20)


class VehiculoCreate(VehiculoBase):
    especificaciones: EspecificacionesCreate
    # Para admin: puede asignar a un conductor específico
    usuario_sindicato_id: Optional[int] = None


class VehiculoUpdate(BaseModel):
    matricula: Optional[str] = Field(default=None, max_length=15)
    departamento: Optional[str] = Field(default=None, max_length=50)
    kilometraje: Optional[int] = None
    estado: Optional[str] = Field(default=None, max_length=20)
    especificaciones: Optional[EspecificacionesUpdate] = None


class VehiculoOut(VehiculoBase):
    id: int
    fecha: datetime
    usuario_sindicato_id: int
    especificaciones_id: int
    especificaciones: EspecificacionesOut

    class Config:
        from_attributes = True


class PermisoBase(BaseModel):
    nombre: Optional[str] = Field(default=None, max_length=50)
    descripcion: Optional[str] = Field(default=None, max_length=500)
    emision: Optional[date] = None
    vencimiento: Optional[date] = None
    estado: Optional[str] = Field(default="ACTIVO", max_length=20)


class PermisoCreate(PermisoBase):
    pass


class PermisoUpdate(PermisoBase):
    pass


class PermisoOut(PermisoBase):
    id: int

    class Config:
        from_attributes = True
