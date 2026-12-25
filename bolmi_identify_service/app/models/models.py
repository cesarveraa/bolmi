import uuid

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from bolmi_commons.encryption import FernetEncryptedType

from app.core.db import Base

# SQLite only auto-increments INTEGER PKs (not BIGINT). Use this variant so
# tests against the SQLite in-memory DB work, while PostgreSQL still gets BIGINT.
PK_INT = BigInteger().with_variant(Integer, "sqlite")


class Persona(Base):
    __tablename__ = "persona"

    id = Column(PK_INT, primary_key=True, autoincrement=True)
    # ci and telefono are encrypted at rest with Fernet AES-128 (bolmi_commons.encryption).
    # Column width 255 gives comfortable headroom for the ciphertext token (~120-160 chars).
    ci = Column(FernetEncryptedType(255), nullable=False, unique=True)
    nombre = Column(String(50), nullable=False)
    apellido = Column(String(50), nullable=False)
    zona = Column(String(50), nullable=False)
    telefono = Column(FernetEncryptedType(255), nullable=False)
    direccion = Column(String(150), nullable=False)
    sexo = Column(String(20), nullable=False)
    departamento = Column(String(50), nullable=False)
    nacionalidad = Column(String(50), nullable=False)
    fecha_nacimiento = Column(Date, nullable=True)
    estado = Column(String(20), nullable=False, server_default="ACTIVO")

    usuarios = relationship("Usuario", back_populates="persona")


class Usuario(Base):
    __tablename__ = "usuario"

    id = Column(PK_INT, primary_key=True, autoincrement=True)
    username = Column(String(30), nullable=True)
    email = Column(String(150), nullable=True)
    password_hash = Column(String(255), nullable=True)
    fecha_registro = Column(DateTime, nullable=False, server_default=func.now())
    estado = Column(String(20), nullable=False, server_default="ACTIVO")
    # Soft-delete: NULL = cuenta activa, NOT NULL = eliminada (timestamp UTC).
    # La PII asociada queda anonimizada en la misma transacción del DELETE /auth/me.
    deleted_at = Column(DateTime, nullable=True)

    persona_id = Column(BigInteger, ForeignKey("persona.id", ondelete="RESTRICT"), nullable=False, index=True)

    __table_args__ = (
        Index("idx_usuario_email_unique", "email", unique=True, postgresql_where=text("email IS NOT NULL")),
        Index("idx_usuario_username_unique", "username", unique=True, postgresql_where=text("username IS NOT NULL")),
    )

    persona = relationship("Persona", back_populates="usuarios")
    sindicatos = relationship("UsuarioSindicato", back_populates="usuario")
    dispositivos = relationship("Dispositivo", back_populates="usuario")
    perfil_pasajero = relationship("PerfilPasajero", back_populates="usuario", uselist=False, cascade="all, delete-orphan")
    perfil_pasajero_flota = relationship(
        "PerfilPasajeroFlota",
        back_populates="usuario",
        uselist=False,
        cascade="all, delete-orphan",
    )


class Rol(Base):
    __tablename__ = "rol"

    id = Column(PK_INT, primary_key=True, autoincrement=True)
    rol = Column(String(20), nullable=False, unique=True)
    descripcion = Column(String(500), nullable=False)
    estado = Column(String(20), nullable=False, server_default="ACTIVO")

    usuarios_sindicato = relationship("UsuarioSindicato", back_populates="rol")


class Sindicato(Base):
    __tablename__ = "sindicato"

    id = Column(PK_INT, primary_key=True, autoincrement=True)
    nombre = Column(String(50), nullable=False)
    fecha_creacion = Column(Date, nullable=False)
    presidente = Column(String(50), nullable=False)
    vicepresidente = Column(String(50), nullable=False)
    direccion = Column(String(200), nullable=False)
    telefono = Column(String(20), nullable=False)
    telefono2 = Column(String(20), nullable=False)
    afiliacion = Column(String(500), nullable=False)

    usuarios_sindicato = relationship("UsuarioSindicato", back_populates="sindicato")


class UsuarioSindicato(Base):
    __tablename__ = "usuario_sindicato"

    id = Column(PK_INT, primary_key=True, autoincrement=True)
    tipo = Column(String(20), nullable=True, server_default="CONDUCTOR", index=True)

    rol_id = Column(BigInteger, ForeignKey("rol.id", ondelete="RESTRICT"), nullable=False, index=True)
    sindicato_id = Column(BigInteger, ForeignKey("sindicato.id", ondelete="RESTRICT"), nullable=False, index=True)
    usuario_id = Column(BigInteger, ForeignKey("usuario.id", ondelete="RESTRICT"), nullable=False, index=True)

    usuario = relationship("Usuario", back_populates="sindicatos")
    rol = relationship("Rol", back_populates="usuarios_sindicato")
    sindicato = relationship("Sindicato", back_populates="usuarios_sindicato")


