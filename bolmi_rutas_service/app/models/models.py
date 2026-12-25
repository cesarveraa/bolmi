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
    func,
)
from sqlalchemy.orm import relationship

from app.core.db import Base


# ── Stub models (read-only, owned by bolmi_identify_service) ──────────────────

class Rol(Base):
    __tablename__ = "rol"

    id = Column(BigInteger, primary_key=True)
    rol = Column(String(20), nullable=False, unique=True)
    descripcion = Column(String(500))
    estado = Column(String(20), server_default="ACTIVO")


class Usuario(Base):
    __tablename__ = "usuario"

    id = Column(BigInteger, primary_key=True)
    username = Column(String(30), unique=True)
    email = Column(String(150), unique=True)
    estado = Column(String(20), server_default="ACTIVO")


class Sindicato(Base):
    __tablename__ = "sindicato"

    id = Column(BigInteger, primary_key=True)
    nombre = Column(String(50))
    estado = Column(String(20), server_default="ACTIVO")


class UsuarioSindicato(Base):
    __tablename__ = "usuario_sindicato"

    id = Column(BigInteger, primary_key=True)
    tipo = Column(String(20), server_default="CONDUCTOR")
    rol_id = Column(BigInteger, ForeignKey("rol.id"), nullable=False)
    sindicato_id = Column(BigInteger, ForeignKey("sindicato.id"), nullable=False)
    usuario_id = Column(BigInteger, ForeignKey("usuario.id"), nullable=False)


# ── Owned models (bolmi_rutas_service) ────────────────────────────────────────

class Ruta(Base):
    __tablename__ = "ruta"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    nombre = Column(String(50), nullable=False)
    distancia = Column(String(50), nullable=False)
    macrodistrito = Column(String(200), nullable=False)
    distrito = Column(String(50), nullable=False)
    inicio_direccion = Column(String(200), nullable=False)
    final_direccion = Column(String(200), nullable=False)
    fecha_registro = Column(Date, nullable=False)
    estado = Column(String(50), nullable=False)

    hora_inicio_aprox = Column(String(5), nullable=True)
    hora_fin_aprox = Column(String(5), nullable=True)
    frecuencia_minutos = Column(Integer, nullable=True)
    dias_operacion = Column(String(100), nullable=True)
    horario_descripcion = Column(String(200), nullable=True)

    recorridos_planeados = relationship(
        "RecorridoPlaneado",
        back_populates="ruta",
        order_by="RecorridoPlaneado.orden",
        lazy="selectin",
    )


class Esquinas(Base):
    __tablename__ = "esquinas"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    direccion = Column(String(200), nullable=False)
    nombre = Column(String(50), nullable=False)
    latitud = Column(Numeric(9, 6), nullable=False)
    longitud = Column(Numeric(9, 6), nullable=False)
    estado = Column(String(20), nullable=False)

    recorridos_planeados = relationship(
        "RecorridoPlaneado",
        back_populates="esquina",
        lazy="selectin",
    )


class RecorridoPlaneado(Base):
    __tablename__ = "recorrido_planeado"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    orden = Column(Integer, nullable=False)
    direccion = Column(String(50), nullable=False)
    esquinas_id = Column(BigInteger, ForeignKey("esquinas.id", ondelete="RESTRICT"), nullable=False)
    ruta_id = Column(BigInteger, ForeignKey("ruta.id", ondelete="RESTRICT"), nullable=False)

    ruta = relationship("Ruta", back_populates="recorridos_planeados")
    esquina = relationship("Esquinas", back_populates="recorridos_planeados")
