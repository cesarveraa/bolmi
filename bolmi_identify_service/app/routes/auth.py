import logging
import secrets
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from jose import jwk
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import (
    decode_refresh_token,
    decode_token,
    get_current_active_user,
    get_current_conductor,
    oauth2_scheme,
    require_roles,
    user_to_user_out,
)
from app.models.models import (
    CertificadoDispositivo,
    CredencialDispositivo,
    Dispositivo,
    EnrollmentRequest,
    PerfilPasajero,
    PerfilPasajeroFlota,
    Persona,
    Rol,
    Sesion,
    Usuario,
    UsuarioSindicato,
    UsuarioTerminal,
)
from app.schemas.auth import (
    ClientFleetProfilePatchRequest,
    EnableConductorAccountRequest,
    LoginRequest,
    RefreshRequest,
    RegisterClientRequest,
    RegisterConductorAccountRequest,
    RegisterConductorRequest,
    SendOtpRequest,
    TokenPair,
    VerifyOtpRequest,
)
from app.schemas.device import (
    CertificateRecoveryOut,
    DeviceOut,
    DeviceRegisterRequest,
    EnrollmentAuthorizeRequest,
    EnrollmentCompleteRequest,
    EnrollmentStartRequest,
    EnrollmentTokenOut,
)
from app.schemas.user import UserOut
from app.services.auth_service import AuthService

logger = logging.getLogger("auth_routes")
login_limiter = SlidingWindowRateLimiter()

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
    responses={
        401: {"description": "No autorizado / Token inválido"},
        403: {"description": "No autorizado (rol/tipo)"},
        429: {"description": "Demasiados intentos (rate limit)"},
        500: {"description": "Error interno del servidor"},
    },
)


class ClientFleetProfileOut(BaseModel):
    buyer_segment: str | None = None
    telefono: str | None = None
    documento_tipo: str | None = None
    documento_numero: str | None = None
    carnet_photo_base64: str | None = None
    carnet_photo_mime_type: str | None = None
    billing_display_name: str | None = None
    billing_tax_id: str | None = None
    billing_email: str | None = None

@router.get("/jwks", summary="Obtener JWKS público")
def get_jwks():
    """Retorna la llave pública JWT para terceros verificadores (ej. cert_service)."""
    # jose auto-transforma el de PEM a la estructura serializada n, e para RSA
    key = jwk.construct(settings.jwt_public_key_pem, algorithm=settings.jwt_algorithm)
    public_key_dict = key.to_dict()
    # Reforzamos parámetros estándar de firma
    public_key_dict.update({
        "kid": "bolmi-idp-key-2026-v1",
        "use": "sig",
        "alg": settings.jwt_algorithm
    })
    return {"keys": [public_key_dict]}


