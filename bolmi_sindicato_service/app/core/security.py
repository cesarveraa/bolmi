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
)

from app.core.config import get_settings
from app.core.db import get_db
from app.models.models import Rol, Usuario, UsuarioSindicato

logger = logging.getLogger("bolmi_sindicato_security")


@dataclass(frozen=True)
class Principal:
    user_id: int
    username: str
    email: str
    role_id: int
    sindicato_id: int
    role: str


def get_current_principal(
    creds: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
    db: Session = Depends(get_db),
) -> Principal:
    if creds is None or not creds.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")

    settings = get_settings()
    payload = decode_jwt_token(
        creds.credentials,
        jwt_public_key_pem=settings.JWT_PUBLIC_KEY_PEM,
        jwt_secret_key=settings.JWT_SECRET_KEY,
        allow_legacy_hs256=settings.ALLOW_LEGACY_HS256,
        logger=logger,
    )

    try:
        user_id = int(payload.get("sub"))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload") from e

    role_id = _first_int(payload, ["current_role_id", "rid", "rol_id", "role_id"])
    sindicato_id = _first_int(
        payload,
        ["current_sindicato_id", "sid_sindicato", "sindicato_id", "sid"],
    )
    if role_id is None or sindicato_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload")

    username = str(payload.get("username") or "")
    email = str(payload.get("email") or "")

    rol = db.query(Rol).filter(Rol.id == role_id).first()
    if not rol or (rol.estado and rol.estado != "ACTIVO"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Role not allowed")

    role_name = rol.rol

    if settings.AUTH_STRICT_DB_CHECK:
        u = db.query(Usuario).filter(Usuario.id == user_id).first()
        if not u or (u.estado and u.estado != "ACTIVO"):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive")

        if not username:
            username = u.username
        if not email:
            email = u.email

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
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User not linked to sindicato")

    return Principal(
        user_id=user_id,
        username=username,
        email=email,
        role_id=role_id,
        sindicato_id=sindicato_id,
        role=role_name,
    )


def require_roles(allowed: Sequence[str]) -> Callable[[Principal], Principal]:
    allowed_set = set(allowed)

    def _checker(principal: Principal = Depends(get_current_principal)) -> Principal:
        if principal.role not in allowed_set:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
        return principal

    return _checker


def require_same_sindicato_or_superadmin(target_sindicato_id: int, principal: Principal) -> None:
    settings = get_settings()
    if principal.sindicato_id == target_sindicato_id:
        return
    if principal.role in set(settings.SUPERADMIN_ROLES):
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Out of sindicato scope")
