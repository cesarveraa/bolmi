from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from bolmi_commons.security import bearer_scheme, _first_int, _first_str

from app.core.config import get_settings
from app.core.db import get_db
from app.models.models import PerfilPasajero, Usuario, UsuarioSindicato

logger = logging.getLogger("bolmi_pagos_security")

settings = get_settings()


@dataclass(frozen=True)
class Subject:
    user_id: int
    email: str
    app_context: str
    app_id: Optional[str]
    device_id: Optional[str]
    role_id: Optional[int]
    sindicato_id: Optional[int]
    usuario_sindicato_id: Optional[int]
    terminal_id: Optional[int] = None
    usuario_terminal_id: Optional[int] = None
    taquilla_id: Optional[int] = None


def _decode_token(token: str) -> dict:
    from jose import JWTError, jwt

    try:
        return jwt.decode(
            token,
            settings.identity_verification_key,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        ) from exc


def get_current_subject(
    creds: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
    db: Session = Depends(get_db),
) -> Subject:
    if creds is None or not creds.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
        )

    payload = _decode_token(creds.credentials)

    user_id = _first_int(payload, ["sub", "user_id", "uid"])
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
        )

    email = _first_str(payload, ["email"]) or ""
    app_context = _first_str(payload, ["typ", "app_context"]) or "UNKNOWN"
    app_id = _first_str(payload, ["app_id"])
    device_id = _first_str(payload, ["device_id"])
    role_id = _first_int(payload, ["current_role_id", "rid", "rol_id", "role_id"])
    sindicato_id = _first_int(payload, ["current_sindicato_id", "sid_sindicato", "sindicato_id"])
    usuario_sindicato_id = _first_int(
        payload,
        ["current_usuario_sindicato_id", "usuario_sindicato_id", "usid"],
    )
    terminal_id = _first_int(payload, ["terminal_id"])
    usuario_terminal_id = _first_int(payload, ["usuario_terminal_id", "utid"])
    taquilla_id = _first_int(payload, ["taquilla_id"])

    if settings.AUTH_STRICT_DB_CHECK:
        user = db.query(Usuario).filter(Usuario.id == user_id).first()
        if not user or (user.estado and user.estado != "ACTIVO"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User inactive",
            )
        if not email:
            email = user.email or ""

    return Subject(
        user_id=user_id,
        email=email,
        app_context=app_context,
        app_id=app_id,
        device_id=device_id,
        role_id=role_id,
        sindicato_id=sindicato_id,
        usuario_sindicato_id=usuario_sindicato_id,
        terminal_id=terminal_id,
        usuario_terminal_id=usuario_terminal_id,
        taquilla_id=taquilla_id,
    )


def require_client_subject(
    subject: Subject = Depends(get_current_subject),
    db: Session = Depends(get_db),
) -> Subject:
    if subject.app_context not in {"CLIENTE", "PASAJERO"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Client context required",
        )
    if settings.AUTH_STRICT_DB_CHECK:
        profile = db.query(PerfilPasajero).filter(PerfilPasajero.usuario_id == subject.user_id).first()
        if not profile:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Passenger profile not found",
            )
    return subject


def require_conductor_subject(
    subject: Subject = Depends(get_current_subject),
    db: Session = Depends(get_db),
) -> Subject:
    if subject.app_context != "CONDUCTOR":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Conductor context required",
        )
    if settings.AUTH_STRICT_DB_CHECK:
        if subject.usuario_sindicato_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Conductor membership missing",
            )
        link = (
            db.query(UsuarioSindicato)
            .filter(
                UsuarioSindicato.id == subject.usuario_sindicato_id,
                UsuarioSindicato.usuario_id == subject.user_id,
            )
            .first()
        )
        if not link:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Conductor membership not found",
            )
    return subject


def require_terminal_subject(
    subject: Subject = Depends(get_current_subject),
) -> Subject:
    if subject.app_context != "TERMINAL":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Terminal context required",
        )
    if subject.usuario_terminal_id is None or subject.terminal_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Terminal membership missing",
        )
    return subject
