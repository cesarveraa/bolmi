# app/schemas/auth.py
import re
from datetime import date

from pydantic import BaseModel, EmailStr, Field, constr, field_validator, model_validator

CI_RE = re.compile(r"^[0-9]{5,10}(?:-?[A-Z0-9]{1,4})?$")
NAME_RE = re.compile(r"^[A-Za-zÀ-ÿÑñ][A-Za-zÀ-ÿÑñ' -]*$")
PHONE_RE = re.compile(r"^(?:\+?591)?[67][0-9]{7}$")

DEPARTAMENTO_ALIASES = {
    "BENI": "Beni",
    "CHUQUISACA": "Chuquisaca",
    "COCHABAMBA": "Cochabamba",
    "LA PAZ": "La Paz",
    "LAPAZ": "La Paz",
    "ORURO": "Oruro",
    "PANDO": "Pando",
    "POTOSI": "Potosi",
    "POTOSÍ": "Potosi",
    "POTOSÍ": "Potosi",
    "SANTA CRUZ": "Santa Cruz",
    "SANTACRUZ": "Santa Cruz",
    "TARIJA": "Tarija",
}

SEXO_ALIASES = {
    "M": "MASCULINO",
    "MASCULINO": "MASCULINO",
    "F": "FEMENINO",
    "FEMENINO": "FEMENINO",
    "NO ESPECIFICADO": "NO_ESPECIFICADO",
    "NO_ESPECIFICADO": "NO_ESPECIFICADO",
}

NACIONALIDAD_ALIASES = {
    "BOLIVIA": "Boliviana",
    "BOLIVIANO": "Boliviana",
    "BOLIVIANA": "Boliviana",
    "EXTRANJERO": "Extranjera",
    "EXTRANJERA": "Extranjera",
}


def _collapse(value: str) -> str:
    return " ".join(str(value).strip().split())


def _normalize_ci(value: str) -> str:
    cleaned = _collapse(value).upper().replace(" ", "")
    if not CI_RE.fullmatch(cleaned):
        raise ValueError("CI invalido. Use 5 a 10 digitos y extension opcional.")
    return cleaned


def _normalize_name(value: str, field_name: str) -> str:
    cleaned = _collapse(value)
    if len(cleaned) < 2:
        raise ValueError(f"{field_name} debe tener al menos 2 caracteres.")
    if not NAME_RE.fullmatch(cleaned):
        raise ValueError(f"{field_name} contiene caracteres no validos.")
    return cleaned


def _normalize_required_text(value: str, field_name: str, min_length: int, max_length: int) -> str:
    cleaned = _collapse(value)
    if len(cleaned) < min_length:
        raise ValueError(f"{field_name} debe tener al menos {min_length} caracteres.")
    if len(cleaned) > max_length:
        raise ValueError(f"{field_name} excede {max_length} caracteres.")
    return cleaned


def _normalize_phone(value: str) -> str:
    cleaned = _collapse(value).replace(" ", "").replace("-", "")
    if not PHONE_RE.fullmatch(cleaned):
        raise ValueError("Telefono invalido. Use un celular boliviano de 8 digitos que inicie en 6 o 7.")
    digits = re.sub(r"\D", "", cleaned)
    if digits.startswith("591"):
        digits = digits[3:]
    return f"+591{digits}"


def _normalize_sexo(value: str) -> str:
    key = _collapse(value).upper()
    if key not in SEXO_ALIASES:
        raise ValueError("Sexo invalido.")
    return SEXO_ALIASES[key]


def _normalize_departamento(value: str) -> str:
    key = _collapse(value).upper()
    if key not in DEPARTAMENTO_ALIASES:
        raise ValueError("Departamento invalido.")
    return DEPARTAMENTO_ALIASES[key]


def _normalize_nacionalidad(value: str) -> str:
    key = _collapse(value).upper()
    if key not in NACIONALIDAD_ALIASES:
        raise ValueError("Nacionalidad invalida.")
    return NACIONALIDAD_ALIASES[key]


def _validate_password_policy(value: str) -> str:
    if len(value.encode("utf-8")) > 72:
        raise ValueError("Password demasiado largo para bcrypt; use 72 bytes o menos.")
    if len(value) < 8:
        raise ValueError("Password debe tener al menos 8 caracteres.")
    if not re.search(r"[A-Z]", value):
        raise ValueError("Password debe incluir al menos una mayuscula.")
    if not re.search(r"[a-z]", value):
        raise ValueError("Password debe incluir al menos una minuscula.")
    if not re.search(r"\d", value):
        raise ValueError("Password debe incluir al menos un numero.")
    return value


