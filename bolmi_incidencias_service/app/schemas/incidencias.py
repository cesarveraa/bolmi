from datetime import datetime
from typing import Optional
from decimal import Decimal
from pydantic import BaseModel, Field

class IncidenciaCreate(BaseModel):
    tipo: str = Field(..., max_length=40)
    subtipo: Optional[str] = Field(None, max_length=40)
    detalle: Optional[str] = Field(None, max_length=500)
    direccion: Optional[str] = Field(None, max_length=200)
    latitud: Optional[Decimal] = None
    longitud: Optional[Decimal] = None
    hora_reporte: Optional[datetime] = None

class IncidenciaOut(BaseModel):
    id: int
    viaje_id: int
    usuario_sindicato_id: int
    vehiculo_id: Optional[int] = None
    ruta_id: Optional[int] = None
    tipo: str
    subtipo: Optional[str] = None
    detalle: Optional[str] = None
    direccion: Optional[str] = None
    latitud: Optional[Decimal] = None
    longitud: Optional[Decimal] = None
    reportado_en: datetime
    estado: str
    origen: str

    class Config:
        from_attributes = True
