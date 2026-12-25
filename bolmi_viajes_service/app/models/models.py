from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.core.db import Base


PK_TYPE = BigInteger().with_variant(Integer, "sqlite")


class Rol(Base):
    __tablename__ = "rol"

    id = Column(PK_TYPE, primary_key=True)
    rol = Column(String(20), unique=True, nullable=False)
    descripcion = Column(Text)
    estado = Column(String(20), default="ACTIVO")


class Usuario(Base):
    __tablename__ = "usuario"

    id = Column(PK_TYPE, primary_key=True)
    username = Column(String(30), unique=True)
    email = Column(String(150), unique=True)
    estado = Column(String(20), default="ACTIVO")


class Sindicato(Base):
    __tablename__ = "sindicato"

    id = Column(PK_TYPE, primary_key=True)
    nombre = Column(String(80), nullable=True)
    estado = Column(String(20), default="ACTIVO")


class UsuarioSindicato(Base):
    __tablename__ = "usuario_sindicato"

    id = Column(PK_TYPE, primary_key=True)
    tipo = Column(String(20), default="CONDUCTOR")
    rol_id = Column(BigInteger, ForeignKey("rol.id"), nullable=False)
    sindicato_id = Column(BigInteger, ForeignKey("sindicato.id"), nullable=False)
    usuario_id = Column(BigInteger, ForeignKey("usuario.id"), nullable=False)

    rol = relationship("Rol")
    sindicato = relationship("Sindicato")
    usuario = relationship("Usuario")


class Ruta(Base):
    __tablename__ = "ruta"

    id = Column(PK_TYPE, primary_key=True)
    nombre = Column(String(50))
    estado = Column(String(50), default="ACTIVO")


class Vehiculo(Base):
    __tablename__ = "vehiculo"

    id = Column(PK_TYPE, primary_key=True)
    matricula = Column(String(15), unique=True)
    estado = Column(String(20), default="ACTIVO")
    usuario_sindicato_id = Column(BigInteger, ForeignKey("usuario_sindicato.id"), nullable=False)

    usuario_sindicato = relationship("UsuarioSindicato")


class RutaVivo(Base):
    __tablename__ = "ruta_vivo"

    id = Column(PK_TYPE, primary_key=True)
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

    id = Column(PK_TYPE, primary_key=True)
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

    id = Column(PK_TYPE, primary_key=True)
    pagado = Column(String(20), default="NO")
    fecha = Column(Date)
    hora_inicio = Column(DateTime)
    hora_fin = Column(DateTime)
    estado = Column(String(20), default="ACTIVO")

    usuario_sindicato_id = Column(BigInteger, ForeignKey("usuario_sindicato.id"), nullable=False)
    ruta_id = Column(BigInteger, ForeignKey("ruta.id"), nullable=False)
    ruta_vivo_id = Column(BigInteger, ForeignKey("ruta_vivo.id"), nullable=False)
    vehiculo_id = Column(BigInteger, ForeignKey("vehiculo.id"), nullable=False)

    usuario_sindicato = relationship("UsuarioSindicato")
    ruta = relationship("Ruta")
    vehiculo = relationship("Vehiculo")

    # back_populates para 1-1 con RutaVivo
    ruta_vivo = relationship("RutaVivo", back_populates="viaje")
    incidencias = relationship(
        "ViajeIncidencia",
        back_populates="viaje",
        cascade="all, delete-orphan",
        order_by="ViajeIncidencia.reportado_en.desc()",
    )


class RecorridoReal(Base):
    __tablename__ = "recorrido_real"

    id = Column(PK_TYPE, primary_key=True)
    orden = Column(Integer)
    localizacion_id = Column(BigInteger, ForeignKey("localizacion.id"), nullable=False)
    ruta_vivo_id = Column(BigInteger, ForeignKey("ruta_vivo.id"), nullable=False)

    localizacion = relationship("Localizacion", back_populates="recorrido_real")
    ruta_vivo = relationship("RutaVivo", back_populates="recorrido")


