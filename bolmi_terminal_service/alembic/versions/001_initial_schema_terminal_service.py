"""001 initial schema terminal_service

Revision ID: 001_initial
Revises:
Create Date: 2026-05-27 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "001_terminal"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    if "terminal" not in existing:
        op.create_table(
            "terminal",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("nombre", sa.String(120), nullable=False),
            sa.Column("codigo", sa.String(40), unique=True, nullable=False),
            sa.Column("ciudad", sa.String(80), nullable=True),
            sa.Column("direccion", sa.String(200), nullable=True),
            sa.Column("telefono", sa.String(30), nullable=True),
            sa.Column("estado", sa.String(20), nullable=False, server_default="ACTIVO"),
            sa.Column("metadata_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "empresa_transporte" not in existing:
        op.create_table(
            "empresa_transporte",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("nombre", sa.String(120), nullable=False),
            sa.Column("codigo", sa.String(40), unique=True, nullable=False),
            sa.Column("nit", sa.String(40), nullable=True),
            sa.Column("telefono", sa.String(30), nullable=True),
            sa.Column("estado", sa.String(20), nullable=False, server_default="ACTIVO"),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "terminal_empresa" not in existing:
        op.create_table(
            "terminal_empresa",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("terminal_id", sa.BigInteger(), sa.ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("empresa_transporte_id", sa.BigInteger(), sa.ForeignKey("empresa_transporte.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("estado", sa.String(20), nullable=False, server_default="ACTIVO"),
            sa.Column("porcentaje_terminal", sa.Numeric(5, 2), nullable=True),
            sa.Column("porcentaje_empresa", sa.Numeric(5, 2), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "taquilla" not in existing:
        op.create_table(
            "taquilla",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("terminal_id", sa.BigInteger(), sa.ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("codigo", sa.String(40), nullable=False),
            sa.Column("nombre", sa.String(120), nullable=False),
            sa.Column("tipo", sa.String(30), nullable=False, server_default="VENTA"),
            sa.Column("ble_node_code", sa.String(60), nullable=True),
            sa.Column("estado", sa.String(20), nullable=False, server_default="ACTIVO"),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "usuario_terminal" not in existing:
        op.create_table(
            "usuario_terminal",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("usuario_id", sa.BigInteger(), sa.ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("terminal_id", sa.BigInteger(), sa.ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("rol_id", sa.BigInteger(), sa.ForeignKey("rol.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("taquilla_id", sa.BigInteger(), sa.ForeignKey("taquilla.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("estado", sa.String(20), nullable=False, server_default="ACTIVO"),
            sa.Column("puede_operar_caja", sa.Boolean(), nullable=False, server_default="true"),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "comercio_interno" not in existing:
        op.create_table(
            "comercio_interno",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("terminal_id", sa.BigInteger(), sa.ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("codigo", sa.String(40), unique=True, nullable=False),
            sa.Column("nombre", sa.String(120), nullable=False),
            sa.Column("categoria", sa.String(40), nullable=False, server_default="COMERCIO"),
            sa.Column("settlement_mode", sa.String(30), nullable=False, server_default="DIRECT_MERCHANT"),
            sa.Column("cuenta_recaudacion_ref", sa.String(120), nullable=True),
            sa.Column("ble_node_code", sa.String(60), nullable=True),
            sa.Column("estado", sa.String(20), nullable=False, server_default="ACTIVO"),
            sa.Column("metadata_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "comercio_catalogo_item" not in existing:
        op.create_table(
            "comercio_catalogo_item",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("comercio_interno_id", sa.BigInteger(), sa.ForeignKey("comercio_interno.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("codigo", sa.String(40), nullable=False),
            sa.Column("nombre", sa.String(160), nullable=False),
            sa.Column("tipo_servicio", sa.String(40), nullable=False, server_default="SERVICIO"),
            sa.Column("precio_bs", sa.Numeric(12, 2), nullable=False),
            sa.Column("currency", sa.String(3), nullable=False, server_default="BOB"),
            sa.Column("estado", sa.String(20), nullable=False, server_default="ACTIVO"),
            sa.Column("metadata_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "parking_tarifa" not in existing:
        op.create_table(
            "parking_tarifa",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("terminal_id", sa.BigInteger(), sa.ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("code", sa.String(40), unique=True, nullable=False),
            sa.Column("name", sa.String(160), nullable=False),
            sa.Column("tolerance_minutes", sa.Integer(), nullable=False, server_default="10"),
            sa.Column("fraction_minutes", sa.Integer(), nullable=False, server_default="30"),
            sa.Column("base_amount_bs", sa.Numeric(12, 2), nullable=False, server_default="0"),
            sa.Column("fraction_amount_bs", sa.Numeric(12, 2), nullable=False, server_default="0"),
            sa.Column("max_amount_bs", sa.Numeric(12, 2), nullable=True),
            sa.Column("lost_ticket_amount_bs", sa.Numeric(12, 2), nullable=True),
            sa.Column("currency", sa.String(3), nullable=False, server_default="BOB"),
            sa.Column("estado", sa.String(20), nullable=False, server_default="ACTIVO"),
            sa.Column("metadata_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "parking_lane" not in existing:
        op.create_table(
            "parking_lane",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("terminal_id", sa.BigInteger(), sa.ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("codigo", sa.String(40), unique=True, nullable=False),
            sa.Column("nombre", sa.String(120), nullable=False),
            sa.Column("lane_type", sa.String(20), nullable=False, server_default="ENTRY"),
            sa.Column("camera_code", sa.String(60), nullable=True),
            sa.Column("barrier_code", sa.String(60), nullable=True),
            sa.Column("estado", sa.String(20), nullable=False, server_default="ACTIVO"),
            sa.Column("metadata_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )


def downgrade() -> None:
    op.drop_table("parking_lane")
    op.drop_table("parking_tarifa")
    op.drop_table("comercio_catalogo_item")
    op.drop_table("comercio_interno")
    op.drop_table("usuario_terminal")
    op.drop_table("taquilla")
    op.drop_table("terminal_empresa")
    op.drop_table("empresa_transporte")
    op.drop_table("terminal")
