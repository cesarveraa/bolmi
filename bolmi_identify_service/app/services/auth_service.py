import hashlib
import logging
import re
import secrets
from datetime import date, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    get_password_hash,
    verify_password,
)
from app.models.models import (
    CredencialDispositivo,
    Dispositivo,
    EnrollmentRequest,
    OtpChallenge,
    PerfilPasajero,
    PerfilPasajeroFlota,
    Persona,
    Rol,
    Sesion,
    Sindicato,
    Usuario,
    UsuarioSindicato,
    UsuarioTerminal,
)
from app.schemas.auth import (
    ClientFleetProfilePatchRequest,
    EnableConductorAccountRequest,
    LoginRequest,
    RegisterClientRequest,
    RegisterConductorAccountRequest,
    RegisterConductorRequest,
    Token,
    TokenPair,
)
from app.schemas.device import DeviceRegisterRequest

logger = logging.getLogger("auth_service")

CLIENT_APP_IDENTIFIER = "app.bolmi.cliente"
CONDUCTOR_APP_IDENTIFIER = "app.bolmi.conductor"
TERMINAL_APP_IDENTIFIER = "app.bolmi.terminal"


def _normalize_app_context(app_context: str | None) -> str:
    return str(app_context or "").strip().upper()


def _expected_app_identifier(app_context: str | None) -> str | None:
    normalized = _normalize_app_context(app_context)
    if normalized in {"CLIENTE", "PASAJERO"}:
        return CLIENT_APP_IDENTIFIER
    if normalized in {"CONDUCTOR", "CONDUCTOR_PENDIENTE"}:
        return CONDUCTOR_APP_IDENTIFIER
    if normalized == "TERMINAL":
        return TERMINAL_APP_IDENTIFIER
    return None


def _canonicalize_app_identifier(raw_value: str | None) -> str | None:
    value = str(raw_value or "").strip()
    if value in {CLIENT_APP_IDENTIFIER, "com.bolmi.cliente"}:
        return CLIENT_APP_IDENTIFIER
    if value in {CONDUCTOR_APP_IDENTIFIER, "com.bolmi.conductor", "com.conductorapp"}:
        return CONDUCTOR_APP_IDENTIFIER
    if value in {TERMINAL_APP_IDENTIFIER, "com.bolmi.terminal"}:
        return TERMINAL_APP_IDENTIFIER
    return None


def _resolve_app_identifier(raw_value: str | None, app_context: str | None) -> str:
    expected = _expected_app_identifier(app_context)
    if expected is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El registro de dispositivo solo aplica a ClienteApp, ConductorApp o TerminalApp.",
        )

    canonical = _canonicalize_app_identifier(raw_value) or expected
    if canonical != expected:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="app_identifier no coincide con el contexto autenticado.",
        )

    return canonical