class ViajeIncidencia(Base):
    __tablename__ = "viaje_incidencia"

    id = Column(PK_TYPE, primary_key=True)
    viaje_id = Column(BigInteger, ForeignKey("viaje.id"), nullable=False)
    usuario_sindicato_id = Column(
        BigInteger,
        ForeignKey("usuario_sindicato.id"),
        nullable=False,
    )
    vehiculo_id = Column(BigInteger, ForeignKey("vehiculo.id"), nullable=True)
    ruta_id = Column(BigInteger, ForeignKey("ruta.id"), nullable=True)
    tipo = Column(String(40), nullable=False)
    subtipo = Column(String(40), nullable=True)
    detalle = Column(String(500), nullable=True)
    direccion = Column(String(200), nullable=True)
    latitud = Column(Numeric(9, 6), nullable=True)
    longitud = Column(Numeric(9, 6), nullable=True)
    reportado_en = Column(DateTime, nullable=False)
    estado = Column(String(20), default="REPORTADO")
    origen = Column(String(30), default="CONDUCTOR_APP")

    viaje = relationship("Viaje", back_populates="incidencias")
    usuario_sindicato = relationship("UsuarioSindicato")
    vehiculo = relationship("Vehiculo")
    ruta = relationship("Ruta")

    __table_args__ = (
        Index("ix_viaje_incidencia_viaje_id", "viaje_id"),
        Index("ix_viaje_incidencia_usuario_sindicato_id", "usuario_sindicato_id"),
        Index("ix_viaje_incidencia_estado", "estado"),
        Index("ix_viaje_incidencia_tipo", "tipo"),
        Index("ix_viaje_incidencia_reportado_en", "reportado_en"),
    )


# ---------------------------------------------------------------------------
# Trazo planeado de ruta — modelos READ-ONLY que viven en el servicio
# bolmi_rutas_service. Aquí se declaran para poder consultarlos vía SQLAlchemy
# (la DB es compartida en Cloud SQL), pero NUNCA se crean/modifican desde
# este servicio. La detección de desvíos (HU-026) los necesita para comparar
# el RecorridoReal vs el RecorridoPlaneado.
# ---------------------------------------------------------------------------

class Esquinas(Base):
    __tablename__ = "esquinas"
    __table_args__ = {"extend_existing": True}

    id = Column(PK_TYPE, primary_key=True)
    direccion = Column(String(200))
    nombre = Column(String(50))
    latitud = Column(Numeric(9, 6))
    longitud = Column(Numeric(9, 6))
    estado = Column(String(20))


class RecorridoPlaneado(Base):
    __tablename__ = "recorrido_planeado"
    __table_args__ = {"extend_existing": True}

    id = Column(PK_TYPE, primary_key=True)
    orden = Column(Integer)
    direccion = Column(String(50))
    esquinas_id = Column(BigInteger, ForeignKey("esquinas.id"))
    ruta_id = Column(BigInteger, ForeignKey("ruta.id"))

    esquina = relationship("Esquinas", lazy="joined")


# ---------------------------------------------------------------------------
# HU-026 — Alertas de desvío de ruta. Tabla nueva del propio servicio.
# Se auto-crea en el lifespan (mismo patrón que viaje_incidencia).
# Migración manual disponible en docs/operations/desvio-alerta-migration.md.
# ---------------------------------------------------------------------------