class ClientPersonaCreate(BaseModel):
    ci: str = Field(..., min_length=5, max_length=20)
    nombre: str = Field(..., min_length=2, max_length=50)
    apellido: str = Field(..., min_length=2, max_length=50)
    zona: str = Field(..., min_length=2, max_length=50)
    telefono: str = Field(..., min_length=8, max_length=20)
    direccion: str = Field(..., min_length=5, max_length=150)
    sexo: str = Field(..., max_length=20)
    departamento: str = Field(..., max_length=50)
    nacionalidad: str = Field(..., max_length=50)
    fecha_nacimiento: date | None = None

    @field_validator("ci")
    @classmethod
    def validate_ci(cls, value: str) -> str:
        return _normalize_ci(value)

    @field_validator("nombre")
    @classmethod
    def validate_nombre(cls, value: str) -> str:
        return _normalize_name(value, "Nombre")

    @field_validator("apellido")
    @classmethod
    def validate_apellido(cls, value: str) -> str:
        return _normalize_name(value, "Apellido")

    @field_validator("zona")
    @classmethod
    def validate_zona(cls, value: str) -> str:
        return _normalize_required_text(value, "Zona", 2, 50)

    @field_validator("telefono")
    @classmethod
    def validate_telefono(cls, value: str) -> str:
        return _normalize_phone(value)

    @field_validator("direccion")
    @classmethod
    def validate_direccion(cls, value: str) -> str:
        return _normalize_required_text(value, "Direccion", 5, 150)

    @field_validator("sexo")
    @classmethod
    def validate_sexo(cls, value: str) -> str:
        return _normalize_sexo(value)

    @field_validator("departamento")
    @classmethod
    def validate_departamento(cls, value: str) -> str:
        return _normalize_departamento(value)

    @field_validator("nacionalidad")
    @classmethod
    def validate_nacionalidad(cls, value: str) -> str:
        return _normalize_nacionalidad(value)


class PersonaCreate(BaseModel):
    ci: constr(max_length=20)
    nombre: constr(max_length=50)
    apellido: constr(max_length=50)
    zona: constr(max_length=50)
    telefono: constr(max_length=20)
    direccion: constr(max_length=150)
    sexo: constr(max_length=20)
    departamento: constr(max_length=50)
    nacionalidad: constr(max_length=50)
    fecha_nacimiento: date

    @field_validator("ci")
    @classmethod
    def validate_ci(cls, value: str) -> str:
        return _normalize_ci(value)

    @field_validator("nombre")
    @classmethod
    def validate_nombre(cls, value: str) -> str:
        return _normalize_name(value, "Nombre")

    @field_validator("apellido")
    @classmethod
    def validate_apellido(cls, value: str) -> str:
        return _normalize_name(value, "Apellido")

    @field_validator("zona")
    @classmethod
    def validate_zona(cls, value: str) -> str:
        return _normalize_required_text(value, "Zona", 2, 50)

    @field_validator("telefono")
    @classmethod
    def validate_telefono(cls, value: str) -> str:
        return _normalize_phone(value)

    @field_validator("direccion")
    @classmethod
    def validate_direccion(cls, value: str) -> str:
        return _normalize_required_text(value, "Direccion", 5, 150)

    @field_validator("sexo")
    @classmethod
    def validate_sexo(cls, value: str) -> str:
        return _normalize_sexo(value)

    @field_validator("departamento")
    @classmethod
    def validate_departamento(cls, value: str) -> str:
        return _normalize_departamento(value)

    @field_validator("nacionalidad")
    @classmethod
    def validate_nacionalidad(cls, value: str) -> str:
        return _normalize_nacionalidad(value)

    class Config:
        json_schema_extra = {
            "example": {
                "ci": "12345678",
                "nombre": "Juan",
                "apellido": "Perez",
                "zona": "Villa Fatima",
                "telefono": "76543210",
                "direccion": "Av. Siempre Viva 123",
                "sexo": "MASCULINO",
                "departamento": "La Paz",
                "nacionalidad": "Boliviana",
                "fecha_nacimiento": "1995-06-15",
            }
        }


class RegisterConductorRequest(BaseModel):
    username: constr(min_length=3, max_length=30)
    email: EmailStr
    password: constr(min_length=8, max_length=128)
    persona: PersonaCreate
    rol_id: int
    sindicato_id: int

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return _validate_password_policy(value)

    class Config:
        json_schema_extra = {
            "example": {
                "username": "juanconductor",
                "email": "juan@example.com",
                "password": "SuperSeguro123",
                "persona": PersonaCreate.Config.json_schema_extra["example"],
                "rol_id": 1,
                "sindicato_id": 1,
            }
        }


class RegisterConductorAccountRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=72)
    persona: ClientPersonaCreate
    username: constr(min_length=3, max_length=30) | None = None

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return _validate_password_policy(value)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _collapse(value)

    class Config:
        json_schema_extra = {
            "example": {
                "email": "conductor@example.com",
                "password": "SuperSeguro123",
                "username": "juanconductor",
                "persona": {
                    "ci": "12345678",
                    "nombre": "Juan",
                    "apellido": "Perez",
                    "zona": "Villa Fatima",
                    "telefono": "76543210",
                    "direccion": "Av. Siempre Viva 123",
                    "sexo": "MASCULINO",
                    "departamento": "La Paz",
                    "nacionalidad": "Boliviana",
                },
            }
        }