class AuthService:
    
    @staticmethod
    def register_conductor(db: Session, data: RegisterConductorRequest) -> tuple[Usuario, UsuarioSindicato]:
        rol = db.query(Rol).filter(Rol.id == data.rol_id, Rol.estado == "ACTIVO").first()
        if not rol:
            raise HTTPException(status_code=400, detail="Rol no encontrado o inactivo")

        sindicato = db.query(Sindicato).filter(Sindicato.id == data.sindicato_id).first()
        if not sindicato:
            raise HTTPException(status_code=400, detail="Sindicato no encontrado")

        email_norm = data.email.strip().lower()
        username_norm = data.username.strip()

        if db.query(Usuario).filter(func.lower(Usuario.email) == email_norm).first():
            raise HTTPException(status_code=400, detail="El email ya está en uso")

        if db.query(Usuario).filter(Usuario.username == username_norm).first():
            raise HTTPException(status_code=400, detail="El username ya está en uso")

        if db.query(Persona).filter(Persona.ci == data.persona.ci.strip()).first():
            raise HTTPException(status_code=400, detail="El CI ya está registrado")

        persona = Persona(
            ci=data.persona.ci.strip(),
            nombre=data.persona.nombre,
            apellido=data.persona.apellido,
            zona=data.persona.zona,
            telefono=data.persona.telefono,
            direccion=data.persona.direccion,
            sexo=data.persona.sexo,
            departamento=data.persona.departamento,
            nacionalidad=data.persona.nacionalidad,
            fecha_nacimiento=data.persona.fecha_nacimiento,
            estado="ACTIVO",
        )
        db.add(persona)
        db.flush()

        user = Usuario(
            username=username_norm,
            email=email_norm,
            password_hash=get_password_hash(data.password),
            fecha_registro=datetime.utcnow(),
            estado="ACTIVO",
            persona_id=persona.id,
        )
        db.add(user)
        db.flush()

        us = UsuarioSindicato(
            tipo="CONDUCTOR",
            rol_id=data.rol_id,
            sindicato_id=data.sindicato_id,
            usuario_id=user.id,
        )
        db.add(us)

        db.commit()
        db.refresh(user)
        db.refresh(us)
        return user, us

    @staticmethod
    def _normalize_phone(telefono: str) -> str:
        base = re.sub(r"\D", "", telefono or "")
        if base == "59100000000":
            return "+59100000000"
        if base.startswith("591") and len(base) == 11 and base[3] in {"6", "7"}:
            return f"+{base}"
        if len(base) == 8 and base[0] in {"6", "7"}:
            return f"+591{base}"
        raise HTTPException(
            status_code=400,
            detail="Telefono invalido. Use un celular boliviano de 8 digitos que inicie en 6 o 7.",
        )

    @staticmethod
    def send_otp(db: Session, telefono_raw: str) -> OtpChallenge:
        telefono = AuthService._normalize_phone(telefono_raw)

        # Check existing active challenge to enforce cooldown
        active_challenge = db.query(OtpChallenge).filter(
            OtpChallenge.telefono == telefono,
            OtpChallenge.estado == "PENDIENTE"
        ).order_by(OtpChallenge.id.desc()).first()

        if active_challenge:
            if datetime.utcnow() < active_challenge.cooldown_until:
                raise HTTPException(status_code=429, detail="Debe esperar antes de solicitar otro código.")
            # If expired logically but not marked
            if datetime.utcnow() > active_challenge.expires_at:
                active_challenge.estado = "EXPIRADO"
                db.commit()

        # Check SIM Swap / Collision: Is this phone already linked to a conductor?
        perfil = db.query(PerfilPasajero).filter(PerfilPasajero.telefono_normalizado == telefono).first()
        if not perfil:
            persona = db.query(Persona).filter(Persona.telefono == telefono).first()
            if persona:
                usr = db.query(Usuario).filter(Usuario.persona_id == persona.id).first()
                if usr:
                    logger.warning(f"[OTP_SIM_SWAP_PROTECT] Intento de registro pasajero con teléfono de conductor: {telefono}")
                    raise HTTPException(status_code=403, detail="ACCOUNT_COLLISION_REQUIRES_SUPPORT")

        # Generate OTP (Hardcoded for Dev +59100000000 -> 1234)
        if settings.environment == "development" and telefono == "+59100000000":
            codigo = "1234"
        else:
            import random
            codigo = str(random.randint(1000, 9999))
            
        logger.info(f"[DEV_OTP] Codigo para {telefono}: {codigo}")

        codigo_hash = hashlib.sha256(codigo.encode()).hexdigest()
        
        now = datetime.utcnow()
        new_challenge = OtpChallenge(
            telefono=telefono,
            codigo_hash=codigo_hash,
            intentos_fallidos=0,
            cooldown_until=now + timedelta(seconds=60),
            expires_at=now + timedelta(minutes=5),
            estado="PENDIENTE"
        )
        db.add(new_challenge)
        db.commit()
        db.refresh(new_challenge)
        
        return new_challenge

    @staticmethod
    def verify_otp(
        db: Session, 
        telefono_raw: str, 
        codigo: str,
        dispositivo_id: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None
    ) -> TokenPair:
        telefono = AuthService._normalize_phone(telefono_raw)
        
        challenge = db.query(OtpChallenge).filter(
            OtpChallenge.telefono == telefono,
            OtpChallenge.estado == "PENDIENTE"
        ).order_by(OtpChallenge.id.desc()).first()
        
        if not challenge:
            raise HTTPException(status_code=400, detail="No hay un código pendiente para este número.")
            
        if datetime.utcnow() > challenge.expires_at:
            challenge.estado = "EXPIRADO"
            db.commit()
            raise HTTPException(status_code=400, detail="El código ha expirado.")
            
        codigo_hash = hashlib.sha256(codigo.encode()).hexdigest()
        
        if challenge.codigo_hash != codigo_hash:
            challenge.intentos_fallidos += 1
            if challenge.intentos_fallidos >= 3:
                challenge.estado = "BLOQUEADO"
                db.commit()
                raise HTTPException(status_code=400, detail="Demasiados intentos fallidos. Solicite un nuevo código.")
            db.commit()
            raise HTTPException(status_code=400, detail="Código incorrecto.")
            
        # Success
        challenge.estado = "USADO"
        
        perfil = db.query(PerfilPasajero).filter(PerfilPasajero.telefono_normalizado == telefono).first()
        if perfil:
            user = perfil.usuario
        else:
            persona = db.query(Persona).filter(Persona.telefono == telefono).first()
            if not persona:
                ci_mock = f"PASS_{secrets.token_hex(4)}"
                persona = Persona(
                    ci=ci_mock, nombre="Pasajero", apellido="", zona="", telefono=telefono,
                    direccion="", sexo="NO_ESPECIFICADO", departamento="", nacionalidad="Boliviana",
                    fecha_nacimiento=date(1900, 1, 1), estado="ACTIVO"
                )
                db.add(persona)
                db.flush()
                
            user = db.query(Usuario).filter(Usuario.persona_id == persona.id).first()
            if not user:
                user = Usuario(email=None, password_hash=None, estado="ACTIVO", persona_id=persona.id)
                db.add(user)
                db.flush()
                
            perfil = PerfilPasajero(usuario_id=user.id, telefono_normalizado=telefono, estado_verificacion="COMPLETO")
            db.add(perfil)
        
        db.commit()
        db.refresh(user)
        
        return AuthService.create_token_pair_for_user(db, user, None, dispositivo_id, ip_address, user_agent)

    @staticmethod
    def create_token_for_user(user: Usuario, us: UsuarioSindicato | None) -> Token:
        tipo_final = _normalize_app_context(us.tipo if us else "PASAJERO")
        payload = {
            "iss": "bolmi-identity",
            "sub": str(user.id),
            "typ": tipo_final,
            "rid": int(us.rol_id) if us else None,
            "sid": int(us.sindicato_id) if us else None,
            "usid": int(us.id) if us else None,
            "username": user.username,
            "email": user.email,
            "jti": str(uuid4()),
            "kind": "access",
        }
        app_id = _expected_app_identifier(tipo_final)
        if app_id is not None:
            payload["app_id"] = app_id
        return Token(
            access_token=create_access_token(
                payload,
                expires_delta=timedelta(minutes=settings.access_token_expire_minutes),
            )
        )

    @staticmethod
    def create_token_pair_for_user(
        db: Session, 
        user: Usuario, 
        us: UsuarioSindicato | None,
        dispositivo_id: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        app_context: str = "PASAJERO",
        ut: UsuarioTerminal | None = None,
    ) -> TokenPair:
        refresh_jti = str(uuid4())
        access_jti = str(uuid4())

        expires_refresh_days = settings.refresh_token_expire_days
        sesion = Sesion(
            usuario_id=user.id,
            dispositivo_id=dispositivo_id,
            refresh_token_jti=refresh_jti,
            ip_address=ip_address,
            user_agent=user_agent,
            estado="ACTIVA",
            expires_at=datetime.utcnow() + timedelta(days=expires_refresh_days)
        )
        try:
            db.add(sesion)
            db.commit()
            db.refresh(sesion)
        except SQLAlchemyError:
            db.rollback()
            logger.exception(
                "Failed to persist session for user_id=%s app_context=%s device_id=%s",
                user.id,
                app_context,
                dispositivo_id,
            )
            raise

        tipo_final = _normalize_app_context(app_context)
        if us:
            tipo_final = _normalize_app_context(us.tipo)
        elif ut:
            tipo_final = "TERMINAL"

        expires_access = timedelta(minutes=settings.access_token_expire_minutes)
        role_id = int(us.rol_id) if us else None
        sindicato_id = int(us.sindicato_id) if us else None
        usuario_sindicato_id = int(us.id) if us else None
        terminal_role_id = int(ut.rol_id) if ut else None
        terminal_id = int(ut.terminal_id) if ut else None
        usuario_terminal_id = int(ut.id) if ut else None
        taquilla_id = int(ut.taquilla_id) if ut and ut.taquilla_id is not None else None
        terminal_role_name = None
        if ut:
            terminal_role = db.query(Rol).filter(Rol.id == ut.rol_id).first()
            terminal_role_name = terminal_role.rol if terminal_role else "TERMINAL"
        app_id = _expected_app_identifier(tipo_final)

        access_payload = {
            "iss": "bolmi-identity",
            "sub": str(user.id),
            "sid": str(sesion.id),
            "device_id": str(dispositivo_id) if dispositivo_id else None,
            "typ": tipo_final,
            "rid": role_id,
            "current_role_id": role_id,
            "rol_id": role_id,
            "sid_sindicato": sindicato_id,
            "current_sindicato_id": sindicato_id,
            "sindicato_id": sindicato_id,
            "usid": usuario_sindicato_id,
            "current_usuario_sindicato_id": usuario_sindicato_id,
            "usuario_sindicato_id": usuario_sindicato_id,
            "terminal_role_id": terminal_role_id,
            "terminal_id": terminal_id,
            "usuario_terminal_id": usuario_terminal_id,
            "taquilla_id": taquilla_id,
            "terminal_role": terminal_role_name,
            "username": user.username,
            "email": user.email,
            "jti": access_jti,
            "kind": "access",
        }
        if app_id is not None:
            access_payload["app_id"] = app_id

        access_token = create_access_token(access_payload, expires_delta=expires_access)

        refresh_payload = {
            "iss": "bolmi-identity",
            "sub": str(user.id),
            "sid": str(sesion.id),
            "usid": int(us.id) if us else 0,
            "utid": int(ut.id) if ut else 0,
            "device_id": str(dispositivo_id) if dispositivo_id else None,
            "typ": tipo_final,
            "jti": refresh_jti,
            "kind": "refresh",
        }
        refresh_token = create_refresh_token(refresh_payload)

        return TokenPair(access_token=access_token, refresh_token=refresh_token)

    @staticmethod
    def authenticate_staff(db: Session, credentials: LoginRequest, allowed_roles: list[str]) -> tuple[Usuario, UsuarioSindicato]:
        email_norm = credentials.email.strip().lower()
        user: Usuario | None = db.query(Usuario).filter(func.lower(Usuario.email) == email_norm).first()

        if not user or user.estado != "ACTIVO":
            raise HTTPException(status_code=401, detail="Credenciales inválidas")

        if not verify_password(credentials.password, user.password_hash):
            raise HTTPException(status_code=401, detail="Credenciales inválidas")

        row = (
            db.query(UsuarioSindicato, Rol)
            .join(Rol, Rol.id == UsuarioSindicato.rol_id)
            .filter(
                UsuarioSindicato.usuario_id == user.id,
                Rol.estado == "ACTIVO",
                Rol.rol.in_(allowed_roles),
            )
            .first()
        )

        if not row:
            raise HTTPException(status_code=403, detail="No autorizado para este login")

        us, _rol = row
        return user, us

    @staticmethod
    def authenticate_terminal_staff(
        db: Session,
        credentials: LoginRequest,
        allowed_roles: list[str],
    ) -> tuple[Usuario, UsuarioTerminal]:
        email_norm = credentials.email.strip().lower()
        user: Usuario | None = db.query(Usuario).filter(func.lower(Usuario.email) == email_norm).first()

        if not user or user.estado != "ACTIVO":
            raise HTTPException(status_code=401, detail="Credenciales inválidas")

        if not verify_password(credentials.password, user.password_hash):
            raise HTTPException(status_code=401, detail="Credenciales inválidas")

        row = (
            db.query(UsuarioTerminal, Rol)
            .join(Rol, Rol.id == UsuarioTerminal.rol_id)
            .filter(
                UsuarioTerminal.usuario_id == user.id,
                UsuarioTerminal.estado == "ACTIVO",
                Rol.estado == "ACTIVO",
                Rol.rol.in_(allowed_roles),
            )
            .first()
        )
        if not row:
            raise HTTPException(status_code=403, detail="No autorizado para este login")

        ut, _rol = row
        return user, ut

    @staticmethod
    def _resolve_client_phone(data: RegisterClientRequest | ClientFleetProfilePatchRequest) -> str | None:
        persona = getattr(data, "persona", None)
        if persona is not None and getattr(persona, "telefono", None):
            return str(persona.telefono).strip()
        telefono = str(getattr(data, "telefono", "") or "").strip()
        if not telefono:
            return None
        return AuthService._normalize_phone(telefono)

    @staticmethod
    def _raise_field_error(status_code: int, field: str, message: str) -> None:
        raise HTTPException(
            status_code=status_code,
            detail={
                "message": message,
                "field_errors": {field: message},
            },
        )

    @staticmethod
    def _has_client_fleet_profile_data(
        data: RegisterClientRequest | ClientFleetProfilePatchRequest,
    ) -> bool:
        profile_fields = (
            "buyer_segment",
            "documento_tipo",
            "documento_numero",
            "carnet_photo_base64",
            "carnet_photo_mime_type",
            "billing_display_name",
            "billing_tax_id",
            "billing_email",
        )
        return any(getattr(data, field, None) for field in profile_fields)

    @staticmethod
    def _upsert_client_fleet_profile(
        db: Session,
        user: Usuario,
        data: RegisterClientRequest | ClientFleetProfilePatchRequest,
    ) -> PerfilPasajeroFlota:
        profile = db.query(PerfilPasajeroFlota).filter(PerfilPasajeroFlota.usuario_id == user.id).first()
        if not profile:
            profile = PerfilPasajeroFlota(
                usuario_id=user.id,
                buyer_segment=str(getattr(data, "buyer_segment", None) or "FLOTA").strip().upper(),
            )
            db.add(profile)

        telefono_norm = AuthService._resolve_client_phone(data)
        if telefono_norm:
            profile.telefono_contacto = telefono_norm
        if getattr(data, "buyer_segment", None):
            profile.buyer_segment = str(data.buyer_segment).strip().upper()
        if getattr(data, "documento_tipo", None):
            profile.documento_tipo = str(data.documento_tipo).strip().upper()
        if getattr(data, "documento_numero", None):
            profile.documento_numero = str(data.documento_numero).strip()
        if getattr(data, "carnet_photo_base64", None):
            profile.carnet_photo_base64 = data.carnet_photo_base64
        if getattr(data, "carnet_photo_mime_type", None):
            profile.carnet_photo_mime_type = str(data.carnet_photo_mime_type).strip()
        if getattr(data, "billing_display_name", None):
            profile.billing_display_name = str(data.billing_display_name).strip()
        if getattr(data, "billing_tax_id", None):
            profile.billing_tax_id = str(data.billing_tax_id).strip()
        if getattr(data, "billing_email", None):
            profile.billing_email = str(data.billing_email).strip().lower()
        profile.updated_at = datetime.utcnow()
        db.flush()
        return profile

    @staticmethod
    def register_client(db: Session, data: RegisterClientRequest) -> Usuario:
        persona_data = data.persona
        if persona_data is None:
            AuthService._raise_field_error(
                422,
                "persona",
                "Datos personales incompletos para crear la cuenta.",
            )

        email_norm = data.email.strip().lower()
        user = db.query(Usuario).filter(func.lower(Usuario.email) == email_norm).first()
        telefono_norm = AuthService._resolve_client_phone(data)
        ci_norm = persona_data.ci.strip()

        if user:
            AuthService._raise_field_error(
                409,
                "email",
                "El email ya esta registrado.",
            )

        persona = db.query(Persona).filter(Persona.ci == ci_norm).first()
        if persona:
            linked_user = db.query(Usuario).filter(Usuario.persona_id == persona.id).first()
            if linked_user:
                AuthService._raise_field_error(
                    409,
                    "ci",
                    "El CI ya esta registrado. Contacte a soporte si necesita asociar otro perfil.",
                )
        if telefono_norm:
            existing_phone_profile = db.query(PerfilPasajero).filter(PerfilPasajero.telefono_normalizado == telefono_norm).first()
            if existing_phone_profile:
                AuthService._raise_field_error(
                    409,
                    "telefono",
                    "El telefono ya esta asociado a otro cliente.",
                )

        if not persona:
            persona = Persona(
                ci=ci_norm,
                nombre=persona_data.nombre,
                apellido=persona_data.apellido,
                zona=persona_data.zona,
                telefono=telefono_norm,
                direccion=persona_data.direccion,
                sexo=persona_data.sexo,
                departamento=persona_data.departamento,
                nacionalidad=persona_data.nacionalidad,
                fecha_nacimiento=persona_data.fecha_nacimiento,
                estado="ACTIVO",
            )
            db.add(persona)
            db.flush()
        user = Usuario(
            email=email_norm,
            password_hash=get_password_hash(data.password),
            fecha_registro=datetime.utcnow(),
            estado="ACTIVO",
            persona_id=persona.id,
        )
        db.add(user)
        db.flush()

        perfil = PerfilPasajero(
            usuario_id=user.id,
            telefono_normalizado=telefono_norm,
            estado_verificacion="DATOS_MANUALES"
        )
        db.add(perfil)

        if AuthService._has_client_fleet_profile_data(data):
            AuthService._upsert_client_fleet_profile(db, user, data)

        db.commit()
        db.refresh(user)
        return user

    @staticmethod
    def register_conductor_account(db: Session, data: RegisterConductorAccountRequest) -> Usuario:
        persona_data = data.persona
        email_norm = data.email.strip().lower()
        username_norm = data.username.strip() if data.username else None
        telefono_norm = AuthService._normalize_phone(persona_data.telefono)
        ci_norm = persona_data.ci.strip()

        if db.query(Usuario).filter(func.lower(Usuario.email) == email_norm).first():
            AuthService._raise_field_error(
                409,
                "email",
                "El email ya esta registrado.",
            )

        if username_norm and db.query(Usuario).filter(Usuario.username == username_norm).first():
            AuthService._raise_field_error(
                409,
                "username",
                "El username ya esta registrado.",
            )

        persona = db.query(Persona).filter(Persona.ci == ci_norm).first()
        if persona:
            linked_user = db.query(Usuario).filter(Usuario.persona_id == persona.id).first()
            if linked_user:
                AuthService._raise_field_error(
                    409,
                    "ci",
                    "El CI ya esta registrado. Contacte a soporte si necesita asociar la cuenta.",
                )

        if not persona:
            persona = Persona(
                ci=ci_norm,
                nombre=persona_data.nombre,
                apellido=persona_data.apellido,
                zona=persona_data.zona,
                telefono=telefono_norm,
                direccion=persona_data.direccion,
                sexo=persona_data.sexo,
                departamento=persona_data.departamento,
                nacionalidad=persona_data.nacionalidad,
                fecha_nacimiento=persona_data.fecha_nacimiento,
                estado="ACTIVO",
            )
            db.add(persona)
            db.flush()

        user = Usuario(
            username=username_norm,
            email=email_norm,
            password_hash=get_password_hash(data.password),
            fecha_registro=datetime.utcnow(),
            estado="PENDIENTE",
            persona_id=persona.id,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    @staticmethod
    def enable_conductor_account(
        db: Session,
        user_id: int,
        data: EnableConductorAccountRequest,
    ) -> tuple[Usuario, UsuarioSindicato]:
        rol = db.query(Rol).filter(Rol.id == data.rol_id, Rol.estado == "ACTIVO").first()
        if not rol:
            raise HTTPException(status_code=400, detail="Rol no encontrado o inactivo")

        sindicato = db.query(Sindicato).filter(Sindicato.id == data.sindicato_id).first()
        if not sindicato:
            raise HTTPException(status_code=400, detail="Sindicato no encontrado")

        user = db.query(Usuario).filter(Usuario.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")

        if user.perfil_pasajero:
            raise HTTPException(
                status_code=400,
                detail="La cuenta existe como pasajero. Use un proceso de soporte para asociar roles.",
            )

        us = db.query(UsuarioSindicato).filter(
            UsuarioSindicato.usuario_id == user.id,
            UsuarioSindicato.tipo == "CONDUCTOR",
        ).first()
        if us:
            us.rol_id = data.rol_id
            us.sindicato_id = data.sindicato_id
        else:
            us = UsuarioSindicato(
                tipo="CONDUCTOR",
                rol_id=data.rol_id,
                sindicato_id=data.sindicato_id,
                usuario_id=user.id,
            )
            db.add(us)

        user.estado = "ACTIVO"
        db.commit()
        db.refresh(user)
        db.refresh(us)
        return user, us

    @staticmethod
    def update_client_fleet_profile(
        db: Session,
        user: Usuario,
        payload: ClientFleetProfilePatchRequest,
    ) -> PerfilPasajeroFlota:
        telefono_norm = AuthService._resolve_client_phone(payload)
        if telefono_norm:
            existing_phone_profile = db.query(PerfilPasajero).filter(PerfilPasajero.telefono_normalizado == telefono_norm).first()
            if existing_phone_profile and existing_phone_profile.usuario_id != user.id:
                AuthService._raise_field_error(
                    409,
                    "telefono",
                    "El telefono ya esta asociado a otro cliente.",
                )
            if user.perfil_pasajero:
                user.perfil_pasajero.telefono_normalizado = telefono_norm
            if user.persona:
                user.persona.telefono = telefono_norm

        profile = AuthService._upsert_client_fleet_profile(db, user, payload)
        db.commit()
        db.refresh(profile)
        return profile

    @staticmethod
    def authenticate_client(db: Session, credentials: LoginRequest) -> Usuario:
        email_norm = credentials.email.strip().lower()
        user: Usuario | None = db.query(Usuario).filter(func.lower(Usuario.email) == email_norm).first()

        if not user or user.estado != "ACTIVO":
            raise HTTPException(status_code=401, detail="Credenciales inválidas")

        if not verify_password(credentials.password, user.password_hash):
            raise HTTPException(status_code=401, detail="Credenciales inválidas")

        if not user.perfil_pasajero:
            raise HTTPException(status_code=403, detail="El usuario no tiene rol de cliente.")

        return user

    @staticmethod
    def authenticate_conductor(db: Session, credentials: LoginRequest) -> tuple[Usuario, UsuarioSindicato]:
        email_norm = credentials.email.strip().lower()
        user: Usuario | None = db.query(Usuario).filter(func.lower(Usuario.email) == email_norm).first()

        if user is None or user.estado != "ACTIVO":
            raise HTTPException(status_code=401, detail="Credenciales inválidas")

        if not verify_password(credentials.password, user.password_hash):
            raise HTTPException(status_code=401, detail="Credenciales inválidas")

        us = db.query(UsuarioSindicato).filter(
            UsuarioSindicato.usuario_id == user.id,
            UsuarioSindicato.tipo == "CONDUCTOR",
        ).first()

        if not us:
            raise HTTPException(status_code=403, detail="El usuario no es conductor")

        rol = db.query(Rol).filter(Rol.id == us.rol_id, Rol.estado == "ACTIVO").first()
        if not rol:
            raise HTTPException(status_code=403, detail="Rol no encontrado o inactivo")

        return user, us

    @staticmethod
    def authenticate_conductor_account(db: Session, credentials: LoginRequest) -> tuple[Usuario, UsuarioSindicato | None]:
        email_norm = credentials.email.strip().lower()
        user: Usuario | None = db.query(Usuario).filter(func.lower(Usuario.email) == email_norm).first()

        if user is None or user.estado not in {"ACTIVO", "PENDIENTE", "PENDIENTE_HABILITACION"}:
            raise HTTPException(status_code=401, detail="Credenciales invalidas")

        if not user.password_hash or not verify_password(credentials.password, user.password_hash):
            raise HTTPException(status_code=401, detail="Credenciales invalidas")

        us = db.query(UsuarioSindicato).filter(
            UsuarioSindicato.usuario_id == user.id,
            UsuarioSindicato.tipo == "CONDUCTOR",
        ).first()

        if us and user.estado == "ACTIVO":
            rol = db.query(Rol).filter(Rol.id == us.rol_id, Rol.estado == "ACTIVO").first()
            if rol:
                return user, us

        if user.perfil_pasajero:
            raise HTTPException(
                status_code=403,
                detail="Esta cuenta existe como pasajero. Solicite habilitacion de conductor a su sindicato.",
            )

        terminal_link = db.query(UsuarioTerminal).filter(UsuarioTerminal.usuario_id == user.id).first()
        if terminal_link:
            raise HTTPException(status_code=403, detail="Esta cuenta no corresponde al acceso de conductor.")

        return user, None

    @staticmethod
    def register_device(
        db: Session,
        user: Usuario,
        payload: DeviceRegisterRequest,
        app_context: str | None = None,
    ) -> Dispositivo:
        resolved_app_identifier = _resolve_app_identifier(
            payload.app_identifier,
            app_context,
        )
        dispositivo = db.query(Dispositivo).filter(
            Dispositivo.installation_id == payload.installation_id,
            Dispositivo.estado == "ACTIVO"
        ).first()

        if dispositivo:
            dispositivo.app_identifier = resolved_app_identifier
            dispositivo.app_version = payload.app_version
            dispositivo.nivel_confianza = payload.nivel_confianza
            dispositivo.platform = payload.platform
            dispositivo.device_name = payload.device_name
            dispositivo.last_seen_at = datetime.utcnow()
            db.commit()
            return dispositivo

        match_stale = db.query(Dispositivo).filter(
            Dispositivo.usuario_id == user.id,
            Dispositivo.platform == payload.platform,
            Dispositivo.device_name == payload.device_name,
            Dispositivo.estado == "ACTIVO"
        ).order_by(Dispositivo.last_seen_at.desc()).first()
        
        if match_stale:
            match_stale.installation_id = payload.installation_id
            match_stale.app_identifier = resolved_app_identifier
            match_stale.app_version = payload.app_version
            match_stale.nivel_confianza = payload.nivel_confianza
            match_stale.platform = payload.platform
            match_stale.device_name = payload.device_name
            match_stale.last_seen_at = datetime.utcnow()
            db.commit()
            return match_stale

        activos = db.query(Dispositivo).filter(
            Dispositivo.usuario_id == user.id,
            Dispositivo.estado == "ACTIVO"
        ).all()

        if len(activos) >= 3:
            oldest = min(activos, key=lambda d: d.last_seen_at)
            oldest.estado = "RETIRADO"
            oldest.revocation_reason = "Límite de dispositivos excedido"
            db.commit()
            
        dispositivo = Dispositivo(
            usuario_id=user.id,
            installation_id=payload.installation_id,
            device_name=payload.device_name,
            platform=payload.platform,
            app_version=payload.app_version,
            nivel_confianza=payload.nivel_confianza,
            app_identifier=resolved_app_identifier,
            estado="ACTIVO"
        )
        db.add(dispositivo)
        db.commit()
        db.refresh(dispositivo)
        return dispositivo
        
    @staticmethod
    def register_credential(db: Session, dispositivo: Dispositivo, fingerprint: str, alg: str) -> CredencialDispositivo:
        viejas = db.query(CredencialDispositivo).filter(
            CredencialDispositivo.dispositivo_id == dispositivo.id,
            CredencialDispositivo.estado == "ACTIVA"
        ).all()
        
        for v in viejas:
            v.estado = "REVOCADA"
            v.revoked_at = datetime.utcnow()
            
        cred = CredencialDispositivo(
            dispositivo_id=dispositivo.id,
            public_key_fingerprint=fingerprint,
            algoritmo=alg,
            estado="ACTIVA"
        )
        db.add(cred)
        db.commit()
        db.refresh(cred)
        return cred

    @staticmethod
    def validate_session(db: Session, refresh_payload: dict) -> tuple[Usuario, UsuarioSindicato | None, UsuarioTerminal | None, Sesion]:
        jti = refresh_payload.get("jti")
        sid = refresh_payload.get("sid")
        user_id = refresh_payload.get("sub")
        us_id = refresh_payload.get("usid")
        ut_id = refresh_payload.get("utid")
        
        if not jti or not sid or not user_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token inválido")
            
        try:
            sesion = db.query(Sesion).filter(
                Sesion.refresh_token_jti == jti,
                Sesion.id == sid,
                Sesion.estado == "ACTIVA",
            ).first()
        except SQLAlchemyError:
            logger.exception(
                "Failed to query session store for refresh user_id=%s sid=%s",
                user_id,
                sid,
            )
            raise
        if not sesion:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sesión no encontrada")
            
        allowed_user_statuses = ["ACTIVO"]
        if _normalize_app_context(refresh_payload.get("typ")) == "CONDUCTOR_PENDIENTE":
            allowed_user_statuses.extend(["PENDIENTE", "PENDIENTE_HABILITACION"])
        user = db.query(Usuario).filter(
            Usuario.id == int(user_id),
            Usuario.estado.in_(allowed_user_statuses),
        ).first()
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuario no activo")
            
        us = None
        if us_id and int(us_id) > 0:
            us = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == int(us_id), UsuarioSindicato.usuario_id == user.id).first()
        ut = None
        if ut_id and int(ut_id) > 0:
            ut = db.query(UsuarioTerminal).filter(UsuarioTerminal.id == int(ut_id), UsuarioTerminal.usuario_id == user.id).first()
            
        sesion.last_refresh_at = datetime.utcnow()
        db.commit()
        return user, us, ut, sesion

    @staticmethod
    def create_enrollment_token(
        db: Session, 
        user: Usuario,
        device_id: str,
        public_key_fingerprint: str
    ) -> tuple[str, int]:
        ENROLLMENT_EXPIRE_MINUTES = 10
        jti = str(uuid4())
        nonce = secrets.token_urlsafe(32)
        expires_at = datetime.utcnow() + timedelta(minutes=ENROLLMENT_EXPIRE_MINUTES)
        
        enroll_req = EnrollmentRequest(
            token_jti=jti,
            nonce=nonce,
            usuario_id=user.id,
            dispositivo_id=device_id,
            public_key_fingerprint_expected=public_key_fingerprint,
            estado="PENDIENTE",
            expires_at=expires_at,
        )
        db.add(enroll_req)
        db.commit()
        db.refresh(enroll_req)
        
        payload = {
            "iss": "bolmi-identity",
            "sub": str(user.id),
            "device_id": str(device_id),
            "public_key_fingerprint": public_key_fingerprint,
            "nonce": nonce,
            "enrollment_request_id": str(enroll_req.id),
            "jti": jti,
            "kind": "enrollment",
        }
        token = create_access_token(payload, expires_delta=timedelta(minutes=ENROLLMENT_EXPIRE_MINUTES))
        return token, ENROLLMENT_EXPIRE_MINUTES * 60

    @staticmethod
    def delete_account(db: Session, user: Usuario) -> None:
        """
        Soft-delete + anonimización de cuenta en una sola transacción.

        Qué se hace:
          - usuario.deleted_at = NOW(), usuario.estado = "ELIMINADO"
          - email reemplazado por alias opaco (preserva unicidad de constraint)
          - Persona: nombre/apellido/ci/telefono/zona/direccion anonimizados
          - PerfilPasajero.telefono_normalizado anonimizado
          - PerfilPasajeroFlota: campos de billing/documento/foto borrados
          - Todas las Sesiones activas → REVOCADA (invalida refresh tokens)

        Qué NO se toca:
          - UsuarioSindicato (preserva historial de membresía)
          - Viajes, pagos, cash_sessions (auditoría bancaria)
          - Dispositivos y certificados (referenciados en registros de pago)

        Irreversible. No hay downgrade automatizado.
        """
        now = datetime.utcnow()
        uid = user.id

        # 1. Marcar usuario como eliminado
        user.deleted_at = now
        user.estado = "ELIMINADO"
        user.email = f"deleted-{uid}@bolmi.deleted"
        # Borrar password hash — la cuenta no debe poder reactivarse con
        # credenciales antiguas aunque alguien revierta deleted_at.
        user.password_hash = None

        # 2. Anonimizar Persona (PII cifrada en reposo)
        persona = db.query(Persona).filter(Persona.id == user.persona_id).first()
        if persona:
            persona.nombre = "Cuenta"
            persona.apellido = "Eliminada"
            # ci y telefono son FernetEncryptedType(unique=True en ciphertext).
            # El ciphertext Fernet es siempre único (IV aleatorio), así que
            # usar el persona.id como sufijo garantiza unicidad de plaintext
            # sin colisionar con filas de otros usuarios eliminados.
            persona.ci = f"DELETED-{persona.id}"
            persona.telefono = f"DELETED-{persona.id}"
            persona.zona = ""
            persona.direccion = ""
            # nombre/apellido/sexo/departamento/nacionalidad: solo retenemos
            # sexo, departamento, nacionalidad como datos estadísticos no-PII
            # (necesarios para reportes regulatorios del sindicato).

        # 3. Anonimizar PerfilPasajero
        perfil_pasajero = (
            db.query(PerfilPasajero)
            .filter(PerfilPasajero.usuario_id == uid)
            .first()
        )
        if perfil_pasajero:
            # telefono_normalizado tiene unique=True; usando uid (único) evita conflicto.
            perfil_pasajero.telefono_normalizado = f"deleted-{uid}"

        # 4. Anonimizar PerfilPasajeroFlota (datos de billing/documento/foto)
        perfil_flota = (
            db.query(PerfilPasajeroFlota)
            .filter(PerfilPasajeroFlota.usuario_id == uid)
            .first()
        )
        if perfil_flota:
            perfil_flota.billing_email = None
            perfil_flota.billing_display_name = None
            perfil_flota.billing_tax_id = None
            perfil_flota.documento_numero = None
            perfil_flota.carnet_photo_base64 = None
            perfil_flota.carnet_photo_mime_type = None
            perfil_flota.telefono_contacto = None

        # 5. Revocar todas las sesiones activas (invalida refresh tokens en vuelo)
        db.query(Sesion).filter(
            Sesion.usuario_id == uid,
            Sesion.estado == "ACTIVA",
        ).update(
            {
                "estado": "REVOCADA",
                "revoked_at": now,
                "revocation_reason": "account_deleted",
            },
            synchronize_session=False,
        )

        db.commit()
