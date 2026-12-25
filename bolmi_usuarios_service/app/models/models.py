from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from bolmi_commons.encryption import FernetEncryptedType

from app.core.db import Base

# SQLite only auto-increments INTEGER PKs (not BIGINT). Use this variant so
# tests against the SQLite in-memory DB work, while PostgreSQL still gets BIGINT.
PK_INT = BigInteger().with_variant(Integer, "sqlite")


class Persona(Base):
    __tablename__ = "persona"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    # ci and telefono are encrypted at rest — see bolmi_commons.encryption.FernetEncryptedType.
    ci: Mapped[str | None] = mapped_column(FernetEncryptedType(255), unique=True, nullable=True)
    nombre: Mapped[str | None] = mapped_column(String(50), nullable=True)
    apellido: Mapped[str | None] = mapped_column(String(50), nullable=True)
    zona: Mapped[str | None] = mapped_column(String(50), nullable=True)
    telefono: Mapped[str | None] = mapped_column(FernetEncryptedType(255), nullable=True)
    direccion: Mapped[str | None] = mapped_column(String(150), nullable=True)
    sexo: Mapped[str | None] = mapped_column(String(20), nullable=True)
    departamento: Mapped[str | None] = mapped_column(String(50), nullable=True)
    nacionalidad: Mapped[str | None] = mapped_column(String(50), nullable=True)
    fecha_nacimiento: Mapped[date | None] = mapped_column(Date, nullable=True)
    estado: Mapped[str | None] = mapped_column(String(20), nullable=True, server_default="ACTIVO")

    usuarios: Mapped[list["Usuario"]] = relationship(back_populates="persona")


class Rol(Base):
    __tablename__ = "rol"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    rol: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)
    descripcion: Mapped[str | None] = mapped_column(Text, nullable=True)
    estado: Mapped[str | None] = mapped_column(String(20), nullable=True, server_default="ACTIVO")

    usuario_sindicatos: Mapped[list["UsuarioSindicato"]] = relationship(back_populates="rol")


class Sindicato(Base):
    __tablename__ = "sindicato"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    nombre: Mapped[str | None] = mapped_column(String(50), nullable=True)
    fecha_creacion: Mapped[date | None] = mapped_column(Date, nullable=True)
    presidente: Mapped[str | None] = mapped_column(String(50), nullable=True)
    vicepresidente: Mapped[str | None] = mapped_column(String(50), nullable=True)
    direccion: Mapped[str | None] = mapped_column(String(200), nullable=True)
    telefono: Mapped[str | None] = mapped_column(String(20), nullable=True)
    telefono2: Mapped[str | None] = mapped_column(String(20), nullable=True)
    afiliacion: Mapped[str | None] = mapped_column(Text, nullable=True)

    usuario_sindicatos: Mapped[list["UsuarioSindicato"]] = relationship(back_populates="sindicato")


class Usuario(Base):
    __tablename__ = "usuario"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    username: Mapped[str | None] = mapped_column(String(30), unique=True, nullable=True)
    email: Mapped[str | None] = mapped_column(String(150), unique=True, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    fecha_registro: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, server_default=func.now())
    estado: Mapped[str | None] = mapped_column(String(20), nullable=True, server_default="ACTIVO")

    persona_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("persona.id", ondelete="RESTRICT"), nullable=False)

    persona: Mapped[Persona] = relationship(back_populates="usuarios")
    usuario_sindicatos: Mapped[list["UsuarioSindicato"]] = relationship(back_populates="usuario")


class UsuarioSindicato(Base):
    __tablename__ = "usuario_sindicato"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    tipo: Mapped[str | None] = mapped_column(String(20), nullable=True, server_default="CONDUCTOR")

    rol_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("rol.id", ondelete="RESTRICT"), nullable=False)
    sindicato_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sindicato.id", ondelete="RESTRICT"), nullable=False)
    usuario_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("usuario.id", ondelete="RESTRICT"), nullable=False)

    rol: Mapped[Rol] = relationship(back_populates="usuario_sindicatos")
    sindicato: Mapped[Sindicato] = relationship(back_populates="usuario_sindicatos")
    usuario: Mapped[Usuario] = relationship(back_populates="usuario_sindicatos")
