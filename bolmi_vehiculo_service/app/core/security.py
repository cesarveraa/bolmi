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
)

from app.core.config import get_settings
from app.core.db import get_db
from app.models.models import Rol, Usuario, UsuarioSindicato

logger = logging.getLogger("bolmi_vehiculo_security")


@dataclass(frozen=True)
class Principal:
    user_id: int
    usuario_sindicato_id: int
    sindicato_id: int
    role_id: int
    role: str
    tipo: str


def _get_int(payload: dict, *keys: str) -> int:
    for k in keys:
        v = payload.get(k)
        if v is None:
            continue
        try:
            return int(v)
        except Exception:
            continue
    raise ValueError(f"Missing int claim (tried: {keys})")


def _get_str(payload: dict, *keys: str, default: str = "") -> str:
    for k in keys:
        v = payload.get(k)
        if v is None:
            continue
        s = str(v)
        if s:
            return s
    return default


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
        user_id = _get_int(payload, "sub")
        role_id = _get_int(payload, "rid", "rol_id", "current_role_id")
        sindicato_id = _get_int(payload, "sid", "sindicato_id", "current_sindicato_id")
        usid = _get_int(payload, "usid", "usuario_sindicato_id")
        tipo = _get_str(payload, "typ", "tipo", default="")
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload") from e

    kind = payload.get("kind")
    if kind is not None and str(kind) != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token kind")

    rol = db.query(Rol).filter(Rol.id == role_id).first()
    if not rol or (rol.estado and rol.estado != "ACTIVO"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Role not allowed")

    if settings.AUTH_STRICT_DB_CHECK:
        u = db.query(Usuario).filter(Usuario.id == user_id).first()
        if not u or (u.estado and u.estado != "ACTIVO"):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive")

        link = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == usid).first()
        if not link:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User not linked to sindicato")
        if int(link.usuario_id) != user_id or int(link.sindicato_id) != sindicato_id or int(link.rol_id) != role_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token does not match link")

    return Principal(
        user_id=user_id,
        usuario_sindicato_id=usid,
        sindicato_id=sindicato_id,
        role_id=role_id,
        role=rol.rol,
        tipo=tipo,
    )


def require_roles(allowed: Sequence[str]) -> Callable[[Principal], Principal]:
    allowed_set = set(allowed)

    def _checker(principal: Principal = Depends(get_current_principal)) -> Principal:
        if principal.role not in allowed_set:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
        return principal

    return _checker
