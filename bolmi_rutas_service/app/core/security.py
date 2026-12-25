from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from bolmi_commons.security import (
    bearer_scheme,
    decode_jwt_token,
    _first_int,
    _first_present,
)

from app.core.config import get_settings
from app.core.db import get_db
from app.models.models import Rol, Usuario, UsuarioSindicato

logger = logging.getLogger("bolmi_rutas_security")


@dataclass(frozen=True)
class Principal:
    user_id: int
    username: str
    email: str
    role_id: int
    sindicato_id: int
    role: str


@dataclass(frozen=True)
class AuthSubject:
    sub: str
    typ: Optional[str]
    email: Optional[str]
    claims: dict


def get_current_principal(
    creds: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
    db: Session = Depends(get_db),
) -> Principal:
    if creds is None or not creds.credentials:
        raise HTTPException(status_code=401, detail="Missing bearer token")

    settings = get_settings()
    payload = decode_jwt_token(
        creds.credentials,
        jwt_public_key_pem=settings.JWT_PUBLIC_KEY_PEM,
        jwt_secret_key=settings.JWT_SECRET_KEY,
        allow_legacy_hs256=settings.ALLOW_LEGACY_HS256,
        logger=logger,
    )

    kind = payload.get("kind")
    if kind and kind != "access":
        raise HTTPException(status_code=401, detail="Wrong token type")

    user_id = _first_int(payload, ["sub", "user_id", "uid"])
    role_id = _first_int(payload, ["current_role_id", "rid", "rol_id", "role_id"])
    sindicato_id = _first_int(
        payload,
        ["current_sindicato_id", "sid_sindicato", "sindicato_id", "sid"],
    )
    if user_id is None or role_id is None or sindicato_id is None:
        raise HTTPException(status_code=401, detail="Invalid token payload")

    username = payload.get("username")
    email = payload.get("email")

    if not username or not email:
        u = db.query(Usuario).filter(Usuario.id == user_id).first()
        if not u:
            raise HTTPException(status_code=401, detail="User not found")
        username = u.username
        email = u.email

    rol = db.query(Rol).filter(Rol.id == role_id).first()
    if not rol or (rol.estado and rol.estado != "ACTIVO"):
        raise HTTPException(status_code=403, detail="Role not allowed")

    role_name = rol.rol

    if settings.AUTH_STRICT_DB_CHECK:
        u = db.query(Usuario).filter(Usuario.id == user_id).first()
        if not u or (u.estado and u.estado != "ACTIVO"):
            raise HTTPException(status_code=401, detail="User inactive")

        link = (
            db.query(UsuarioSindicato)
            .filter(
                UsuarioSindicato.usuario_id == user_id,
                UsuarioSindicato.sindicato_id == sindicato_id,
                UsuarioSindicato.rol_id == role_id,
            )
            .first()
        )
        if not link:
            raise HTTPException(status_code=403, detail="User not linked to sindicato")

    return Principal(
        user_id=user_id,
        username=str(username),
        email=str(email),
        role_id=role_id,
        sindicato_id=sindicato_id,
        role=role_name,
    )


# Auth liviana para endpoints GET (solo lectura) — acepta tokens de pasajero
# y de conductor/admin por igual. Solo exige JWT válido con `sub`.
def get_read_principal(
    creds: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
) -> AuthSubject:
    if creds is None or not creds.credentials:
        raise HTTPException(status_code=401, detail="Missing bearer token")

    settings = get_settings()
    payload = decode_jwt_token(
        creds.credentials,
        jwt_public_key_pem=settings.JWT_PUBLIC_KEY_PEM,
        jwt_secret_key=settings.JWT_SECRET_KEY,
        allow_legacy_hs256=settings.ALLOW_LEGACY_HS256,
        logger=logger,
    )

    kind = payload.get("kind")
    if kind and kind != "access":
        raise HTTPException(status_code=401, detail="Wrong token type")

    sub = _first_present(payload, ["sub", "user_id", "uid"])
    if sub is None:
        raise HTTPException(status_code=401, detail="Invalid token payload")

    return AuthSubject(
        sub=str(sub),
        typ=payload.get("typ"),
        email=payload.get("email"),
        claims=payload,
    )


def require_roles(allowed: Sequence[str]) -> Callable[[Principal], Principal]:
    allowed_set = set(allowed)

    def _checker(principal: Principal = Depends(get_current_principal)) -> Principal:
        if principal.role not in allowed_set:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
        return principal

    return _checker
