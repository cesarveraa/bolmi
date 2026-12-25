# app/models/models.py
from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Index,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship, synonym

from app.core.db import Base


class Rol(Base):
    __tablename__ = "rol"

    id = Column(BigInteger, primary_key=True)
    rol = Column(String(20), unique=True, nullable=False)
    descripcion = Column(Text)
    estado = Column(String(20), default="ACTIVO")


class Usuario(Base):
    __tablename__ = "usuario"

    id = Column(BigInteger, primary_key=True)
    username = Column(String(30), unique=True)
    email = Column(String(150), unique=True)
    estado = Column(String(20), default="ACTIVO")

    # inversa
    usuarios_sindicato = relationship("UsuarioSindicato", back_populates="usuario")


class Sindicato(Base):
    __tablename__ = "sindicato"

    id = Column(BigInteger, primary_key=True)
    nombre = Column(String(80), nullable=True)
    estado = Column(String(20), default="ACTIVO")

    # inversa
    usuarios_sindicato = relationship("UsuarioSindicato", back_populates="sindicato")


class UsuarioSindicato(Base):
    __tablename__ = "usuario_sindicato"

    id = Column(BigInteger, primary_key=True)
    tipo = Column(String(20), default="CONDUCTOR")  # CONDUCTOR | ADMIN_SINDICATO | PRESIDENTE (u otros)
    rol_id = Column(BigInteger, ForeignKey("rol.id"), nullable=False)
    sindicato_id = Column(BigInteger, ForeignKey("sindicato.id"), nullable=False)
    usuario_id = Column(BigInteger, ForeignKey("usuario.id"), nullable=False)

    rol = relationship("Rol")
    sindicato = relationship("Sindicato", back_populates="usuarios_sindicato")
    usuario = relationship("Usuario", back_populates="usuarios_sindicato")

    # inversas
    vehiculos = relationship("Vehiculo", back_populates="usuario_sindicato")
    viajes = relationship("Viaje", back_populates="usuario_sindicato")

    # (Opcional) permite que "UsuarioConductor" sea una subclase sin tabla aparte
    __mapper_args__ = {
        "polymorphic_on": tipo,
        "polymorphic_identity": "BASE",
    }


# (Compatibilidad con el antiguo "models/viaje.py" SIN crear tabla nueva)
class UsuarioConductor(UsuarioSindicato):
    __mapper_args__ = {"polymorphic_identity": "CONDUCTOR"}


class Ruta(Base):
    __tablename__ = "ruta"

    id = Column(BigInteger, primary_key=True)
    nombre = Column(String(50))
    estado = Column(String(50), default="ACTIVO")

    # inversa
    viajes = relationship("Viaje", back_populates="ruta")


class Vehiculo(Base):
    __tablename__ = "vehiculo"

    id = Column(BigInteger, primary_key=True)
    matricula = Column(String(15), unique=True)
    estado = Column(String(20), default="ACTIVO")
    usuario_sindicato_id = Column(BigInteger, ForeignKey("usuario_sindicato.id"), nullable=False)

    usuario_sindicato = relationship("UsuarioSindicato", back_populates="vehiculos")
    viajes = relationship("Viaje", back_populates="vehiculo")

    __table_args__ = (
        Index("ix_vehiculo_usuario_sindicato_id", "usuario_sindicato_id"),
    )


class RutaVivo(Base):
    __tablename__ = "ruta_vivo"

    id = Column(BigInteger, primary_key=True)
    fecha = Column(DateTime)
    estado = Column(String(20), default="ACTIVO")
    hora_inicio = Column(DateTime)
    hora_final = Column(DateTime)

    # Recorrido real (lista de puntos)
    recorrido = relationship(
        "RecorridoReal",
        back_populates="ruta_vivo",
        order_by="RecorridoReal.orden",
        cascade="all, delete-orphan",
    )

    # Viaje asociado (1 a 1)
    viaje = relationship(
        "Viaje",
        back_populates="ruta_vivo",
        uselist=False,
    )


class Localizacion(Base):
    __tablename__ = "localizacion"

    id = Column(BigInteger, primary_key=True)
    direccion = Column(String(200))
    latitud = Column(Numeric(9, 6))
    longitud = Column(Numeric(9, 6))
    hora = Column(DateTime)
    estado = Column(String(20), default="ACTIVO")

    # Relación inversa (1 a 1) con RecorridoReal
    recorrido_real = relationship(
        "RecorridoReal",
        back_populates="localizacion",
        uselist=False,
    )


class Viaje(Base):
    __tablename__ = "viaje"

    id = Column(BigInteger, primary_key=True)
    pagado = Column(String(20), default="NO")
    fecha = Column(Date)
    hora_inicio = Column(DateTime)
    hora_fin = Column(DateTime)
    estado = Column(String(20), default="ACTIVO")

    usuario_sindicato_id = Column(BigInteger, ForeignKey("usuario_sindicato.id"), nullable=False)
    ruta_id = Column(BigInteger, ForeignKey("ruta.id"), nullable=False)
    ruta_vivo_id = Column(BigInteger, ForeignKey("ruta_vivo.id"), nullable=False)
    vehiculo_id = Column(BigInteger, ForeignKey("vehiculo.id"), nullable=False)

    # Relaciones
    usuario_sindicato = relationship("UsuarioSindicato", back_populates="viajes")
    ruta = relationship("Ruta", back_populates="viajes")
    vehiculo = relationship("Vehiculo", back_populates="viajes")
    ruta_vivo = relationship("RutaVivo", back_populates="viaje")

    # Alias de compatibilidad (si en algún código viejo aparece "usuario_conductor_id")
    # NO crea columna nueva; apunta al mismo atributo.
    usuario_conductor_id = synonym("usuario_sindicato_id")

    __table_args__ = (
        Index("ix_viaje_usuario_sindicato_id", "usuario_sindicato_id"),
        Index("ix_viaje_ruta_id", "ruta_id"),
        Index("ix_viaje_ruta_vivo_id", "ruta_vivo_id"),
        Index("ix_viaje_vehiculo_id", "vehiculo_id"),
        Index("ix_viaje_estado", "estado"),
    )


class RecorridoReal(Base):
    __tablename__ = "recorrido_real"

    id = Column(BigInteger, primary_key=True)
    orden = Column(Integer)
    localizacion_id = Column(BigInteger, ForeignKey("localizacion.id"), nullable=False)
    ruta_vivo_id = Column(BigInteger, ForeignKey("ruta_vivo.id"), nullable=False)

    localizacion = relationship("Localizacion", back_populates="recorrido_real")
    ruta_vivo = relationship("RutaVivo", back_populates="recorrido")

    __table_args__ = (
        Index("ix_recorrido_real_ruta_vivo_id", "ruta_vivo_id"),
        Index("ix_recorrido_real_localizacion_id", "localizacion_id"),
        UniqueConstraint("ruta_vivo_id", "orden", name="uq_recorrido_real_ruta_vivo_orden"),
    )
