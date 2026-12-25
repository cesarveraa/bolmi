from __future__ import annotations

from datetime import datetime, date
from typing import List, Optional,Literal

from pydantic import BaseModel, EmailStr, Field, validator


from app.schemas.personas import PersonaCreate, PersonaOut, PersonaUpdate
from app.schemas.memberships import MembershipOut
from app.schemas.persona_rules import (
    normalize_ci,
    normalize_departamento,
    normalize_name,
    normalize_nacionalidad,
    normalize_phone,
    normalize_required_text,
    normalize_sexo,
    validate_password_policy,
)


class UserBase(BaseModel):
    username: Optional[str] = Field(None, max_length=30)
    email: Optional[EmailStr] = None
    estado: Optional[str] = Field(None, max_length=20)
class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=8, max_length=72)
    new_password: str = Field(..., min_length=8, max_length=72)

    @validator("current_password")
    def _current_password_limit(cls, v: str):
        if len(v.encode("utf-8")) > 72:
            raise ValueError("password too long (bcrypt limit is 72 bytes).")
        return v

    @validator("new_password")
    def _new_password_policy(cls, v: str):
        return validate_password_policy(v)


class PersonaCreateRequest(BaseModel):
    ci: str = Field(..., min_length=5, max_length=20)
    nombre: str = Field(..., min_length=2, max_length=50)
    apellido: str = Field(..., min_length=2, max_length=50)
    zona: str = Field(..., min_length=2, max_length=50)
    telefono: str = Field(..., min_length=8, max_length=20)
    direccion: str = Field(..., min_length=5, max_length=150)
    sexo: str = Field(..., max_length=20)
    departamento: str = Field(..., max_length=50)
    nacionalidad: str = Field(..., max_length=50)
    fecha_nacimiento: Optional[date] = None

    @validator("ci")
    def _ci(cls, v: str):
        return normalize_ci(v)

    @validator("nombre")
    def _nombre(cls, v: str):
        return normalize_name(v, "Nombre")

    @validator("apellido")
    def _apellido(cls, v: str):
        return normalize_name(v, "Apellido")

    @validator("zona")
    def _zona(cls, v: str):
        return normalize_required_text(v, "Zona", 2, 50)

    @validator("telefono")
    def _telefono(cls, v: str):
        return normalize_phone(v)

    @validator("direccion")
    def _direccion(cls, v: str):
        return normalize_required_text(v, "Direccion", 5, 150)

    @validator("sexo")
    def _sexo(cls, v: str):
        return normalize_sexo(v)

    @validator("departamento")
    def _departamento(cls, v: str):
        return normalize_departamento(v)

    @validator("nacionalidad")
    def _nacionalidad(cls, v: str):
        return normalize_nacionalidad(v)


class ConductorCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=30)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=72)

    rol_id: Optional[int] = None
    sindicato_id: Optional[int] = None

    persona: PersonaCreateRequest

    @validator("password")
    def _bcrypt_password_limit(cls, v: str):
        return validate_password_policy(v)


class ConductorCreate(BaseModel):
    username: str = Field(..., max_length=30)
    email: EmailStr
    password: str = Field(..., min_length=6)
    persona: PersonaCreate
    # si no mandas rol_id, se usa el rol "CONDUCTOR"
    rol_id: Optional[int] = None
    # si no mandas sindicato_id, se usa el sindicato del principal
    sindicato_id: Optional[int] = None

class StaffCreateRequest(BaseModel):
    email: EmailStr
    username: str = Field(..., min_length=3, max_length=30)
    password: str = Field(..., min_length=8, max_length=72)

    rol_id: int
    sindicato_id: int

    tipo: Literal["ADMIN", "PRESIDENTE", "STAFF", "CONDUCTOR"] = "ADMIN"
    persona: PersonaCreateRequest

    @validator("password")
    def _bcrypt_password_limit(cls, v: str):
        return validate_password_policy(v)


class StaffCreate(BaseModel):
    username: str = Field(..., max_length=30)
    email: EmailStr
    password: str = Field(..., min_length=6)
    persona: PersonaCreate
    rol_id: int
    sindicato_id: Optional[int] = None
    tipo: Optional[str] = Field("ADMIN", max_length=20)


class UserUpdate(UserBase):
    persona: Optional[PersonaUpdate] = None
    rol_id: Optional[int] = None


class PasswordUpdate(BaseModel):
    new_password: str = Field(..., min_length=6)


class UserOut(BaseModel):
    id: int
    username: str
    email: str
    fecha_registro: Optional[datetime] = None
    estado: str
    persona: Optional[PersonaOut] = None
    memberships: List[MembershipOut] = []

    class Config:
        from_attributes = True


def _rebuild_model(model: type[BaseModel]) -> None:
    if hasattr(model, "model_rebuild"):
        model.model_rebuild()
    else:  # pragma: no cover - pydantic v1 fallback
        model.update_forward_refs()


for _model in (PersonaCreateRequest, ConductorCreateRequest, StaffCreateRequest):
    _rebuild_model(_model)