class EnableConductorAccountRequest(BaseModel):
    rol_id: int
    sindicato_id: int

    class Config:
        json_schema_extra = {
            "example": {
                "rol_id": 1,
                "sindicato_id": 1,
            }
        }


class LoginRequest(BaseModel):
    email: EmailStr
    password: constr(min_length=8, max_length=128)

    class Config:
        json_schema_extra = {
            "example": {
                "email": "juan@example.com",
                "password": "SuperSeguro123",
            }
        }


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"

    class Config:
        json_schema_extra = {
            "example": {
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "bearer",
            }
        }


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"

    class Config:
        json_schema_extra = {
            "example": {
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "bearer",
            }
        }


class RefreshRequest(BaseModel):
    refresh_token: str

    class Config:
        json_schema_extra = {
            "example": {
                "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
            }
        }


class SendOtpRequest(BaseModel):
    telefono: constr(max_length=20)

    class Config:
        json_schema_extra = {
            "example": {
                "telefono": "+59170000000",
            }
        }


class VerifyOtpRequest(BaseModel):
    telefono: constr(max_length=20)
    codigo: constr(min_length=4, max_length=6)

    class Config:
        json_schema_extra = {
            "example": {
                "telefono": "+59170000000",
                "codigo": "1234",
            }
        }


class RegisterClientRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=72)
    persona: ClientPersonaCreate | None = None
    nombre: constr(max_length=50) | None = None
    apellido: constr(max_length=50) | None = None
    ci: str | None = None
    telefono: constr(max_length=20) | None = None
    zona: constr(max_length=50) | None = None
    direccion: constr(max_length=150) | None = None
    sexo: constr(max_length=20) | None = None
    departamento: constr(max_length=50) | None = None
    nacionalidad: constr(max_length=50) | None = None
    buyer_segment: constr(max_length=30) | None = None
    documento_tipo: constr(max_length=20) | None = None
    documento_numero: constr(max_length=30) | None = None
    carnet_photo_base64: str | None = None
    carnet_photo_mime_type: constr(max_length=80) | None = None
    billing_display_name: constr(max_length=160) | None = None
    billing_tax_id: constr(max_length=50) | None = None
    billing_email: EmailStr | None = None

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return _validate_password_policy(value)

    @model_validator(mode="after")
    def resolve_persona(self):
        if self.persona is not None:
            return self

        required = {
            "ci": self.ci,
            "nombre": self.nombre,
            "apellido": self.apellido,
            "zona": self.zona,
            "telefono": self.telefono,
            "direccion": self.direccion,
            "sexo": self.sexo,
            "departamento": self.departamento,
            "nacionalidad": self.nacionalidad,
        }
        missing = [key for key, value in required.items() if value is None or not str(value).strip()]
        if missing:
            raise ValueError("Datos de persona incompletos: " + ", ".join(missing))

        self.persona = ClientPersonaCreate(**required)
        return self

    class Config:
        json_schema_extra = {
            "example": {
                "email": "cliente@example.com",
                "password": "SuperSeguro123",
                "persona": {
                    "ci": "87654321",
                    "nombre": "Ana",
                    "apellido": "Garcia",
                    "zona": "Villa Fatima",
                    "telefono": "+59171234567",
                    "direccion": "Av. Siempre Viva 123",
                    "sexo": "FEMENINO",
                    "departamento": "La Paz",
                    "nacionalidad": "Boliviana",
                },
                "buyer_segment": "FLOTA",
                "documento_tipo": "CI",
                "documento_numero": "87654321",
                "carnet_photo_base64": "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQ...",
                "carnet_photo_mime_type": "image/jpeg",
                "billing_display_name": "Ana Garcia",
                "billing_tax_id": "87654321",
                "billing_email": "facturas@example.com",
            }
        }


class ClientFleetProfilePatchRequest(BaseModel):
    telefono: constr(max_length=20) | None = None
    buyer_segment: constr(max_length=30) | None = None
    documento_tipo: constr(max_length=20) | None = None
    documento_numero: constr(max_length=30) | None = None
    carnet_photo_base64: str | None = None
    carnet_photo_mime_type: constr(max_length=80) | None = None
    billing_display_name: constr(max_length=160) | None = None
    billing_tax_id: constr(max_length=50) | None = None
    billing_email: EmailStr | None = None

    @field_validator("telefono")
    @classmethod
    def validate_optional_phone(cls, value: str | None) -> str | None:
        if value is None or not str(value).strip():
            return None
        return _normalize_phone(value)

    @field_validator("buyer_segment", "documento_tipo", "documento_numero", "carnet_photo_mime_type", "billing_display_name", "billing_tax_id")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = _collapse(value)
        return cleaned or None
