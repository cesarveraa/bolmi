# app/core/security.py
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def get_password_hash(password: str) -> str:
    return _pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return _pwd_context.verify(plain, hashed)

from app.core.config import settings
from app.core.db import get_db
from app.models.models import Rol, Usuario, UsuarioSindicato
from app.schemas.user import UserOut

# OJO: tokenUrl es la ruta del endpoint de login (sin base_url)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


# -------------------------
# JWT
# -------------------------
def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (
        expires_delta if expires_delta else timedelta(minutes=settings.access_token_expire_minutes)
    )
    to_encode.update({"exp": expire})

    return jwt.encode(
        to_encode,
        settings.jwt_private_key_pem,
        algorithm=settings.jwt_algorithm,
        headers={"kid": "bolmi-idp-key-2026-v1"}
    )


def decode_token(token: str) -> dict:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_public_key_pem,
            algorithms=[settings.jwt_algorithm],
        )
        if payload.get("kind") == "enrollment":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Un token de enrollment no puede usarse como access token",
            )
        return payload
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o expirado",
        )


# -------------------------
# Current user helpers
# -------------------------
def get_current_user(
    db: Session = Depends(get_db),
    token: str = Depends(oauth2_scheme),
) -> tuple[Usuario, UsuarioSindicato]:
    """
    Devuelve (Usuario, UsuarioSindicato) según el token.
    Sirve para cualquier tipo (CONDUCTOR, ADMIN, etc.).
    """
    payload = decode_token(token)

    sub = payload.get("sub")
    if not sub:
        raise HTTPException(status_code=401, detail="Token inválido (sin sub)")

    try:
        user_id = int(sub)
    except ValueError:
        raise HTTPException(status_code=401, detail="Token inválido (sub no numérico)")

    user = db.query(Usuario).filter(Usuario.id == user_id).first()
    if not user or user.estado != "ACTIVO":
        raise HTTPException(status_code=401, detail="Usuario no encontrado o inactivo")

    # Preferimos usar usuario_sindicato_id si viene en el token (más exacto)
    us_id = payload.get("usuario_sindicato_id")
    us: UsuarioSindicato | None = None

    if us_id is not None:
        try:
            us_id_int = int(us_id)
        except ValueError:
            raise HTTPException(status_code=401, detail="Token inválido (usuario_sindicato_id)")

        us = (
            db.query(UsuarioSindicato)
            .filter(UsuarioSindicato.id == us_id_int, UsuarioSindicato.usuario_id == user.id)
            .first()
        )

    # Fallback: si no vino usuario_sindicato_id, agarramos el primero
    if us is None:
        us = (
            db.query(UsuarioSindicato)
            .filter(UsuarioSindicato.usuario_id == user.id)
            .first()
        )

    if not us:
        raise HTTPException(status_code=401, detail="Usuario sin asociación a sindicato")

    return user, us


def get_current_active_user(
    db: Session = Depends(get_db),
    token: str = Depends(oauth2_scheme),
) -> Usuario:
    """
    Devuelve Usuario sin forzar que tenga rol o sindicato. (Para Pasajeros)
    """
    payload = decode_token(token)

    sub = payload.get("sub")
    if not sub:
        raise HTTPException(status_code=401, detail="Token inválido (sin sub)")

    try:
        user_id = int(sub)
    except ValueError:
        raise HTTPException(status_code=401, detail="Token inválido (sub no numérico)")

    allowed_statuses = {"ACTIVO"}
    if str(payload.get("typ") or "").strip().upper() == "CONDUCTOR_PENDIENTE":
        allowed_statuses.add("PENDIENTE")
        allowed_statuses.add("PENDIENTE_HABILITACION")

    user = db.query(Usuario).filter(Usuario.id == user_id).first()
    if not user or user.estado not in allowed_statuses:
        raise HTTPException(status_code=401, detail="Usuario no encontrado o inactivo")
        
    return user

def get_current_conductor(
    current: tuple[Usuario, UsuarioSindicato] = Depends(get_current_user),
) -> tuple[Usuario, UsuarioSindicato]:
    """
    Solo permite usuarios con UsuarioSindicato.tipo == CONDUCTOR
    """
    user, us = current
    if us.tipo != "CONDUCTOR":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token válido pero el usuario no es conductor",
        )
    return user, us


# -------------------------
# Role-based access control
# -------------------------
def require_roles(allowed_roles: list[str]) -> Callable:
    """
    allowed_roles: lista de nombres de rol (campo rol.rol), ej:
      ["ADMIN_SINDICATO", "PRESIDENTE"]

    Retorna (user, us) si cumple; si no, 403.
    """
    def _dep(
        db: Session = Depends(get_db),
        current: tuple[Usuario, UsuarioSindicato] = Depends(get_current_user),
    ) -> tuple[Usuario, UsuarioSindicato]:
        user, us = current

        rol = db.query(Rol).filter(Rol.id == us.rol_id).first()
        if not rol or rol.estado != "ACTIVO":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Rol no encontrado o inactivo",
            )

        if rol.rol not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No autorizado por rol",
            )

        return user, us

    return _dep



def create_refresh_token(data: dict, expires_delta: timedelta | None = None) -> str:
    payload = data.copy()
    payload["kind"] = "refresh"
    expires = expires_delta if expires_delta else timedelta(days=settings.refresh_token_expire_days)
    return create_access_token(payload, expires_delta=expires)

def decode_refresh_token(token: str) -> dict:
    payload = decode_token(token)
    if payload.get("kind") != "refresh":
        raise HTTPException(status_code=401, detail="Refresh token inválido")
    return payload

# -------------------------
# Output mapper
# -------------------------
def conductor_to_user_out(user: Usuario, user_sindicato: UsuarioSindicato) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        email=user.email,
        persona_id=user.persona_id,
        sindicato_id=user_sindicato.sindicato_id,
        rol_id=user_sindicato.rol_id,
        estado=user.estado,
        fecha_registro=user.fecha_registro,
    )


def user_to_user_out(user: Usuario, us: UsuarioSindicato | None = None) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        email=user.email,
        persona_id=user.persona_id,
        sindicato_id=us.sindicato_id if us else None,
        rol_id=us.rol_id if us else None,
        estado=user.estado,
        fecha_registro=user.fecha_registro,
    )