# Stub tables owned by terminal_service — declared so FK references resolve in metadata.
Table("terminal", Base.metadata, Column("id", PK_INT, primary_key=True), extend_existing=True)
Table("taquilla", Base.metadata, Column("id", PK_INT, primary_key=True), extend_existing=True)


class UsuarioTerminal(Base):
    """Read-only stub — table owned and migrated by bolmi_terminal_service."""
    __tablename__ = "usuario_terminal"

    id = Column(PK_INT, primary_key=True, autoincrement=True)
    usuario_id = Column(BigInteger, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True)
    terminal_id = Column(BigInteger, ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True)
    rol_id = Column(BigInteger, ForeignKey("rol.id", ondelete="RESTRICT"), nullable=False, index=True)
    taquilla_id = Column(BigInteger, ForeignKey("taquilla.id", ondelete="RESTRICT"), nullable=True)
    estado = Column(String(20), nullable=False, server_default="ACTIVO")
    created_at = Column(DateTime, server_default=func.now())


class PerfilPasajero(Base):
    __tablename__ = "perfil_pasajero"

    id = Column(PK_INT, primary_key=True, autoincrement=True)
    usuario_id = Column(BigInteger, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, unique=True)
    telefono_normalizado = Column(String(20), nullable=False, unique=True, index=True)
    estado_verificacion = Column(String(50), nullable=True, server_default="COMPLETO")
    preferencias_json = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    usuario = relationship("Usuario", back_populates="perfil_pasajero")


