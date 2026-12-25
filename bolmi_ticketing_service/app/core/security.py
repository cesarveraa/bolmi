from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from bolmi_commons.security import bearer_scheme, decode_jwt_token, _first_int, _first_str

from app.core.config import get_settings
from app.core.db import get_db
from app.models.models import UsuarioTerminal

logger = logging.getLogger("bolmi_ticketing_security")


@dataclass(frozen=True)
class Subject:
    user_id: int
    email: str
    app_context: str
    role: str
    role_id: Optional[int]
    terminal_id: Optional[int]
    usuario_terminal_id: Optional[int]
    taquilla_id: Optional[int]


# Backwards-compat alias
Principal = Subject


def get_current_principal(
    creds: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
    db: Session = Depends(get_db),
) -> Subject:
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

    app_context = (_first_str(payload, ["typ", "app_context"]) or "UNKNOWN").upper()

    user_id = _first_int(payload, ["sub", "user_id", "uid"])
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload")

    subject = Subject(
        user_id=user_id,
        email=_first_str(payload, ["email"]) or "",
        app_context=app_context,
        role=_first_str(payload, ["terminal_role", "role"]) or "TERMINAL",
        role_id=_first_int(payload, ["terminal_role_id", "rol_id", "role_id"]),
        terminal_id=_first_int(payload, ["terminal_id"]),
        usuario_terminal_id=_first_int(payload, ["usuario_terminal_id"]),
        taquilla_id=_first_int(payload, ["taquilla_id"]),
    )

    if settings.AUTH_STRICT_DB_CHECK and subject.usuario_terminal_id is not None:
        link = (
            db.query(UsuarioTerminal)
            .filter(
                UsuarioTerminal.id == subject.usuario_terminal_id,
                UsuarioTerminal.usuario_id == subject.user_id,
            )
            .first()
        )
        if not link:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Terminal membership not found")

    return subject


def require_terminal_context(
    subject: Subject = Depends(get_current_principal),
) -> Subject:
    if subject.app_context != "TERMINAL":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Terminal context required")
    return subject


def require_roles(allowed: Sequence[str]) -> Callable[[Principal], Principal]:
    allowed_set = set(allowed)

    def _checker(principal: Principal = Depends(require_terminal_context)) -> Principal:
        if principal.role not in allowed_set:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
        return principal

    return _checker
