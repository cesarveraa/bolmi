from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

# SQLite only auto-increments INTEGER PKs (not BIGINT). Use this variant so
# tests against the SQLite in-memory DB work, while PostgreSQL still gets BIGINT.
PK_INT = BigInteger().with_variant(Integer, "sqlite")


class Persona(Base):
    __tablename__ = "persona"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True)
    ci: Mapped[str | None] = mapped_column(String(255))
    nombre: Mapped[str | None] = mapped_column(String(50))
    apellido: Mapped[str | None] = mapped_column(String(50))
    zona: Mapped[str | None] = mapped_column(String(50))
    telefono: Mapped[str | None] = mapped_column(String(255))
    direccion: Mapped[str | None] = mapped_column(String(150))
    sexo: Mapped[str | None] = mapped_column(String(20))
    departamento: Mapped[str | None] = mapped_column(String(50))
    nacionalidad: Mapped[str | None] = mapped_column(String(50))
    fecha_nacimiento: Mapped[date | None] = mapped_column(Date)
    estado: Mapped[str | None] = mapped_column(String(20), server_default="ACTIVO")


class Rol(Base):
    __tablename__ = "rol"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True)
    rol: Mapped[str] = mapped_column(String(20), unique=True)
    descripcion: Mapped[str | None] = mapped_column(String(500))
    estado: Mapped[str | None] = mapped_column(String(20), server_default="ACTIVO")


class Sindicato(Base):
    __tablename__ = "sindicato"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True)
    nombre: Mapped[str | None] = mapped_column(String(50))
    fecha_creacion: Mapped[date | None] = mapped_column(Date)
    presidente: Mapped[str | None] = mapped_column(String(50))
    vicepresidente: Mapped[str | None] = mapped_column(String(50))
    direccion: Mapped[str | None] = mapped_column(String(200))
    telefono: Mapped[str | None] = mapped_column(String(20))
    telefono2: Mapped[str | None] = mapped_column(String(20))
    afiliacion: Mapped[str | None] = mapped_column(String(500))


class Usuario(Base):
    __tablename__ = "usuario"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True)
    username: Mapped[str] = mapped_column(String(30), unique=True)
    email: Mapped[str] = mapped_column(String(150), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    fecha_registro: Mapped[datetime | None] = mapped_column(DateTime, server_default=func.now())
    estado: Mapped[str | None] = mapped_column(String(20), server_default="ACTIVO")

    persona_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("persona.id"))

    persona = relationship("Persona", lazy="joined")


class UsuarioSindicato(Base):
    __tablename__ = "usuario_sindicato"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True)
    tipo: Mapped[str | None] = mapped_column(String(20), server_default="CONDUCTOR")

    rol_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("rol.id"))
    sindicato_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sindicato.id"))
    usuario_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("usuario.id"))

    rol = relationship("Rol", lazy="joined")
    sindicato = relationship("Sindicato", lazy="joined")
    usuario = relationship("Usuario", lazy="joined")
