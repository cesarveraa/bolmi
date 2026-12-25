"""001 initial schema viajes_service

Revision ID: 001_initial
Revises:
Create Date: 2026-05-27 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "001_viajes"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    if "ruta_vivo" not in existing:
        op.create_table(
            "ruta_vivo",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("fecha", sa.DateTime(), nullable=True),
            sa.Column("estado", sa.String(20), nullable=True, server_default="ACTIVO"),
            sa.Column("hora_inicio", sa.DateTime(), nullable=True),
            sa.Column("hora_final", sa.DateTime(), nullable=True),
        )

    if "localizacion" not in existing:
        op.create_table(
            "localizacion",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("direccion", sa.String(200), nullable=True),
            sa.Column("latitud", sa.Numeric(9, 6), nullable=True),
            sa.Column("longitud", sa.Numeric(9, 6), nullable=True),
            sa.Column("hora", sa.DateTime(), nullable=True),
            sa.Column("estado", sa.String(20), nullable=True, server_default="ACTIVO"),
        )

    if "viaje" not in existing:
        op.create_table(
            "viaje",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("pagado", sa.String(20), nullable=True, server_default="NO"),
            sa.Column("fecha", sa.Date(), nullable=True),
            sa.Column("hora_inicio", sa.DateTime(), nullable=True),
            sa.Column("hora_fin", sa.DateTime(), nullable=True),
            sa.Column("estado", sa.String(20), nullable=True, server_default="ACTIVO"),
            sa.Column("usuario_sindicato_id", sa.BigInteger(), sa.ForeignKey("usuario_sindicato.id"), nullable=False),
            sa.Column("ruta_id", sa.BigInteger(), sa.ForeignKey("ruta.id"), nullable=False),
            sa.Column("ruta_vivo_id", sa.BigInteger(), sa.ForeignKey("ruta_vivo.id"), nullable=False),
            sa.Column("vehiculo_id", sa.BigInteger(), sa.ForeignKey("vehiculo.id"), nullable=False),
        )
        op.create_index("idx_viaje_ruta_id", "viaje", ["ruta_id"])
        op.create_index("idx_viaje_usuario_sindicato_id_estado", "viaje", ["usuario_sindicato_id", "estado"])
        op.create_index("idx_viaje_ruta_vivo_id", "viaje", ["ruta_vivo_id"])

    if "recorrido_real" not in existing:
        op.create_table(
            "recorrido_real",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("orden", sa.Integer(), nullable=True),
            sa.Column("localizacion_id", sa.BigInteger(), sa.ForeignKey("localizacion.id"), nullable=False),
            sa.Column("ruta_vivo_id", sa.BigInteger(), sa.ForeignKey("ruta_vivo.id"), nullable=False),
        )
        op.create_index("idx_recorrido_real_ruta_vivo_id", "recorrido_real", ["ruta_vivo_id"])

    if "viaje_incidencia" not in existing:
        op.create_table(
            "viaje_incidencia",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("viaje_id", sa.BigInteger(), sa.ForeignKey("viaje.id"), nullable=False),
            sa.Column("usuario_sindicato_id", sa.BigInteger(), sa.ForeignKey("usuario_sindicato.id"), nullable=False),
            sa.Column("vehiculo_id", sa.BigInteger(), sa.ForeignKey("vehiculo.id"), nullable=True),
            sa.Column("ruta_id", sa.BigInteger(), sa.ForeignKey("ruta.id"), nullable=True),
            sa.Column("tipo", sa.String(40), nullable=False),
            sa.Column("subtipo", sa.String(40), nullable=True),
            sa.Column("detalle", sa.String(500), nullable=True),
            sa.Column("direccion", sa.String(200), nullable=True),
            sa.Column("latitud", sa.Numeric(9, 6), nullable=True),
            sa.Column("longitud", sa.Numeric(9, 6), nullable=True),
            sa.Column("reportado_en", sa.DateTime(), nullable=False),
            sa.Column("estado", sa.String(20), nullable=True, server_default="REPORTADO"),
            sa.Column("origen", sa.String(30), nullable=True, server_default="CONDUCTOR_APP"),
        )
        op.create_index("ix_viaje_incidencia_viaje_id", "viaje_incidencia", ["viaje_id"])
        op.create_index("ix_viaje_incidencia_usuario_sindicato_id", "viaje_incidencia", ["usuario_sindicato_id"])
        op.create_index("ix_viaje_incidencia_estado", "viaje_incidencia", ["estado"])
        op.create_index("ix_viaje_incidencia_tipo", "viaje_incidencia", ["tipo"])
        op.create_index("ix_viaje_incidencia_reportado_en", "viaje_incidencia", ["reportado_en"])

    if "desvio_alerta" not in existing:
        op.create_table(
            "desvio_alerta",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("viaje_id", sa.BigInteger(), sa.ForeignKey("viaje.id"), nullable=False),
            sa.Column("ruta_vivo_id", sa.BigInteger(), sa.ForeignKey("ruta_vivo.id"), nullable=False),
            sa.Column("ruta_id", sa.BigInteger(), sa.ForeignKey("ruta.id"), nullable=False),
            sa.Column("usuario_sindicato_id", sa.BigInteger(), sa.ForeignKey("usuario_sindicato.id"), nullable=False),
            sa.Column("vehiculo_id", sa.BigInteger(), sa.ForeignKey("vehiculo.id"), nullable=True),
            sa.Column("latitud", sa.Numeric(9, 6), nullable=True),
            sa.Column("longitud", sa.Numeric(9, 6), nullable=True),
            sa.Column("direccion", sa.String(200), nullable=True),
            sa.Column("distancia_metros", sa.Numeric(10, 2), nullable=True),
            sa.Column("umbral_metros", sa.Numeric(10, 2), nullable=True),
            sa.Column("estado", sa.String(20), nullable=True, server_default="ABIERTA"),
            sa.Column("detectado_en", sa.DateTime(), nullable=False),
            sa.Column("reconocido_en", sa.DateTime(), nullable=True),
            sa.Column("reconocido_por", sa.BigInteger(), sa.ForeignKey("usuario_sindicato.id"), nullable=True),
            sa.Column("nota", sa.String(500), nullable=True),
        )
        op.create_index("ix_desvio_alerta_viaje_id", "desvio_alerta", ["viaje_id"])
        op.create_index("ix_desvio_alerta_estado", "desvio_alerta", ["estado"])
        op.create_index("ix_desvio_alerta_detectado_en", "desvio_alerta", ["detectado_en"])
        op.create_index("ix_desvio_alerta_ruta_vivo_id", "desvio_alerta", ["ruta_vivo_id"])

    if "aviso_operativo" not in existing:
        op.create_table(
            "aviso_operativo",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("sindicato_id", sa.BigInteger(), sa.ForeignKey("sindicato.id"), nullable=False),
            sa.Column("autor_usuario_sindicato_id", sa.BigInteger(), sa.ForeignKey("usuario_sindicato.id"), nullable=False),
            sa.Column("scope", sa.String(20), nullable=False),
            sa.Column("target_ruta_id", sa.BigInteger(), sa.ForeignKey("ruta.id"), nullable=True),
            sa.Column("target_usuario_sindicato_id", sa.BigInteger(), sa.ForeignKey("usuario_sindicato.id"), nullable=True),
            sa.Column("titulo", sa.String(120), nullable=False),
            sa.Column("mensaje", sa.String(1000), nullable=False),
            sa.Column("prioridad", sa.String(20), nullable=True, server_default="NORMAL"),
            sa.Column("estado", sa.String(20), nullable=True, server_default="ACTIVO"),
            sa.Column("creado_en", sa.DateTime(), nullable=False),
            sa.Column("expira_en", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_aviso_operativo_sindicato_id", "aviso_operativo", ["sindicato_id"])
        op.create_index("ix_aviso_operativo_scope", "aviso_operativo", ["scope"])
        op.create_index("ix_aviso_operativo_creado_en", "aviso_operativo", ["creado_en"])
        op.create_index("ix_aviso_operativo_target_ruta_id", "aviso_operativo", ["target_ruta_id"])
        op.create_index("ix_aviso_operativo_target_usid", "aviso_operativo", ["target_usuario_sindicato_id"])

    if "aviso_operativo_lectura" not in existing:
        op.create_table(
            "aviso_operativo_lectura",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("aviso_id", sa.BigInteger(), sa.ForeignKey("aviso_operativo.id"), nullable=False),
            sa.Column("usuario_sindicato_id", sa.BigInteger(), sa.ForeignKey("usuario_sindicato.id"), nullable=False),
            sa.Column("leido_en", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_aviso_lectura_aviso_id", "aviso_operativo_lectura", ["aviso_id"])
        op.create_index("ix_aviso_lectura_usid", "aviso_operativo_lectura", ["usuario_sindicato_id"])

    if "viaje_actividad" not in existing:
        op.create_table(
            "viaje_actividad",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("viaje_id", sa.BigInteger(), sa.ForeignKey("viaje.id"), nullable=False),
            sa.Column("ruta_id", sa.BigInteger(), sa.ForeignKey("ruta.id"), nullable=False),
            sa.Column("usuario_sindicato_id", sa.BigInteger(), sa.ForeignKey("usuario_sindicato.id"), nullable=False),
            sa.Column("vehiculo_id", sa.BigInteger(), sa.ForeignKey("vehiculo.id"), nullable=True),
            sa.Column("tipo", sa.String(40), nullable=False),
            sa.Column("subtipo", sa.String(40), nullable=True),
            sa.Column("descripcion", sa.String(500), nullable=True),
            sa.Column("latitud", sa.Numeric(9, 6), nullable=True),
            sa.Column("longitud", sa.Numeric(9, 6), nullable=True),
            sa.Column("direccion", sa.String(200), nullable=True),
            sa.Column("registrado_en", sa.DateTime(), nullable=False),
            sa.Column("origen", sa.String(30), nullable=True, server_default="APP_CONDUCTOR"),
            sa.Column("estado", sa.String(20), nullable=True, server_default="REGISTRADO"),
        )
        op.create_index("ix_viaje_actividad_viaje_id", "viaje_actividad", ["viaje_id"])
        op.create_index("ix_viaje_actividad_tipo", "viaje_actividad", ["tipo"])
        op.create_index("ix_viaje_actividad_registrado_en", "viaje_actividad", ["registrado_en"])
        op.create_index("ix_viaje_actividad_usuario_sindicato_id", "viaje_actividad", ["usuario_sindicato_id"])

    if "reporte_sugerencia" not in existing:
        op.create_table(
            "reporte_sugerencia",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("usuario_id", sa.BigInteger(), sa.ForeignKey("usuario.id"), nullable=False),
            sa.Column("tipo", sa.String(20), nullable=False),
            sa.Column("descripcion", sa.String(1000), nullable=False),
            sa.Column("ruta_id", sa.BigInteger(), sa.ForeignKey("ruta.id"), nullable=True),
            sa.Column("vehiculo_id", sa.BigInteger(), sa.ForeignKey("vehiculo.id"), nullable=True),
            sa.Column("viaje_id", sa.BigInteger(), sa.ForeignKey("viaje.id"), nullable=True),
            sa.Column("fecha_evento", sa.Date(), nullable=True),
            sa.Column("latitud", sa.Numeric(9, 6), nullable=True),
            sa.Column("longitud", sa.Numeric(9, 6), nullable=True),
            sa.Column("estado", sa.String(20), nullable=True, server_default="NUEVO"),
            sa.Column("creado_en", sa.DateTime(), nullable=False),
            sa.Column("actualizado_en", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_reporte_sugerencia_usuario_id", "reporte_sugerencia", ["usuario_id"])
        op.create_index("ix_reporte_sugerencia_tipo", "reporte_sugerencia", ["tipo"])
        op.create_index("ix_reporte_sugerencia_estado", "reporte_sugerencia", ["estado"])
        op.create_index("ix_reporte_sugerencia_creado_en", "reporte_sugerencia", ["creado_en"])


def downgrade() -> None:
    op.drop_table("reporte_sugerencia")
    op.drop_table("viaje_actividad")
    op.drop_table("aviso_operativo_lectura")
    op.drop_table("aviso_operativo")
    op.drop_table("desvio_alerta")
    op.drop_table("viaje_incidencia")
    op.drop_table("recorrido_real")
    op.drop_table("viaje")
    op.drop_table("localizacion")
    op.drop_table("ruta_vivo")