class DesvioAlerta(Base):
    __tablename__ = "desvio_alerta"

    id = Column(PK_TYPE, primary_key=True)
    viaje_id = Column(BigInteger, ForeignKey("viaje.id"), nullable=False)
    ruta_vivo_id = Column(BigInteger, ForeignKey("ruta_vivo.id"), nullable=False)
    ruta_id = Column(BigInteger, ForeignKey("ruta.id"), nullable=False)
    usuario_sindicato_id = Column(
        BigInteger,
        ForeignKey("usuario_sindicato.id"),
        nullable=False,
    )
    vehiculo_id = Column(BigInteger, ForeignKey("vehiculo.id"), nullable=True)
    # Localización donde se detectó el desvío (punto fuera del trazo).
    latitud = Column(Numeric(9, 6), nullable=True)
    longitud = Column(Numeric(9, 6), nullable=True)
    direccion = Column(String(200), nullable=True)
    # Distancia (en metros) del punto al recorrido planeado más cercano.
    distancia_metros = Column(Numeric(10, 2), nullable=True)
    # Umbral con el que se evaluó este desvío (para auditar histórico).
    umbral_metros = Column(Numeric(10, 2), nullable=True)
    # Estado del manejo de la alerta.
    estado = Column(String(20), default="ABIERTA")  # ABIERTA / RECONOCIDA / RESUELTA
    detectado_en = Column(DateTime, nullable=False)
    reconocido_en = Column(DateTime, nullable=True)
    reconocido_por = Column(BigInteger, ForeignKey("usuario_sindicato.id"), nullable=True)
    nota = Column(String(500), nullable=True)

    viaje = relationship("Viaje")
    ruta_vivo = relationship("RutaVivo")
    ruta = relationship("Ruta")
    vehiculo = relationship("Vehiculo")

    __table_args__ = (
        Index("ix_desvio_alerta_viaje_id", "viaje_id"),
        Index("ix_desvio_alerta_estado", "estado"),
        Index("ix_desvio_alerta_detectado_en", "detectado_en"),
        Index("ix_desvio_alerta_ruta_vivo_id", "ruta_vivo_id"),
    )


# ---------------------------------------------------------------------------
# HU-025 — Avisos operativos del dashboard a conductores.
# Tabla nueva del propio servicio. Mismo patrón que viaje_incidencia /
# desvio_alerta: se auto-crea en el lifespan; migración manual disponible en
# docs/operations/aviso-operativo-migration.md.
# ---------------------------------------------------------------------------

class AvisoOperativo(Base):
    __tablename__ = "aviso_operativo"

    id = Column(PK_TYPE, primary_key=True)
    sindicato_id = Column(BigInteger, ForeignKey("sindicato.id"), nullable=False)
    autor_usuario_sindicato_id = Column(
        BigInteger,
        ForeignKey("usuario_sindicato.id"),
        nullable=False,
    )
    # Alcance del aviso: SINDICATO (todo el sindicato), RUTA (todos los
    # conductores asignados a una ruta), CONDUCTOR (un conductor específico).
    scope = Column(String(20), nullable=False)
    # FKs opcionales según el scope:
    target_ruta_id = Column(BigInteger, ForeignKey("ruta.id"), nullable=True)
    target_usuario_sindicato_id = Column(
        BigInteger,
        ForeignKey("usuario_sindicato.id"),
        nullable=True,
    )
    titulo = Column(String(120), nullable=False)
    mensaje = Column(String(1000), nullable=False)
    prioridad = Column(String(20), default="NORMAL")  # NORMAL / ALTA / URGENTE
    estado = Column(String(20), default="ACTIVO")  # ACTIVO / ARCHIVADO
    creado_en = Column(DateTime, nullable=False)
    expira_en = Column(DateTime, nullable=True)

    sindicato = relationship("Sindicato")
    target_ruta = relationship("Ruta")

    __table_args__ = (
        Index("ix_aviso_operativo_sindicato_id", "sindicato_id"),
        Index("ix_aviso_operativo_scope", "scope"),
        Index("ix_aviso_operativo_creado_en", "creado_en"),
        Index("ix_aviso_operativo_target_ruta_id", "target_ruta_id"),
        Index("ix_aviso_operativo_target_usid", "target_usuario_sindicato_id"),
    )


class AvisoOperativoLectura(Base):
    """Tracking simple de lectura por conductor (read-receipts)."""
    __tablename__ = "aviso_operativo_lectura"

    id = Column(PK_TYPE, primary_key=True)
    aviso_id = Column(BigInteger, ForeignKey("aviso_operativo.id"), nullable=False)
    usuario_sindicato_id = Column(
        BigInteger,
        ForeignKey("usuario_sindicato.id"),
        nullable=False,
    )
    leido_en = Column(DateTime, nullable=False)

    __table_args__ = (
        Index("ix_aviso_lectura_aviso_id", "aviso_id"),
        Index("ix_aviso_lectura_usid", "usuario_sindicato_id"),
    )


