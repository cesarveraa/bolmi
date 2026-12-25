from __future__ import annotations

from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, BigInteger, String, func

# BIGINT identity in Postgres; INTEGER autoincrement in SQLite (for tests)
from sqlalchemy.orm import relationship

from app.core.db import Base

PK_INT = BigInteger().with_variant(Integer, "sqlite")


class Persona(Base):
    __tablename__ = "persona"

    id = Column(PK_INT, primary_key=True, index=True)
    ci = Column(String(20), unique=True, nullable=True)
    nombre = Column(String(50), nullable=True)
    apellido = Column(String(50), nullable=True)
    zona = Column(String(50), nullable=True)
    telefono = Column(String(20), nullable=True)
    direccion = Column(String(150), nullable=True)
    sexo = Column(String(20), nullable=True)
    departamento = Column(String(50), nullable=True)
    nacionalidad = Column(String(50), nullable=True)
    fecha_nacimiento = Column(Date, nullable=True)
    estado = Column(String(20), nullable=True, default="ACTIVO")


class Rol(Base):
    __tablename__ = "rol"

    id = Column(PK_INT, primary_key=True, index=True)
    rol = Column(String(20), unique=True, nullable=True)
    descripcion = Column(String(500), nullable=True)
    estado = Column(String(20), nullable=True, default="ACTIVO")


class Sindicato(Base):
    __tablename__ = "sindicato"

    id = Column(PK_INT, primary_key=True, index=True)
    nombre = Column(String(50), nullable=True)
    fecha_creacion = Column(Date, nullable=True)
    presidente = Column(String(50), nullable=True)
    vicepresidente = Column(String(50), nullable=True)
    direccion = Column(String(200), nullable=True)
    telefono = Column(String(20), nullable=True)
    telefono2 = Column(String(20), nullable=True)
    afiliacion = Column(String(500), nullable=True)


class Usuario(Base):
    __tablename__ = "usuario"

    id = Column(PK_INT, primary_key=True, index=True)
    username = Column(String(30), unique=True, nullable=True)
    email = Column(String(150), unique=True, nullable=True)
    password_hash = Column(String(255), nullable=True)
    fecha_registro = Column(DateTime(timezone=False), server_default=func.now())
    estado = Column(String(20), nullable=True, default="ACTIVO")

    persona_id = Column(BigInteger, ForeignKey("persona.id"), nullable=False)


class UsuarioSindicato(Base):
    __tablename__ = "usuario_sindicato"

    id = Column(PK_INT, primary_key=True, index=True)
    tipo = Column(String(20), nullable=True, default="CONDUCTOR")

    rol_id = Column(BigInteger, ForeignKey("rol.id"), nullable=False)
    sindicato_id = Column(BigInteger, ForeignKey("sindicato.id"), nullable=False)
    usuario_id = Column(BigInteger, ForeignKey("usuario.id"), nullable=False)


# =========================
# Vehículos
# =========================


class Especificaciones(Base):
    __tablename__ = "especificaciones"

    id = Column(PK_INT, primary_key=True, index=True)
    marca = Column(String(50), nullable=True)
    modelo = Column(String(50), nullable=True)
    tipo_combustible = Column(String(50), nullable=True)
    anio = Column(String(10), nullable=True)
    estado = Column(String(20), nullable=True, default="ACTIVO")


class Vehiculo(Base):
    __tablename__ = "vehiculo"

    id = Column(PK_INT, primary_key=True, index=True)
    fecha = Column(DateTime(timezone=False), server_default=func.now())

    matricula = Column(String(15), unique=True, nullable=False)
    departamento = Column(String(50), nullable=True)
    kilometraje = Column(Integer, nullable=True)
    estado = Column(String(20), nullable=True, default="ACTIVO")

    especificaciones_id = Column(BigInteger, ForeignKey("especificaciones.id"), nullable=False)
    usuario_sindicato_id = Column(BigInteger, ForeignKey("usuario_sindicato.id"), nullable=False)

    especificaciones = relationship("Especificaciones")


class Permisos(Base):
    __tablename__ = "permisos"

    id = Column(PK_INT, primary_key=True, index=True)
    nombre = Column(String(50), nullable=True)
    descripcion = Column(String(500), nullable=True)
    emision = Column(Date, nullable=True)
    vencimiento = Column(Date, nullable=True)
    estado = Column(String(20), nullable=True, default="ACTIVO")


class PermisoVehiculo(Base):
    __tablename__ = "permiso_vehiculo"

    id = Column(PK_INT, primary_key=True, index=True)

    vehiculo_id = Column(BigInteger, ForeignKey("vehiculo.id"), nullable=False)
    permisos_id = Column(BigInteger, ForeignKey("permisos.id"), nullable=False)

    vehiculo = relationship("Vehiculo")
    permiso = relationship("Permisos")
