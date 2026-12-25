from __future__ import annotations

from datetime import date
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


# -------------------------
# Esquinas
# -------------------------
class EsquinaBase(BaseModel):
    direccion: Optional[str] = Field(default=None, max_length=200)
    nombre: Optional[str] = Field(default=None, max_length=50)
    latitud: Optional[float] = None
    longitud: Optional[float] = None
    estado: Optional[str] = Field(default="ACTIVO", max_length=20)


class EsquinaCreate(EsquinaBase):
    direccion: str
    nombre: str
    latitud: float
    longitud: float


class EsquinaUpdate(EsquinaBase):
    pass


class EsquinaOut(EsquinaBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


# -------------------------
# Recorrido planeado
# -------------------------
class RecorridoPlaneadoBase(BaseModel):
    orden: Optional[int] = None
    direccion: Optional[str] = Field(default=None, max_length=50)
    esquinas_id: Optional[int] = None


class RecorridoPlaneadoCreate(RecorridoPlaneadoBase):
    orden: int
    esquinas_id: int


class RecorridoPlaneadoUpdate(RecorridoPlaneadoBase):
    pass


class RecorridoPlaneadoOut(RecorridoPlaneadoBase):
    id: int
    esquina: Optional[EsquinaOut] = None

    model_config = ConfigDict(from_attributes=True)


# -------------------------
# Rutas
# -------------------------
class RutaBase(BaseModel):
    nombre: Optional[str] = Field(default=None, max_length=50)
    distancia: Optional[str] = Field(default=None, max_length=50)
    macrodistrito: Optional[str] = Field(default=None, max_length=200)
    distrito: Optional[str] = Field(default=None, max_length=50)
    inicio_direccion: Optional[str] = Field(default=None, max_length=200)
    final_direccion: Optional[str] = Field(default=None, max_length=200)
    fecha_registro: Optional[date] = None
    estado: Optional[str] = Field(default="ACTIVO", max_length=50)
    # HU-013: horarios aproximados de operacion (nullable). Si la ruta no
    # tiene horario cargado, la app muestra "Horarios no disponibles".
    hora_inicio_aprox: Optional[str] = Field(default=None, max_length=5)
    hora_fin_aprox: Optional[str] = Field(default=None, max_length=5)
    frecuencia_minutos: Optional[int] = Field(default=None, ge=1, le=600)
    dias_operacion: Optional[str] = Field(default=None, max_length=100)
    horario_descripcion: Optional[str] = Field(default=None, max_length=200)


class RutaCreate(RutaBase):
    nombre: str


class RutaUpdate(RutaBase):
    pass


class RutaListItem(RutaBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


class RutaDetail(RutaListItem):
    recorrido_planeado: List[RecorridoPlaneadoOut] = []

    model_config = ConfigDict(from_attributes=True)