@router.post("/login", response_model=TokenPair, summary="Login (access+refresh)")
def login(credentials: LoginRequest, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    email_norm = credentials.email.strip().lower()
    user_agent = request.headers.get("user-agent", "unknown")
    key = f"login:{ip}:{email_norm}"

    login_limiter.hit(key, limit=settings.login_rate_limit_per_minute, window_seconds=60)

    user, user_sindicato = AuthService.authenticate_conductor(db, credentials)
    return AuthService.create_token_pair_for_user(db, user, user_sindicato, None, ip, user_agent)


@router.post("/conductor/login", response_model=TokenPair, summary="Login Conductor con estado de habilitacion")
def login_conductor_account(credentials: LoginRequest, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    email_norm = credentials.email.strip().lower()
    user_agent = request.headers.get("user-agent", "unknown")
    key = f"login_conductor:{ip}:{email_norm}"

    login_limiter.hit(key, limit=settings.login_rate_limit_per_minute, window_seconds=60)

    user, user_sindicato = AuthService.authenticate_conductor_account(db, credentials)
    app_context = "CONDUCTOR" if user_sindicato and user.estado == "ACTIVO" else "CONDUCTOR_PENDIENTE"
    return AuthService.create_token_pair_for_user(
        db,
        user,
        user_sindicato,
        None,
        ip,
        user_agent,
        app_context=app_context,
    )


@router.post("/login-staff", response_model=TokenPair, summary="Login staff")
def login_staff(credentials: LoginRequest, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    email_norm = credentials.email.strip().lower()
    user_agent = request.headers.get("user-agent", "unknown")
    key = f"login_staff:{ip}:{email_norm}"

    login_limiter.hit(key, limit=settings.login_rate_limit_per_minute, window_seconds=60)

    user, user_sindicato = AuthService.authenticate_staff(db, credentials, allowed_roles=["ADMIN_SINDICATO", "PRESIDENTE"])
    return AuthService.create_token_pair_for_user(db, user, user_sindicato, None, ip, user_agent)


@router.post("/terminal/login", response_model=TokenPair, summary="Login staff terminal")
def login_terminal_staff(credentials: LoginRequest, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    email_norm = credentials.email.strip().lower()
    user_agent = request.headers.get("user-agent", "unknown")
    key = f"login_terminal:{ip}:{email_norm}"

    login_limiter.hit(key, limit=settings.login_rate_limit_per_minute, window_seconds=60)

    user, user_terminal = AuthService.authenticate_terminal_staff(
        db,
        credentials,
        allowed_roles=["ADMIN_TERMINAL", "CAJERO_TERMINAL"],
    )
    return AuthService.create_token_pair_for_user(
        db,
        user,
        None,
        None,
        ip,
        user_agent,
        app_context="TERMINAL",
        ut=user_terminal,
    )


@router.post("/client/login", response_model=TokenPair, summary="Login Cliente (email+password)")
def login_client(credentials: LoginRequest, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    email_norm = credentials.email.strip().lower()
    user_agent = request.headers.get("user-agent", "unknown")
    key = f"login_client:{ip}:{email_norm}"

    login_limiter.hit(key, limit=settings.login_rate_limit_per_minute, window_seconds=60)

    user = AuthService.authenticate_client(db, credentials)
    return AuthService.create_token_pair_for_user(db, user, None, None, ip, user_agent, app_context="CLIENTE")


@router.post("/client/register", response_model=UserOut, status_code=status.HTTP_201_CREATED, summary="Registro público de Cliente")
def register_client(data: RegisterClientRequest, req: Request, db: Session = Depends(get_db)):
    # Endpoint público sin auth — vector típico de creación masiva de
    # cuentas. 10/hora por IP es holgado para usuarios reales (retries
    # legítimos de un usuario que se equivoca en email/CI) y duro contra
    # scripts de spam. Para redes NAT/escuela con muchos usuarios
    # simultáneos el límite por hora absorbe sin afectar UX.
    ip = req.client.host if req.client else "unknown"
    login_limiter.hit(
        f"register_client:{ip}",
        limit=settings.register_rate_limit_per_hour,
        window_seconds=3600,
    )
    try:
        user = AuthService.register_client(db, data)
        return user_to_user_out(user, None)
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Conflicto al registrar cliente. Revise email, CI o telefono.",
                "field_errors": {},
            },
        ) from e
    except SQLAlchemyError as e:
        db.rollback()
        raise HTTPException(status_code=500, detail="Error al registrar cliente") from e


@router.post("/conductor/register", response_model=UserOut, status_code=status.HTTP_201_CREATED, summary="Registro de cuenta de Conductor pendiente")
def register_conductor_account(data: RegisterConductorAccountRequest, req: Request, db: Session = Depends(get_db)):
    # Mismo razonamiento que register_client: endpoint público sin auth,
    # crear cuentas conductor en bulk es vector de abuso. Mismo límite.
    ip = req.client.host if req.client else "unknown"
    login_limiter.hit(
        f"register_conductor:{ip}",
        limit=settings.register_rate_limit_per_hour,
        window_seconds=3600,
    )
    try:
        user = AuthService.register_conductor_account(db, data)
        return user_to_user_out(user, None)
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Conflicto al registrar conductor. Revise email, CI o username.",
                "field_errors": {},
            },
        ) from e
    except SQLAlchemyError as e:
        db.rollback()
        raise HTTPException(status_code=500, detail="Error al registrar conductor") from e


@router.get("/client/profile", response_model=ClientFleetProfileOut, summary="Perfil extendido de comprador/flota")
def get_client_fleet_profile(
    token: str = Depends(oauth2_scheme),
    current=Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    token_data = decode_token(token)
    if token_data.get("typ") not in {"CLIENTE", "PASAJERO"}:
        raise HTTPException(status_code=403, detail="Contexto cliente requerido")
    profile = db.query(PerfilPasajeroFlota).filter(PerfilPasajeroFlota.usuario_id == current.id).first()
    if not profile:
        return ClientFleetProfileOut()
    return ClientFleetProfileOut(
        buyer_segment=profile.buyer_segment,
        telefono=profile.telefono_contacto,
        documento_tipo=profile.documento_tipo,
        documento_numero=profile.documento_numero,
        carnet_photo_base64=profile.carnet_photo_base64,
        carnet_photo_mime_type=profile.carnet_photo_mime_type,
        billing_display_name=profile.billing_display_name,
        billing_tax_id=profile.billing_tax_id,
        billing_email=profile.billing_email,
    )


@router.patch("/client/profile", response_model=ClientFleetProfileOut, summary="Actualizar perfil extendido de comprador/flota")
def patch_client_fleet_profile(
    payload: ClientFleetProfilePatchRequest,
    token: str = Depends(oauth2_scheme),
    current=Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    token_data = decode_token(token)
    if token_data.get("typ") not in {"CLIENTE", "PASAJERO"}:
        raise HTTPException(status_code=403, detail="Contexto cliente requerido")
    profile = AuthService.update_client_fleet_profile(db, current, payload)
    return ClientFleetProfileOut(
        buyer_segment=profile.buyer_segment,
        telefono=profile.telefono_contacto,
        documento_tipo=profile.documento_tipo,
        documento_numero=profile.documento_numero,
        carnet_photo_base64=profile.carnet_photo_base64,
        carnet_photo_mime_type=profile.carnet_photo_mime_type,
        billing_display_name=profile.billing_display_name,
        billing_tax_id=profile.billing_tax_id,
        billing_email=profile.billing_email,
    )


@router.post("/refresh", response_model=TokenPair, summary="Renovar Access Token")
def refresh_token(payload: RefreshRequest, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent", "unknown")

    data = decode_refresh_token(payload.refresh_token)
    jti = data.get("jti")
    sid = data.get("sid")
    user, us, ut, sesion_antigua = AuthService.validate_session(db, data)
    
    # EVIDENCIA SQL REAL:
    sql_check = db.execute(text("SELECT id, dispositivo_id, usuario_id FROM sesion WHERE id = :sid"), {"sid": sid}).fetchone()
    
    logger.info("[BOLMI_ID_BIND_FIX] Entering /auth/refresh")
    logger.info(f"[BOLMI_ID_BIND_FIX] Refresh Token claims: sid={sid}")
    logger.info(f"[BOLMI_ID_BIND_FIX] RAW SQL RECORD: id={sql_check[0]}, dispositivo_id={sql_check[1]}, usuario_id={sql_check[2]}")
    logger.info(f"[BOLMI_ID_BIND_FIX] ORM Object: sesion.id={sesion_antigua.id}, sesion.dispositivo_id={sesion_antigua.dispositivo_id}")
    
    # Revocamos la sesión antigua
    sesion_antigua.estado = "CERRADA"
    db.commit()

    # Determinar contexto basado en el token anterior
    old_typ = data.get("typ", "PASAJERO")

    return AuthService.create_token_pair_for_user(
        db, user, us, 
        str(sesion_antigua.dispositivo_id) if sesion_antigua.dispositivo_id else None, 
        ip, user_agent,
        app_context=old_typ,
        ut=ut,
    )


@router.post("/logout", summary="Logout de aplicación")
def logout(payload: RefreshRequest, db: Session = Depends(get_db)):
    try:
        data = decode_refresh_token(payload.refresh_token)
        jti = data.get("jti")
        if jti:
            sesion = db.query(Sesion).filter(Sesion.refresh_token_jti == jti).first()
            if sesion and sesion.estado == "ACTIVA":
                sesion.estado = "CERRADA"
                db.commit()
    except Exception:
        pass
    return {"status": "ok", "message": "Sesión cerrada satisfactoriamente"}


@router.post("/otp/send", summary="Solicitar código OTP por SMS")
def send_otp(request: SendOtpRequest, req: Request, db: Session = Depends(get_db)):
    # Limita por (IP, telefono) — un mismo número desde una misma IP no
    # puede pedir más de N códigos por minuto. Cubre dos vectores:
    #   - costo: cada SMS cuesta, abuso desde un script lo dispara
    #   - DoS al usuario: alguien puede gastar la cuota SMS de un teléfono
    # Si en algún momento el alerting muestra burst en una IP única con
    # teléfonos distintos, agregar un segundo limiter por IP plana.
    ip = req.client.host if req.client else "unknown"
    telefono_norm = (request.telefono or "").strip()
    login_limiter.hit(
        f"otp_send:{ip}:{telefono_norm}",
        limit=settings.otp_send_rate_limit_per_minute,
        window_seconds=60,
    )
    challenge = AuthService.send_otp(db, request.telefono)
    return {"status": "ok", "message": "Código enviado", "expires_in": 300, "cooldown": 60}

@router.post("/otp/verify", response_model=TokenPair, summary="Verificar código OTP y obtener sesión")
def verify_otp(request: VerifyOtpRequest, req: Request, db: Session = Depends(get_db)):
    ip = req.client.host if req.client else "unknown"
    user_agent = req.headers.get("user-agent", "unknown")
    # Anti brute-force del código de 6 dígitos. Se aplica ANTES de tocar
    # la base — sin esto, un atacante con el teléfono de la víctima podía
    # hacer 1M intentos rápidos contra el endpoint sin retención. Limit
    # de 5/min eleva el costo a ~55h continuas, espacio sobrado para que
    # alertas / monitor humano reaccionen.
    telefono_norm = (request.telefono or "").strip()
    login_limiter.hit(
        f"otp_verify:{ip}:{telefono_norm}",
        limit=settings.otp_verify_rate_limit_per_minute,
        window_seconds=60,
    )
    dispositivo_id = None # Opcional si el cliente manda en un header futuro
    return AuthService.verify_otp(db, request.telefono, request.codigo, dispositivo_id, ip, user_agent)


@router.get("/me", summary="Identidad Universal")
def me(
    request: Request,
    token: str = Depends(oauth2_scheme),
    current=Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    user = current

    token_data = decode_token(token)
    current_typ = token_data.get("typ", "UNKNOWN")
    membership = None
    terminal_link = None
    role = None
    persona = None
    pasajero_node = None
    conductor_node = None
    terminal_node = None

    if current_typ != "CLIENTE":
        membership_query = db.query(UsuarioSindicato).filter(UsuarioSindicato.usuario_id == user.id)
        token_usid = token_data.get("usuario_sindicato_id") or token_data.get("usid")
        if token_usid:
            try:
                membership_query = membership_query.filter(UsuarioSindicato.id == int(token_usid))
            except (TypeError, ValueError):
                logger.warning("Ignoring non-numeric usuario_sindicato_id=%s in /auth/me", token_usid)
        membership = membership_query.order_by(UsuarioSindicato.id.asc()).first()
        if membership:
            role = db.query(Rol).filter(Rol.id == membership.rol_id).first()
            if membership.tipo == "CONDUCTOR":
                sindicato = membership.sindicato
                conductor_node = {
                    "sindicato": sindicato.nombre if sindicato else None,
                    "rol_id": membership.rol_id,
                    "estado_habilitacion": "HABILITADO",
                    "operativo_habilitado": True,
                }
    if current_typ == "CONDUCTOR_PENDIENTE" and conductor_node is None:
        conductor_node = {
            "sindicato": None,
            "rol_id": None,
            "estado_habilitacion": "PENDIENTE",
            "operativo_habilitado": False,
            "mensaje": "Tu cuenta fue creada, pero aun no esta habilitada por tu sindicato.",
        }
    if current_typ == "TERMINAL":
        terminal_link = db.query(UsuarioTerminal).filter(UsuarioTerminal.usuario_id == user.id).first()
        if terminal_link:
            role = db.query(Rol).filter(Rol.id == terminal_link.rol_id).first()
            terminal_node = {
                "terminal_id": terminal_link.terminal_id,
                "taquilla_id": terminal_link.taquilla_id,
                "rol_id": terminal_link.rol_id,
            }
    elif current_typ in {"CLIENTE", "PASAJERO"}:
        try:
            perfil = db.query(PerfilPasajero).filter(PerfilPasajero.usuario_id == user.id).first()
            perfil_flota = db.query(PerfilPasajeroFlota).filter(PerfilPasajeroFlota.usuario_id == user.id).first()
        except SQLAlchemyError:
            logger.exception("Failed resolving passenger profile for user_id=%s", user.id)
            db.rollback()
            perfil = None
            perfil_flota = None
            pasajero_node = {
                "estado_verificacion": "NO_DISPONIBLE",
                "preferencias": None,
                "profile_error": "PROFILE_UNAVAILABLE",
            }
        if perfil:
            pasajero_node = {
                "estado_verificacion": perfil.estado_verificacion,
                "preferencias": perfil.preferencias_json,
            }
            if perfil_flota:
                pasajero_node["flota"] = {
                    "buyer_segment": perfil_flota.buyer_segment,
                    "telefono": perfil_flota.telefono_contacto,
                    "documento_tipo": perfil_flota.documento_tipo,
                    "documento_numero": perfil_flota.documento_numero,
                    "carnet_photo_mime_type": perfil_flota.carnet_photo_mime_type,
                    "billing_display_name": perfil_flota.billing_display_name,
                    "billing_tax_id": perfil_flota.billing_tax_id,
                    "billing_email": perfil_flota.billing_email,
                }

    try:
        persona = db.query(Persona).filter(Persona.id == user.persona_id).first()
    except SQLAlchemyError:
        logger.exception("Failed resolving persona for user_id=%s", user.id)
        raise

    role_name = role.rol if role else None
    roles = []
    if role_name:
        roles.append(role_name)
    if pasajero_node and "CLIENTE" not in roles:
        roles.append("CLIENTE")
    if conductor_node:
        conductor_role = "CONDUCTOR" if conductor_node.get("operativo_habilitado") else "CONDUCTOR_PENDIENTE"
        if conductor_role not in roles:
            roles.append(conductor_role)
    if terminal_node and "TERMINAL" not in roles:
        roles.append("TERMINAL")

    persona_payload = {
        "id": persona.id if persona else None,
        "ci": persona.ci if persona else "",
        "nombre": persona.nombre if persona else "Usuario",
        "apellido": persona.apellido if persona else "",
        "zona": persona.zona if persona else "",
        "telefono": persona.telefono if persona else "",
        "direccion": persona.direccion if persona else "",
        "sexo": persona.sexo if persona else "",
        "departamento": persona.departamento if persona else "",
        "nacionalidad": persona.nacionalidad if persona else "",
        "fecha_nacimiento": persona.fecha_nacimiento.isoformat() if persona and persona.fecha_nacimiento else None,
    }

    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "estado": user.estado,
        "fecha_registro": user.fecha_registro.isoformat() if user.fecha_registro else None,
        "roles": roles,
        "active_context": current_typ,
        "role": role_name,
        "rol_id": membership.rol_id if membership else None,
        "sindicato_id": membership.sindicato_id if membership else None,
        "usuario_sindicato_id": membership.id if membership else None,
        "terminal_id": terminal_node["terminal_id"] if terminal_node else None,
        "usuario_terminal_id": terminal_link.id if current_typ == "TERMINAL" and terminal_node else None,
        "taquilla_id": terminal_node["taquilla_id"] if terminal_node else None,
        "rol": {
            "id": role.id,
            "rol": role.rol,
            "descripcion": role.descripcion,
            "estado": role.estado,
        } if role else None,
        "persona": persona_payload,
        "identidad": {
            "nombre": persona_payload["nombre"],
            "apellido": persona_payload["apellido"],
            "ci": persona_payload["ci"],
            "telefono": persona_payload["telefono"],
        },
        "profiles": {
            "cliente": pasajero_node,
            "conductor": conductor_node,
            "terminal": terminal_node,
        },
    }
    
    # Resolver Perfil Pasajero
    pasajero_node = None
    if user.perfil_pasajero:
        pasajero_node = {
            "estado_verificacion": user.perfil_pasajero.estado_verificacion,
            "preferencias": user.perfil_pasajero.preferencias_json
        }
        
    # Resolver Perfil Conductor
    conductor_node = None
    if user.persona_id:
        uss = db.query(UsuarioSindicato).filter(UsuarioSindicato.usuario_id == user.id, UsuarioSindicato.tipo == "CONDUCTOR").first()
        if uss:
            sindicato = uss.sindicato
            conductor_node = {
                "sindicato": sindicato.nombre,
                "rol_id": uss.rol_id,
            }
            
    roles = []
    if pasajero_node: roles.append("CLIENTE")
    if conductor_node: roles.append("CONDUCTOR")
    
    persona = db.query(Persona).filter(Persona.id == user.persona_id).first()
    
    # Contexto de la sesión actual
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    current_typ = "UNKNOWN"
    if token:
        try:
            current_typ = decode_token(token).get("typ", "UNKNOWN")
        except: pass

    return {
        "id": user.id,
        "email": user.email,
        "fecha_registro": user.fecha_registro.isoformat() if user.fecha_registro else None,
        "roles": roles,
        "active_context": current_typ,
        "identidad": {
            "nombre": persona.nombre if persona else "Usuario",
            "apellido": persona.apellido if persona else "",
            "ci": persona.ci if persona else "",
            "telefono": persona.telefono if persona else "",
        },
        "profiles": {
            "cliente": pasajero_node,
            "conductor": conductor_node
        }
    }


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar cuenta propia (soft-delete + anonimización)",
    description=(
        "Elimina permanentemente la cuenta del usuario autenticado. "
        "La acción es irreversible: datos personales (email, CI, teléfono, nombre) "
        "son anonimizados y todos los refresh tokens quedan revocados. "
        "El historial transaccional (viajes, pagos) se conserva por requerimiento "
        "del banco partner. Requiere token de acceso válido del propio usuario."
    ),
)
def delete_my_account(
    current: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Soft-delete + anonimización de la cuenta propia.

    El `sub` del token determina qué cuenta se borra — un usuario A no puede
    borrar la cuenta de un usuario B porque `get_current_active_user` resuelve
    siempre al propietario del token.

    Idempotente: si la cuenta ya está eliminada (deleted_at != NULL), devuelve
    204 sin ejecutar la lógica de borrado nuevamente.
    """
    # Idempotencia: si ya está eliminada, 204 sin re-procesar.
    if current.deleted_at is not None:
        return

    try:
        AuthService.delete_account(db, current)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("delete_account failed user_id=%s", current.id)
        raise HTTPException(status_code=500, detail="Error al eliminar la cuenta") from exc


@router.get("/me-conductor", response_model=UserOut)
def me_conductor(current=Depends(get_current_conductor)):
    user, us = current
    return user_to_user_out(user, us)


# ==================================
# DEVICE MANAGEMENT
# ==================================
@router.post("/device/register", response_model=DeviceOut, summary="Registrar dispositivo propio")
def register_device(
    payload: DeviceRegisterRequest,
    req: Request,
    token: str = Depends(oauth2_scheme),
    current=Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    user = current
    # Aunque este endpoint requiere token activo, igual lo limitamos para
    # prevenir abuso desde una sesión comprometida (script registrando
    # dispositivos en bulk para colectar certificados PKI). El límite
    # se aplica por user_id porque la IP detrás de NAT corporativo
    # podría legítimamente tener muchos usuarios distintos llamando.
    login_limiter.hit(
        f"device_register:{user.id}",
        limit=settings.device_register_rate_limit_per_hour,
        window_seconds=3600,
    )

    token_data = decode_token(token)
    sid = token_data.get("sid")
    old_device_id = token_data.get("device_id")
    app_context = token_data.get("typ")

    logger.info("[BOLMI_ID_BIND_FIX] Entering /auth/device/register")
    logger.info(f"[BOLMI_ID_BIND_FIX] JWT claims read: sub={user.id}, sid={sid}, previo device_id={old_device_id}, typ={app_context}")

    dispositivo = AuthService.register_device(db, user, payload, app_context=app_context)
    
    if sid:
        try:
            sid_uuid = uuid.UUID(str(sid))
            sesion = db.query(Sesion).filter(Sesion.id == sid_uuid, Sesion.estado == "ACTIVA").with_for_update().first()
            if sesion:
                logger.info(f"[BOLMI_ID_BIND_FIX] Resolved Sesion from SQL: {sesion.id}")
                logger.info(f"[BOLMI_ID_BIND_FIX] sesion.dispositivo_id antes: {sesion.dispositivo_id}")
                
                # FIJAR UUID Y HACER FLUSH DIRECTO PARA ASEGURAR PERSISTENCIA EN SQL
                sesion.dispositivo_id = dispositivo.id
                db.flush()
                db.commit()
                db.refresh(sesion)
                
                logger.info(f"[BOLMI_ID_BIND_FIX] sesion.dispositivo_id después: {sesion.dispositivo_id}")
            else:
                logger.warning(f"[BOLMI_ID_BIND_FIX] Could not locate active Sesion in SQL for sid={sid_uuid}")
        except Exception as e:
            db.rollback()
            logger.error(f"[BOLMI_ID_BIND_FIX] Excepción ORM asignando dispositivo a sesión: {str(e)}")
            
    return dispositivo


@router.get("/device/certificate/current", response_model=CertificateRecoveryOut, summary="Recuperar certificado activo del dispositivo")
def get_current_certificate(
    token: str = Depends(oauth2_scheme),
    current=Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Permite al cliente descargar su certificado activo. Útil para el caso operativo:
    'Fase 3: Completado por S2S, pero la red móvil falló y no recibió PEM'.
    """
    user = current
    from jose import jwt
    try:
        data = jwt.decode(token, settings.jwt_public_key_pem, algorithms=[settings.jwt_algorithm])
    except Exception:
        raise HTTPException(status_code=401, detail="Token no válido")
        
    if data.get("kind") == "enrollment":
        raise HTTPException(status_code=403, detail="Un token de enrollment no puede usarse para recuperar certificados")
        
    device_id = data.get("device_id")
    if not device_id:
        raise HTTPException(status_code=400, detail="Sesión no enlazada a un dispositivo")
        
    try:
        dev_uuid = uuid.UUID(str(device_id))
    except ValueError:
        raise HTTPException(status_code=400, detail="Dispositivo ID no tiene formato válido")
        
    cert = (
        db.query(CertificadoDispositivo)
        .join(CredencialDispositivo, CredencialDispositivo.id == CertificadoDispositivo.credencial_dispositivo_id)
        .filter(
            CertificadoDispositivo.dispositivo_id == dev_uuid,
            CertificadoDispositivo.estado == "ACTIVO",
            CredencialDispositivo.estado == "ACTIVA"
        )
        .first()
    )
    
    if not cert:
        raise HTTPException(status_code=404, detail="No hay certificado activo para este dispositivo")
        
    return {
        "certificate_pem": cert.certificate_pem,
        "serial_number": cert.serial_number,
        "not_after": cert.not_after
    }


@router.post("/device/enroll/start", response_model=EnrollmentTokenOut, summary="Fase 1: Pre-autorizar cert")
def start_enrollment(
    payload: EnrollmentStartRequest, 
    token: str = Depends(oauth2_scheme),
    current=Depends(get_current_active_user), 
    db: Session = Depends(get_db)
):
    user = current
    try:
        from jose import jwt
        token_data = jwt.decode(token, settings.jwt_public_key_pem, algorithms=[settings.jwt_algorithm])
    except Exception:
        raise HTTPException(status_code=401, detail="Token inválido")
        
    device_id = token_data.get("device_id")
    
    if not device_id:
        raise HTTPException(
            status_code=400, 
            detail="La sesión no está enlazada al device. Repita refresh después de registrar."
        )
        
    enroll_token, exp = AuthService.create_enrollment_token(db, user, device_id, payload.public_key_fingerprint)
    return {"enrollment_token": enroll_token, "expires_in": exp}


@router.post("/register-conductor", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register_conductor(
    data: RegisterConductorRequest,
    db: Session = Depends(get_db),
    current=Depends(require_roles(["ADMIN_SINDICATO", "PRESIDENTE"])),
):
    try:
        requester_user, requester_us = current
        if requester_us.sindicato_id != data.sindicato_id:
            raise HTTPException(status_code=403, detail="Sindicato mismatch")

        user, us = AuthService.register_conductor(db, data)
        return user_to_user_out(user, us)
    except SQLAlchemyError as e:
        db.rollback()
        raise HTTPException(status_code=500, detail="Error DB") from e


@router.post("/conductor/{user_id}/enable", response_model=UserOut, summary="Habilitar cuenta pendiente de conductor")
def enable_conductor_account(
    user_id: int,
    data: EnableConductorAccountRequest,
    db: Session = Depends(get_db),
    current=Depends(require_roles(["ADMIN_SINDICATO", "PRESIDENTE"])),
):
    try:
        _requester_user, requester_us = current
        if requester_us.sindicato_id != data.sindicato_id:
            raise HTTPException(status_code=403, detail="Sindicato mismatch")

        user, us = AuthService.enable_conductor_account(db, user_id, data)
        return user_to_user_out(user, us)
    except SQLAlchemyError as e:
        db.rollback()
        raise HTTPException(status_code=500, detail="Error DB") from e


# ==================================
# INTERNAL ROUTER: S2S CERT SERVICE Y CA
# ==================================
internal_router = APIRouter(prefix="/internal/auth", tags=["internal"])

# OIDC + API-key dual-mode auth dependency from bolmi_commons.
# INTERNAL_AUTH_MODE (env var, default "both") controls which mechanisms
# are accepted.  Pass settings.internal_api_key so tests that set it
# directly (without the env var) continue to work.
from bolmi_commons.auth.internal_server import make_internal_auth_dependency  # noqa: E402

# Assign the async dependency callable directly — FastAPI resolves it via Depends().
verify_internal_api_key = make_internal_auth_dependency(
    expected_apikey=settings.internal_api_key
)


@internal_router.post("/enrollment/authorize")
def authorize_enrollment(
    payload: EnrollmentAuthorizeRequest, 
    enrollment_token: str | None = Header(None),
    db: Session = Depends(get_db), 
    authorized: bool = Depends(verify_internal_api_key)
):
    """(Phase 2) Cert_Service consulta si puede expedir el certificado, consumiendo el JWT."""
    if not enrollment_token:
        raise HTTPException(status_code=401, detail="Token no provisto")
        
    try:
        from jose import jwt
        data = jwt.decode(enrollment_token, settings.jwt_public_key_pem, algorithms=[settings.jwt_algorithm])
    except Exception:
        raise HTTPException(status_code=401, detail="Token de enrollment no es válido o expirado")
        
    jti = data.get("jti")
    if not jti:
        raise HTTPException(status_code=401, detail="Token sin JTI")
        
    if data.get("kind") != "enrollment":
        raise HTTPException(status_code=401, detail="El JWT no es un enrollment token")
        
    expected_fp = data.get("public_key_fingerprint")
    
    if payload.public_key_fingerprint != expected_fp:
        raise HTTPException(status_code=400, detail="Diferencia de key fingerprint en pre-autorizado")
        
    req = db.query(EnrollmentRequest).filter(EnrollmentRequest.token_jti == jti).with_for_update().first()
    
    if not req:
        db.rollback()
        raise HTTPException(status_code=400, detail="Req inválido o pre-consumido")
        
    if req.estado == "AUTORIZADO":
        db.rollback()
        return {"status": "already_authorized", "dispositivo_id": req.dispositivo_id, "usuario_id": req.usuario_id}
        
    if req.estado != "PENDIENTE":
        db.rollback()
        raise HTTPException(status_code=400, detail="Req no está PENDIENTE")
        
    if req.expires_at < datetime.utcnow():
        req.estado = "EXPIRADO"
        db.commit()
        raise HTTPException(status_code=400, detail="Enrollment de vigencia muy corta, expirado")
        
    # Validación explícita de consistencia de JWT versus Fila Real de Base de Datos
    device_id = data.get("device_id")
    if str(device_id) != str(req.dispositivo_id):
        db.rollback()
        raise HTTPException(status_code=400, detail="Inconsistencia de claims: device_id no concuerda.")
        
    # Validaciones adicionales prometidas en diseño
    dispositivo = db.query(Dispositivo).filter(Dispositivo.id == req.dispositivo_id).first()
    credencial = db.query(CredencialDispositivo).filter(CredencialDispositivo.id == req.credencial_dispositivo_id).first()
    
    if not dispositivo or dispositivo.estado != 'ACTIVO':
        req.estado = "REVOCADO"
        req.revocation_reason = "Dispositivo inactivo o revocado"
        db.commit()
        raise HTTPException(status_code=403, detail="El dispositivo asociado ya no está activo")
        
    if credencial and credencial.estado != 'ACTIVA':
        req.estado = "REVOCADO"
        req.revocation_reason = "Credencial base revocada"
        db.commit()
        raise HTTPException(status_code=403, detail="La credencial asociada ya no está activa")

    req.estado = "AUTORIZADO"
    req.authorized_at = datetime.utcnow()
    db.commit()
    
    return {"status": "authorized", "dispositivo_id": req.dispositivo_id, "usuario_id": req.usuario_id}


@internal_router.post("/enrollment/complete")
def complete_enrollment(
    payload: EnrollmentCompleteRequest,
    enrollment_token: str | None = Header(None),
    db: Session = Depends(get_db),
    authorized: bool = Depends(verify_internal_api_key)
):
    """(Phase 3) Cert_Service sube la metadata pública del Cert final para nuestro control de estado."""
    if not enrollment_token:
        raise HTTPException(status_code=401, detail="Token no provisto")
        
    try:
        from jose import jwt
        data = jwt.decode(enrollment_token, settings.jwt_public_key_pem, algorithms=[settings.jwt_algorithm])
    except Exception:
        raise HTTPException(status_code=401, detail="Token no válido")
        
    jti = data.get("jti")
    if not jti:
        raise HTTPException(status_code=401, detail="Token sin JTI")
        
    if data.get("kind") != "enrollment":
        raise HTTPException(status_code=401, detail="El JWT no es un enrollment token")
        
    req = db.query(EnrollmentRequest).filter(EnrollmentRequest.token_jti == jti).with_for_update().first()
    
    if not req:
        db.rollback()
        raise HTTPException(status_code=400, detail="Request inválido")
        
    # Idempotencia: si ya se consumió y tiene certificado, devolver éxito silencioso
    if req.estado == "CONSUMIDO" and req.certificado_dispositivo_id:
        db.rollback()
        return {"status": "already_completed", "certificado_id": req.certificado_dispositivo_id}
        
    if req.estado != "AUTORIZADO":
        db.rollback()
        raise HTTPException(status_code=400, detail="Request no autorizado o fuera de estado")
        
    # Validación explícita de Fingerprint en Fase 3
    if payload.public_key_fingerprint != req.public_key_fingerprint_expected:
        db.rollback()
        raise HTTPException(status_code=400, detail="Fingerprint no coincide con el pre-autorizado")
        
    # Validación explícita de consistencia de JWT versus Fila Real
    device_id = data.get("device_id")
    if str(device_id) != str(req.dispositivo_id):
        db.rollback()
        raise HTTPException(status_code=400, detail="Inconsistencia de claims: device_id no concuerda.")

    # VIRTUAL CREDENTIAL GENERATION (Phase 3 Reconcile):
    # Si la pre-autorización no generó credencial (porque device/register fue limpio)
    # la creamos ahora, usando el fingerprint certificado por cert_service
    if not req.credencial_dispositivo_id:
        from app.services.auth_service import AuthService
        dispositivo = db.query(Dispositivo).filter(Dispositivo.id == req.dispositivo_id).first()
        cred = AuthService.register_credential(db, dispositivo, payload.public_key_fingerprint, "RSA")
        req.credencial_dispositivo_id = cred.id
        db.flush()

    cert = CertificadoDispositivo(
        dispositivo_id=req.dispositivo_id,
        credencial_dispositivo_id=req.credencial_dispositivo_id,
        enrollment_request_id=req.id,
        serial_number=payload.serial_number,
        thumbprint=payload.thumbprint,
        public_key_fingerprint=payload.public_key_fingerprint,
        subject_dn=payload.subject_dn,
        issuer_dn=payload.issuer_dn,
        signature_algorithm=payload.signature_algorithm,
        not_before=payload.not_before,
        not_after=payload.not_after,
        estado="ACTIVO",
        certificate_pem=payload.certificate_pem
    )
    db.add(cert)
    
    req.estado = "CONSUMIDO"
    req.consumed_at = datetime.utcnow()
    
    try:
        db.flush()
        req.certificado_dispositivo_id = cert.id
        db.commit()
    except IntegrityError as e:
        db.rollback()
        logger.warning(f"IntegrityError en complete_enrollment: Choque de constraint unico. {str(e)}")
        raise HTTPException(status_code=409, detail="Conflicto de integridad: Ya existe un certificado o credencial duplicada para este request.")
    
    return {"status": "completed", "certificado_id": cert.id}


class CertRenewedNotification(BaseModel):
    device_id: str
    old_serial_number: str
    new_serial_number: str
    new_thumbprint: str
    new_public_key_fingerprint: str
    new_not_before: str
    new_not_after: str


@internal_router.post("/cert/renewed")
def notify_cert_renewed(
    payload: CertRenewedNotification,
    db: Session = Depends(get_db),
    authorized: bool = Depends(verify_internal_api_key)
):
    """
    Notificación S2S del cert_service: un dispositivo renovó su certificado.
    Revoca el cert viejo en Identity y registra el nuevo.
    """
    from datetime import datetime

    from dateutil.parser import isoparse

    # Buscar cert viejo por serial_number
    old_cert = db.query(CertificadoDispositivo).filter(
        CertificadoDispositivo.serial_number == payload.old_serial_number
    ).first()

    if not old_cert:
        raise HTTPException(status_code=404, detail=f"Cert con serial {payload.old_serial_number} no encontrado en Identity")

    # Revocar el cert viejo
    old_cert.estado = "REVOCADO"
    old_cert.revoked_at = datetime.utcnow()
    old_cert.revocation_reason = "Superseded (renovación notificada por cert_service)"

    # Crear nuevo cert con la misma credencial y dispositivo
    new_cert = CertificadoDispositivo(
        dispositivo_id=old_cert.dispositivo_id,
        credencial_dispositivo_id=old_cert.credencial_dispositivo_id,
        serial_number=payload.new_serial_number,
        thumbprint=payload.new_thumbprint,
        public_key_fingerprint=payload.new_public_key_fingerprint,
        subject_dn=old_cert.subject_dn,  # mantiene el mismo Subject DN
        issuer_dn=old_cert.issuer_dn,
        signature_algorithm=old_cert.signature_algorithm,
        not_before=isoparse(payload.new_not_before),
        not_after=isoparse(payload.new_not_after),
        estado="ACTIVO",
        certificate_pem=""  # el PEM no se transmite en la notificación — cert_service lo retiene
    )
    db.add(new_cert)

    try:
        db.flush()
        db.commit()
    except IntegrityError as e:
        db.rollback()
        logger.warning(f"IntegrityError en cert/renewed: {str(e)}")
        raise HTTPException(status_code=409, detail="Conflicto de integridad al registrar renovación.")

    return {"status": "renewed", "correlation_id": str(new_cert.id)}


# Anexar Sub Router Interno
# Para que esté directo en la raíz de la app y no dentro de /auth/
# idealmente se monta en main.py, pero como esto está en auth.py, 
# se cambiará el prefix a simplemente "/internal/auth" sin anidarlo
router.include_router(internal_router, prefix="")
