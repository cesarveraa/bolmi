from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    func,
)

from app.core.db import Base


# ── Stub models (read-only, owned by bolmi_identify_service) ──────────────────

class Rol(Base):
    __tablename__ = "rol"

    id = Column(BigInteger, primary_key=True)
    rol = Column(String(20), nullable=False, unique=True)
    descripcion = Column(String(500), nullable=True)
    estado = Column(String(20), server_default="ACTIVO")


class Usuario(Base):
    __tablename__ = "usuario"

    id = Column(BigInteger, primary_key=True)
    username = Column(String(30), unique=True)
    email = Column(String(150), unique=True)
    estado = Column(String(20), server_default="ACTIVO")


class UsuarioSindicato(Base):
    __tablename__ = "usuario_sindicato"

    id = Column(BigInteger, primary_key=True)
    tipo = Column(String(20), server_default="CONDUCTOR")
    rol_id = Column(BigInteger, ForeignKey("rol.id"), nullable=False)
    sindicato_id = Column(BigInteger, nullable=False)
    usuario_id = Column(BigInteger, ForeignKey("usuario.id"), nullable=False)


# ── Owned by bolmi_viajes_service — read-only stub ────────────────────────────

class ViajeIncidencia(Base):
    __tablename__ = "viaje_incidencia"

    id = Column(BigInteger, primary_key=True)
    viaje_id = Column(BigInteger, index=True, nullable=False)
    usuario_sindicato_id = Column(BigInteger, index=True, nullable=False)
    vehiculo_id = Column(BigInteger, nullable=True)
    ruta_id = Column(BigInteger, nullable=True)
    tipo = Column(String(40), nullable=False, index=True)
    subtipo = Column(String(40), nullable=True)
    detalle = Column(String(500), nullable=True)
    direccion = Column(String(200), nullable=True)
    latitud = Column(Numeric(9, 6), nullable=True)
    longitud = Column(Numeric(9, 6), nullable=True)
    reportado_en = Column(DateTime, nullable=False, server_default=func.now(), index=True)
    estado = Column(String(20), nullable=False, server_default="REPORTADO", index=True)
    origen = Column(String(30), nullable=False, server_default="CONDUCTOR_APP")