class PerfilPasajeroFlota(Base):
    __tablename__ = "perfil_pasajero_flota"

    id = Column(PK_INT, primary_key=True, autoincrement=True)
    usuario_id = Column(BigInteger, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    buyer_segment = Column(String(30), nullable=False, server_default="FLOTA")
    telefono_contacto = Column(String(20), nullable=True)
    documento_tipo = Column(String(20), nullable=True)
    documento_numero = Column(String(30), nullable=True)
    carnet_photo_base64 = Column(Text, nullable=True)
    carnet_photo_mime_type = Column(String(80), nullable=True)
    billing_display_name = Column(String(160), nullable=True)
    billing_tax_id = Column(String(50), nullable=True)
    billing_email = Column(String(150), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    usuario = relationship("Usuario", back_populates="perfil_pasajero_flota")


class OtpChallenge(Base):
    __tablename__ = "otp_challenge"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # telefono stored plain-text — it's a lookup key; encrypting breaks index queries.
    telefono = Column(String(30), nullable=False, index=True)
    codigo_hash = Column(String(255), nullable=False)
    intentos_fallidos = Column(Integer, nullable=False, server_default="0")
    cooldown_until = Column(DateTime, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    estado = Column(String(20), nullable=False, server_default="PENDIENTE")

    __table_args__ = (
        CheckConstraint("estado IN ('PENDIENTE', 'USADO', 'EXPIRADO', 'BLOQUEADO')", name="chk_otp_estado"),
        Index("idx_otp_challenge_telefono_estado", "telefono", "estado",
              postgresql_where=text("estado = 'PENDIENTE'")),
    )


class Dispositivo(Base):
    __tablename__ = "dispositivo"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    usuario_id = Column(BigInteger, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True)
    installation_id = Column(String(150), unique=True, nullable=False, index=True)
    device_name = Column(String(100), nullable=True)
    platform = Column(String(50), nullable=False)
    app_version = Column(String(20), nullable=True)
    app_identifier = Column(String(50), nullable=False, server_default="app.bolmi.conductor", index=True)
    nivel_confianza = Column(String(20), nullable=True, server_default="ALTA")
    estado = Column(String(20), nullable=True, server_default="ACTIVO")
    created_at = Column(DateTime, server_default=func.now())
    last_seen_at = Column(DateTime, server_default=func.now())
    revoked_at = Column(DateTime, nullable=True)
    revocation_reason = Column(String(200), nullable=True)

    __table_args__ = (
        CheckConstraint("nivel_confianza IN ('ALTA', 'BAJA')", name="chk_dispositivo_nivel"),
        CheckConstraint("estado IN ('ACTIVO', 'REVOCADO', 'RETIRADO')", name="chk_dispositivo_estado"),
        Index("idx_dispositivo_installation_app", "installation_id", "app_identifier", unique=True),
        Index("idx_dispositivo_usuario_id_estado", "usuario_id", "estado"),
    )

    usuario = relationship("Usuario", back_populates="dispositivos")
    credenciales = relationship("CredencialDispositivo", back_populates="dispositivo", cascade="all, delete-orphan")
    sesiones = relationship("Sesion", back_populates="dispositivo", cascade="all, delete-orphan")


class CredencialDispositivo(Base):
    __tablename__ = "credencial_dispositivo"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dispositivo_id = Column(UUID(as_uuid=True), ForeignKey("dispositivo.id", ondelete="CASCADE"), nullable=False, index=True)
    public_key_fingerprint = Column(String(150), unique=True, nullable=False)
    algoritmo = Column(String(20), nullable=False)
    estado = Column(String(20), nullable=True, server_default="ACTIVA")
    revoked_at = Column(DateTime, nullable=True)
    revocation_reason = Column(String(200), nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        CheckConstraint("estado IN ('ACTIVA', 'REVOCADA')", name="chk_cred_estado"),
        Index("idx_credencial_unica_activa", "dispositivo_id", unique=True, postgresql_where=text("estado = 'ACTIVA'")),
    )

    dispositivo = relationship("Dispositivo", back_populates="credenciales")
    certificados = relationship("CertificadoDispositivo", back_populates="credencial")


class Sesion(Base):
    __tablename__ = "sesion"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    usuario_id = Column(BigInteger, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False)
    dispositivo_id = Column(UUID(as_uuid=True), ForeignKey("dispositivo.id", ondelete="SET NULL"), nullable=True)
    refresh_token_jti = Column(String(255), unique=True, nullable=False, index=True)
    token_version_snapshot = Column(Integer, nullable=True, server_default="1")
    ip_address = Column(String(50), nullable=True)
    user_agent = Column(String(255), nullable=True)
    estado = Column(String(20), nullable=True, server_default="ACTIVA")
    expires_at = Column(DateTime, nullable=False)
    last_refresh_at = Column(DateTime, server_default=func.now())
    access_token_last_issued_at = Column(DateTime, server_default=func.now())
    revoked_at = Column(DateTime, nullable=True)
    revocation_reason = Column(String(200), nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        CheckConstraint("estado IN ('ACTIVA', 'CERRADA', 'REVOCADA')", name="chk_sesion_estado"),
        Index("idx_sesion_usuario_id_estado", "usuario_id", "estado"),
    )

    dispositivo = relationship("Dispositivo", back_populates="sesiones")


class EnrollmentRequest(Base):
    __tablename__ = "enrollment_request"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    token_jti = Column(String(255), unique=True, nullable=False, index=True)
    nonce = Column(String(255), unique=True, nullable=False, index=True)
    usuario_id = Column(BigInteger, ForeignKey("usuario.id", ondelete="RESTRICT"), nullable=False)
    dispositivo_id = Column(UUID(as_uuid=True), ForeignKey("dispositivo.id", ondelete="RESTRICT"), nullable=False)
    credencial_dispositivo_id = Column(UUID(as_uuid=True), ForeignKey("credencial_dispositivo.id", ondelete="RESTRICT"), nullable=True)
    public_key_fingerprint_expected = Column(String(150), nullable=False)
    estado = Column(String(30), nullable=True, server_default="PENDIENTE")
    expires_at = Column(DateTime, nullable=False)
    requested_at = Column(DateTime, server_default=func.now())
    authorized_at = Column(DateTime, nullable=True)
    consumed_at = Column(DateTime, nullable=True)
    revocation_reason = Column(String(200), nullable=True)
    certificado_dispositivo_id = Column(UUID(as_uuid=True), ForeignKey("certificado_dispositivo.id", ondelete="SET NULL"), nullable=True)

    __table_args__ = (
        CheckConstraint("estado IN ('PENDIENTE', 'AUTORIZADO', 'CONSUMIDO', 'REVOCADO', 'EXPIRADO')", name="chk_enroll_estado"),
        Index("idx_enroll_disp_estado", "dispositivo_id", "estado"),
    )


class CertificadoDispositivo(Base):
    __tablename__ = "certificado_dispositivo"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dispositivo_id = Column(UUID(as_uuid=True), ForeignKey("dispositivo.id", ondelete="RESTRICT"), nullable=False)
    credencial_dispositivo_id = Column(UUID(as_uuid=True), ForeignKey("credencial_dispositivo.id", ondelete="RESTRICT"), nullable=False)
    enrollment_request_id = Column(UUID(as_uuid=True), ForeignKey("enrollment_request.id", ondelete="RESTRICT"), nullable=True)

    serial_number = Column(String(100), unique=True, nullable=False, index=True)
    thumbprint = Column(String(150), unique=True, nullable=False, index=True)
    public_key_fingerprint = Column(String(150), nullable=False)

    subject_dn = Column(String(255), nullable=False)
    issuer_dn = Column(String(255), nullable=False)
    signature_algorithm = Column(String(50), nullable=True)

    not_before = Column(DateTime, nullable=False)
    not_after = Column(DateTime, nullable=False)
    estado = Column(String(20), nullable=True, server_default="ACTIVO")
    revoked_at = Column(DateTime, nullable=True)
    revocation_reason = Column(String(200), nullable=True)
    certificate_pem = Column(Text, nullable=False)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        CheckConstraint("estado IN ('ACTIVO', 'REVOCADO', 'EXPIRADO')", name="chk_cert_estado"),
        Index("idx_cert_unico_activo", "credencial_dispositivo_id", unique=True, postgresql_where=text("estado = 'ACTIVO'")),
        Index("idx_cert_cred_estado", "credencial_dispositivo_id", "estado"),
    )

    credencial = relationship("CredencialDispositivo", back_populates="certificados")
