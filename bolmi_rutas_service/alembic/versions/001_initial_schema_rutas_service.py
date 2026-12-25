"""001 initial schema rutas_service

Revision ID: 001_initial
Revises:
Create Date: 2026-05-28 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "001_rutas"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    if "ruta" not in existing:
        op.create_table(
            "ruta",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("nombre", sa.String(50), nullable=False),
            sa.Column("distancia", sa.String(50), nullable=False),
            sa.Column("macrodistrito", sa.String(200), nullable=False),
            sa.Column("distrito", sa.String(50), nullable=False),
            sa.Column("inicio_direccion", sa.String(200), nullable=False),
            sa.Column("final_direccion", sa.String(200), nullable=False),
            sa.Column("fecha_registro", sa.Date(), nullable=False),
            sa.Column("estado", sa.String(50), nullable=False),
            sa.Column("hora_inicio_aprox", sa.String(5), nullable=True),
            sa.Column("hora_fin_aprox", sa.String(5), nullable=True),
            sa.Column("frecuencia_minutos", sa.Integer(), nullable=True),
            sa.Column("dias_operacion", sa.String(100), nullable=True),
            sa.Column("horario_descripcion", sa.String(200), nullable=True),
        )

    if "esquinas" not in existing:
        op.create_table(
            "esquinas",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("direccion", sa.String(200), nullable=False),
            sa.Column("nombre", sa.String(50), nullable=False),
            sa.Column("latitud", sa.Numeric(9, 6), nullable=False),
            sa.Column("longitud", sa.Numeric(9, 6), nullable=False),
            sa.Column("estado", sa.String(20), nullable=False),
        )

    if "recorrido_planeado" not in existing:
        op.create_table(
            "recorrido_planeado",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("orden", sa.Integer(), nullable=False),
            sa.Column("direccion", sa.String(50), nullable=False),
            sa.Column(
                "esquinas_id",
                sa.BigInteger(),
                sa.ForeignKey("esquinas.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
            sa.Column(
                "ruta_id",
                sa.BigInteger(),
                sa.ForeignKey("ruta.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
        )


def downgrade() -> None:
    op.drop_table("recorrido_planeado")
    op.drop_table("esquinas")
    op.drop_table("ruta")
