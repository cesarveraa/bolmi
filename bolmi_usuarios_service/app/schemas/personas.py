from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, Field


class PersonaBase(BaseModel):
    ci: Optional[str] = Field(None, max_length=20)
    nombre: Optional[str] = Field(None, max_length=50)
    apellido: Optional[str] = Field(None, max_length=50)
    zona: Optional[str] = Field(None, max_length=50)
    telefono: Optional[str] = Field(None, max_length=20)
    direccion: Optional[str] = Field(None, max_length=150)
    sexo: Optional[str] = Field(None, max_length=20)
    departamento: Optional[str] = Field(None, max_length=50)
    nacionalidad: Optional[str] = Field(None, max_length=50)
    fecha_nacimiento: Optional[date] = None
    estado: Optional[str] = "ACTIVO"


class PersonaCreate(PersonaBase):
    pass


class PersonaUpdate(BaseModel):
    ci: Optional[str] = Field(None, max_length=20)
    nombre: Optional[str] = Field(None, max_length=50)
    apellido: Optional[str] = Field(None, max_length=50)
    zona: Optional[str] = Field(None, max_length=50)
    telefono: Optional[str] = Field(None, max_length=20)
    direccion: Optional[str] = Field(None, max_length=150)
    sexo: Optional[str] = Field(None, max_length=20)
    departamento: Optional[str] = Field(None, max_length=50)
    nacionalidad: Optional[str] = Field(None, max_length=50)
    fecha_nacimiento: Optional[date] = None
    estado: Optional[str] = None


class PersonaOut(PersonaBase):
    id: int

    class Config:
        from_attributes = True


def _rebuild_model(model: type[BaseModel]) -> None:
    if hasattr(model, "model_rebuild"):
        model.model_rebuild()
    else:  # pragma: no cover - pydantic v1 fallback
        model.update_forward_refs(date=date)


for _model in (PersonaBase, PersonaCreate, PersonaUpdate, PersonaOut):
    _rebuild_model(_model)
