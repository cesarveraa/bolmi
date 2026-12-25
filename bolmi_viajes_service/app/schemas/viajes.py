from __future__ import annotations

from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, Field, model_validator, validator


INCIDENCIA_TIPOS = {
    "BLOQUEO",
    "ROBO",
    "PARO",
    "AVERIA_MECANICA",
    "OTRO",
}
INCIDENCIA_SUBTIPOS_AVERIA = {
    "MECANICA_GENERAL",
    "GASOLINA_RECURRENTE",
}


class RutaVivoOut(BaseModel):
    id: int
    fecha: Optional[datetime] = None
    estado: Optional[str] = None
    hora_inicio: Optional[datetime] = None
    hora_final: Optional[datetime] = None

    class Config:
        from_attributes = True


class ViajeOut(BaseModel):
    id: int
    pagado: Optional[str] = None
    fecha: Optional[date] = None
    hora_inicio: Optional[datetime] = None
    hora_fin: Optional[datetime] = None
    estado: Optional[str] = None
    usuario_sindicato_id: int
    ruta_id: int
    ruta_vivo_id: int
    vehiculo_id: int

    class Config:
        from_attributes = True


class ViajeStartRequest(BaseModel):
    ruta_id: int
    usuario_sindicato_id: Optional[int] = None
    vehiculo_id: Optional[int] = None


class ViajeFinishRequest(BaseModel):
    pagado: Optional[str] = Field(default=None, description="SI/NO")


class ViajeUpdate(BaseModel):
    pagado: Optional[str] = None
    estado: Optional[str] = None
    ruta_id: Optional[int] = None
    vehiculo_id: Optional[int] = None


class LocalizacionIn(BaseModel):
    direccion: Optional[str] = None
    latitud: float
    longitud: float
    hora: Optional[datetime] = None


class RecorridoBatchIn(BaseModel):
    puntos: List[LocalizacionIn]


class ViajeIncidenciaCreate(BaseModel):
    tipo: str
    subtipo: Optional[str] = None
    detalle: Optional[str] = Field(default=None, max_length=500)
    direccion: Optional[str] = Field(default=None, max_length=200)
    latitud: Optional[float] = None
    longitud: Optional[float] = None
    hora_reporte: Optional[datetime] = None

    @validator("tipo", "subtipo", pre=True)
    def normalize_catalog_values(cls, value):
        if value is None:
            return value
        return str(value).strip().upper()

    @validator("detalle", "direccion", pre=True)
    def normalize_text(cls, value):
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @model_validator(mode='after')
    def validate_incident_payload(self) -> 'ViajeIncidenciaCreate':
        tipo = self.tipo
        subtipo = self.subtipo
        detalle = self.detalle
        latitud = self.latitud
        longitud = self.longitud

        if tipo not in INCIDENCIA_TIPOS:
            raise ValueError("tipo de incidencia no soportado")

        if tipo == "AVERIA_MECANICA":
            if subtipo not in INCIDENCIA_SUBTIPOS_AVERIA:
                raise ValueError(
                    "subtipo requerido para averia mecanica: MECANICA_GENERAL o GASOLINA_RECURRENTE"
                )
        elif subtipo is not None:
            raise ValueError("solo las averias mecanicas aceptan subtipo")

        if tipo == "OTRO" and not detalle:
            raise ValueError("detalle es obligatorio cuando tipo=OTRO")

        if (latitud is None) != (longitud is None):
            raise ValueError("latitud y longitud deben enviarse juntas")

        return self


class ViajeIncidenciaOut(BaseModel):
    id: int
    viaje_id: int
    usuario_sindicato_id: int
    vehiculo_id: Optional[int] = None
    ruta_id: Optional[int] = None
    tipo: str
    subtipo: Optional[str] = None
    detalle: Optional[str] = None
    direccion: Optional[str] = None
    latitud: Optional[float] = None
    longitud: Optional[float] = None
    reportado_en: datetime
    estado: Optional[str] = None
    origen: Optional[str] = None

    class Config:
        from_attributes = True


class LocalizacionOut(BaseModel):
    id: int
    direccion: Optional[str] = None
    latitud: float
    longitud: float
    hora: datetime
    estado: Optional[str] = None

    class Config:
        from_attributes = True


class RecorridoRealOut(BaseModel):
    id: int
    orden: int
    localizacion: LocalizacionOut

    class Config:
        from_attributes = True


class RutaVivoDetalleOut(RutaVivoOut):
    recorrido: List[RecorridoRealOut] = []


class ViajeDetalleOut(ViajeOut):
    ruta_vivo: Optional[RutaVivoDetalleOut] = None
    ultima_localizacion: Optional[LocalizacionOut] = None


class ViajeUltimaUbicacionOut(BaseModel):
    viaje_id: int
    ruta_vivo_id: int
    usuario_sindicato_id: int
    ruta_id: int
    vehiculo_id: int
    viaje_estado: Optional[str] = None
    tracking_estado: Optional[str] = None
    ruta_nombre: Optional[str] = None
    matricula: Optional[str] = None
    segundos_desde_ultima: Optional[int] = None
    ultima_localizacion: Optional[LocalizacionOut] = None

    class Config:
        from_attributes = True