# ---------------------------------------------------------------------------
# HU-007 — Registro de actividad del conductor.
# El inicio/fin de turno equivale al ciclo del viaje (start/finish). Esta
# tabla persiste los EVENTOS de actividad durante el viaje (incidente,
# parada prolongada, cambio de ruta autorizado). Se mantiene separada de
# viaje_incidencia para no contaminar el catálogo de auxilio gremial.
# Se auto-crea en el lifespan; migración en docs/operations/.
# ---------------------------------------------------------------------------

class ViajeActividad(Base):
    __tablename__ = "viaje_actividad"

    id = Column(PK_TYPE, primary_key=True)
    viaje_id = Column(BigInteger, ForeignKey("viaje.id"), nullable=False)
    # ruta_id, usuario_sindicato_id y vehiculo_id se derivan SIEMPRE del
    # viaje en el servidor — nunca se confían del cliente.
    ruta_id = Column(BigInteger, ForeignKey("ruta.id"), nullable=False)
    usuario_sindicato_id = Column(
        BigInteger, ForeignKey("usuario_sindicato.id"), nullable=False,
    )
    vehiculo_id = Column(BigInteger, ForeignKey("vehiculo.id"), nullable=True)
    # INICIO_TURNO / FIN_TURNO / INCIDENTE / PARADA_PROLONGADA /
    # CAMBIO_RUTA_AUTORIZADO / OTRO
    tipo = Column(String(40), nullable=False)
    subtipo = Column(String(40), nullable=True)
    descripcion = Column(String(500), nullable=True)
    latitud = Column(Numeric(9, 6), nullable=True)
    longitud = Column(Numeric(9, 6), nullable=True)
    direccion = Column(String(200), nullable=True)
    registrado_en = Column(DateTime, nullable=False)
    origen = Column(String(30), default="APP_CONDUCTOR")
    estado = Column(String(20), default="REGISTRADO")

    viaje = relationship("Viaje")
    ruta = relationship("Ruta")
    vehiculo = relationship("Vehiculo")

    __table_args__ = (
        Index("ix_viaje_actividad_viaje_id", "viaje_id"),
        Index("ix_viaje_actividad_tipo", "tipo"),
        Index("ix_viaje_actividad_registrado_en", "registrado_en"),
        Index("ix_viaje_actividad_usuario_sindicato_id", "usuario_sindicato_id"),
    )


# ---------------------------------------------------------------------------
# HU-014 — Reportes y sugerencias del pasajero.
# El pasajero (usuario) envía quejas / sugerencias / incidentes. El
# usuario_id se deriva SIEMPRE del JWT, nunca del cuerpo del request.
# Se auto-crea en el lifespan; migración en docs/operations/.
# ---------------------------------------------------------------------------

class ReporteSugerencia(Base):
    __tablename__ = "reporte_sugerencia"

    id = Column(PK_TYPE, primary_key=True)
    usuario_id = Column(BigInteger, ForeignKey("usuario.id"), nullable=False)
    # QUEJA / SUGERENCIA / INCIDENTE / OTRO
    tipo = Column(String(20), nullable=False)
    descripcion = Column(String(1000), nullable=False)
    # Asociaciones opcionales — el pasajero puede o no especificarlas.
    ruta_id = Column(BigInteger, ForeignKey("ruta.id"), nullable=True)
    vehiculo_id = Column(BigInteger, ForeignKey("vehiculo.id"), nullable=True)
    viaje_id = Column(BigInteger, ForeignKey("viaje.id"), nullable=True)
    fecha_evento = Column(Date, nullable=True)
    latitud = Column(Numeric(9, 6), nullable=True)
    longitud = Column(Numeric(9, 6), nullable=True)
    # NUEVO / EN_REVISION / RESUELTO
    estado = Column(String(20), default="NUEVO")
    creado_en = Column(DateTime, nullable=False)
    actualizado_en = Column(DateTime, nullable=True)

    ruta = relationship("Ruta")

    __table_args__ = (
        Index("ix_reporte_sugerencia_usuario_id", "usuario_id"),
        Index("ix_reporte_sugerencia_tipo", "tipo"),
        Index("ix_reporte_sugerencia_estado", "estado"),
        Index("ix_reporte_sugerencia_creado_en", "creado_en"),
    )
