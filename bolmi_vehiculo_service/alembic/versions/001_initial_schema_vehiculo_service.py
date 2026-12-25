"""001 initial schema vehiculo_service

Revision ID: 001_initial
Revises:
Create Date: 2026-05-28 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "001_vehiculo"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    if "especificaciones" not in existing:
        op.create_table(
            "especificaciones",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("marca", sa.String(50), nullable=True),
            sa.Column("modelo", sa.String(50), nullable=True),
            sa.Column("tipo_combustible", sa.String(50), nullable=True),
            sa.Column("anio", sa.String(10), nullable=True),
            sa.Column("estado", sa.String(20), nullable=True, server_default="ACTIVO"),
        )

    if "permisos" not in existing:
        op.create_table(
            "permisos",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("nombre", sa.String(50), nullable=True),
            sa.Column("descripcion", sa.String(500), nullable=True),
            sa.Column("emision", sa.Date(), nullable=True),
            sa.Column("vencimiento", sa.Date(), nullable=True),
            sa.Column("estado", sa.String(20), nullable=True, server_default="ACTIVO"),
        )

    if "vehiculo" not in existing:
        op.create_table(
            "vehiculo",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("fecha", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("matricula", sa.String(15), unique=True, nullable=False),
            sa.Column("departamento", sa.String(50), nullable=True),
            sa.Column("kilometraje", sa.Integer(), nullable=True),
            sa.Column("estado", sa.String(20), nullable=True, server_default="ACTIVO"),
            sa.Column(
                "especificaciones_id",
                sa.BigInteger(),
                sa.ForeignKey("especificaciones.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
            sa.Column(
                "usuario_sindicato_id",
                sa.BigInteger(),
                sa.ForeignKey("usuario_sindicato.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
        )
        op.create_index("idx_vehiculo_matricula", "vehiculo", ["matricula"])

    if "permiso_vehiculo" not in existing:
        op.create_table(
            "permiso_vehiculo",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column(
                "vehiculo_id",
                sa.BigInteger(),
                sa.ForeignKey("vehiculo.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
            sa.Column(
                "permisos_id",
                sa.BigInteger(),
                sa.ForeignKey("permisos.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
        )


def downgrade() -> None:
    op.drop_table("permiso_vehiculo")
    op.drop_table("vehiculo")
    op.drop_table("permisos")
    op.drop_table("especificaciones")
