# app/schemas/user.py
from datetime import datetime

from pydantic import BaseModel, EmailStr


class UserOut(BaseModel):
    id: int
    username: str | None = None
    email: EmailStr
    persona_id: int
    sindicato_id: int | None = None
    rol_id: int | None = None
    estado: str
    fecha_registro: datetime
