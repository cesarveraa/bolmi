"""002 merge ticketing tables into terminal service

Revision ID: 002_ticketing_tables
Revises: 001_terminal
Create Date: 2026-05-28 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "002_ticketing_tables"
down_revision: Union[str, None] = "001_terminal"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    if "caja_sesion" not in existing:
        op.create_table(
            "caja_sesion",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("terminal_id", sa.BigInteger(), sa.ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("taquilla_id", sa.BigInteger(), sa.ForeignKey("taquilla.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("opened_by_user_id", sa.BigInteger(), nullable=False),
            sa.Column("usuario_terminal_id", sa.BigInteger(), sa.ForeignKey("usuario_terminal.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("opening_amount_bs", sa.Numeric(12, 2), nullable=False, server_default="0"),
            sa.Column("closing_amount_bs", sa.Numeric(12, 2), nullable=True),
            sa.Column("expected_amount_bs", sa.Numeric(12, 2), nullable=True),
            sa.Column("difference_amount_bs", sa.Numeric(12, 2), nullable=True),
            sa.Column("currency", sa.String(3), nullable=False, server_default="BOB"),
            sa.Column("status", sa.String(20), nullable=False, server_default="OPEN"),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("opened_at", sa.DateTime(), nullable=False),
            sa.Column("closed_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "parking_plate_event" not in existing:
        op.create_table(
            "parking_plate_event",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("terminal_id", sa.BigInteger(), sa.ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("parking_lane_id", sa.BigInteger(), sa.ForeignKey("parking_lane.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("plate_number", sa.String(32), nullable=False, index=True),
            sa.Column("event_type", sa.String(20), nullable=False),
            sa.Column("source_type", sa.String(20), nullable=False, server_default="MANUAL"),
            sa.Column("gate_code", sa.String(40), nullable=True),
            sa.Column("capture_image_url", sa.String(255), nullable=True),
            sa.Column("raw_payload_json", sa.Text(), nullable=True),
            sa.Column("correlation_key", sa.String(120), nullable=True, index=True),
            sa.Column("occurred_at", sa.DateTime(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "parking_stay" not in existing:
        op.create_table(
            "parking_stay",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("terminal_id", sa.BigInteger(), sa.ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("parking_tarifa_id", sa.BigInteger(), sa.ForeignKey("parking_tarifa.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("plate_number", sa.String(32), nullable=False, index=True),
            sa.Column("entry_event_id", sa.BigInteger(), sa.ForeignKey("parking_plate_event.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("exit_event_id", sa.BigInteger(), sa.ForeignKey("parking_plate_event.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("entry_at", sa.DateTime(), nullable=True),
            sa.Column("exit_at", sa.DateTime(), nullable=True),
            sa.Column("stayed_minutes", sa.Integer(), nullable=True),
            sa.Column("total_amount_bs", sa.Numeric(12, 2), nullable=False, server_default="0"),
            sa.Column("currency", sa.String(3), nullable=False, server_default="BOB"),
            sa.Column("status", sa.String(30), nullable=False, server_default="OPEN"),
            sa.Column("charge_order_id", sa.BigInteger(), nullable=True),
            sa.Column("payment_validation_status", sa.String(30), nullable=False, server_default="NOT_REQUIRED"),
            sa.Column("barrier_status", sa.String(30), nullable=False, server_default="HOLD"),
            sa.Column("vehicle_category", sa.String(40), nullable=True),
            sa.Column("pricing_snapshot_json", sa.Text(), nullable=True),
            sa.Column("audit_log_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "orden_cobro" not in existing:
        op.create_table(
            "orden_cobro",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("external_ref", sa.String(80), nullable=True, index=True),
            sa.Column("tipo", sa.String(40), nullable=False),
            sa.Column("receiver_type", sa.String(40), nullable=False),
            sa.Column("buyer_reference", sa.String(120), nullable=True),
            sa.Column("terminal_id", sa.BigInteger(), sa.ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=True, index=True),
            sa.Column("taquilla_id", sa.BigInteger(), sa.ForeignKey("taquilla.id", ondelete="RESTRICT"), nullable=True, index=True),
            sa.Column("empresa_transporte_id", sa.BigInteger(), sa.ForeignKey("empresa_transporte.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("comercio_interno_id", sa.BigInteger(), sa.ForeignKey("comercio_interno.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("parking_stay_id", sa.BigInteger(), sa.ForeignKey("parking_stay.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("caja_sesion_id", sa.BigInteger(), sa.ForeignKey("caja_sesion.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("seller_user_id", sa.BigInteger(), nullable=True),
            sa.Column("usuario_terminal_id", sa.BigInteger(), sa.ForeignKey("usuario_terminal.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("total_amount_bs", sa.Numeric(12, 2), nullable=False),
            sa.Column("currency", sa.String(3), nullable=False, server_default="BOB"),
            sa.Column("status", sa.String(30), nullable=False, server_default="CREATED"),
            sa.Column("status_reason", sa.String(255), nullable=True),
            sa.Column("payment_token_id", sa.String(80), nullable=True),
            sa.Column("payment_tx_id", sa.String(120), nullable=True, index=True),
            sa.Column("pricing_snapshot_json", sa.Text(), nullable=True),
            sa.Column("split_snapshot_json", sa.Text(), nullable=True),
            sa.Column("ble_payload_hint_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
            sa.Column("reconciled_at", sa.DateTime(), nullable=True),
        )

    if "orden_cobro_item" not in existing:
        op.create_table(
            "orden_cobro_item",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("orden_cobro_id", sa.BigInteger(), sa.ForeignKey("orden_cobro.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("item_type", sa.String(40), nullable=False),
            sa.Column("description", sa.String(255), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("unit_amount_bs", sa.Numeric(12, 2), nullable=False),
            sa.Column("total_amount_bs", sa.Numeric(12, 2), nullable=False),
            sa.Column("metadata_json", sa.Text(), nullable=True),
        )

    if "boleto" not in existing:
        op.create_table(
            "boleto",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("orden_cobro_id", sa.BigInteger(), sa.ForeignKey("orden_cobro.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("terminal_id", sa.BigInteger(), sa.ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=True, index=True),
            sa.Column("empresa_transporte_id", sa.BigInteger(), sa.ForeignKey("empresa_transporte.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("ticket_number", sa.String(80), nullable=False, unique=True),
            sa.Column("passenger_name", sa.String(160), nullable=True),
            sa.Column("trip_reference", sa.String(120), nullable=True),
            sa.Column("total_amount_bs", sa.Numeric(12, 2), nullable=False),
            sa.Column("currency", sa.String(3), nullable=False, server_default="BOB"),
            sa.Column("status", sa.String(20), nullable=False, server_default="ISSUED"),
            sa.Column("issued_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "desglose_pago" not in existing:
        op.create_table(
            "desglose_pago",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("orden_cobro_id", sa.BigInteger(), sa.ForeignKey("orden_cobro.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("recipient_type", sa.String(40), nullable=False),
            sa.Column("recipient_reference", sa.String(120), nullable=True),
            sa.Column("amount_bs", sa.Numeric(12, 2), nullable=False),
            sa.Column("currency", sa.String(3), nullable=False, server_default="BOB"),
            sa.Column("status", sa.String(30), nullable=False, server_default="PENDING"),
            sa.Column("settlement_mode", sa.String(30), nullable=True),
            sa.Column("destination_account_ref", sa.String(120), nullable=True),
            sa.Column("liquidation_status", sa.String(30), nullable=False, server_default="PENDING"),
            sa.Column("liquidation_reference", sa.String(120), nullable=True),
            sa.Column("settled_at", sa.DateTime(), nullable=True),
            sa.Column("metadata_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("idx_desglose_pago_liquidation_status", "desglose_pago", ["liquidation_status"])

    if "tarifa_pasaje" not in existing:
        op.create_table(
            "tarifa_pasaje",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("terminal_id", sa.BigInteger(), sa.ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("empresa_transporte_id", sa.BigInteger(), sa.ForeignKey("empresa_transporte.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("code", sa.String(40), nullable=False, unique=True),
            sa.Column("name", sa.String(160), nullable=False),
            sa.Column("origin_label", sa.String(120), nullable=True),
            sa.Column("destination_label", sa.String(120), nullable=True),
            sa.Column("passenger_amount_bs", sa.Numeric(12, 2), nullable=False),
            sa.Column("terminal_fee_bs", sa.Numeric(12, 2), nullable=False, server_default="0"),
            sa.Column("company_amount_bs", sa.Numeric(12, 2), nullable=False, server_default="0"),
            sa.Column("total_amount_bs", sa.Numeric(12, 2), nullable=False),
            sa.Column("currency", sa.String(3), nullable=False, server_default="BOB"),
            sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE"),
            sa.Column("metadata_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "factura_solicitud" not in existing:
        op.create_table(
            "factura_solicitud",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("orden_cobro_id", sa.BigInteger(), sa.ForeignKey("orden_cobro.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("buyer_user_id", sa.BigInteger(), sa.ForeignKey("usuario.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("buyer_email", sa.String(150), nullable=True),
            sa.Column("requested_by_context", sa.String(20), nullable=False, server_default="CLIENTE"),
            sa.Column("invoice_mode", sa.String(20), nullable=False, server_default="PHYSICAL"),
            sa.Column("invoice_document_type", sa.String(20), nullable=True),
            sa.Column("invoice_document_number", sa.String(40), nullable=True),
            sa.Column("invoice_display_name", sa.String(160), nullable=True),
            sa.Column("invoice_tax_id", sa.String(50), nullable=True),
            sa.Column("delivery_email", sa.String(150), nullable=True),
            sa.Column("delivery_phone", sa.String(20), nullable=True),
            sa.Column("status", sa.String(30), nullable=False, server_default="REQUESTED"),
            sa.Column("external_system_name", sa.String(120), nullable=True),
            sa.Column("external_reference", sa.String(120), nullable=True),
            sa.Column("external_payload_json", sa.Text(), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("requested_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("reported_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "barrier_authorization" not in existing:
        op.create_table(
            "barrier_authorization",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("parking_stay_id", sa.BigInteger(), sa.ForeignKey("parking_stay.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("decision", sa.String(30), nullable=False),
            sa.Column("reason", sa.String(255), nullable=True),
            sa.Column("gate_code", sa.String(40), nullable=True),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
            sa.Column("consumed_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "comercio_venta" not in existing:
        op.create_table(
            "comercio_venta",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("terminal_id", sa.BigInteger(), sa.ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("comercio_interno_id", sa.BigInteger(), sa.ForeignKey("comercio_interno.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("caja_sesion_id", sa.BigInteger(), sa.ForeignKey("caja_sesion.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("orden_cobro_id", sa.BigInteger(), sa.ForeignKey("orden_cobro.id", ondelete="RESTRICT"), nullable=True, index=True),
            sa.Column("seller_user_id", sa.BigInteger(), nullable=True),
            sa.Column("usuario_terminal_id", sa.BigInteger(), sa.ForeignKey("usuario_terminal.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("total_amount_bs", sa.Numeric(12, 2), nullable=False),
            sa.Column("currency", sa.String(3), nullable=False, server_default="BOB"),
            sa.Column("status", sa.String(30), nullable=False, server_default="READY_FOR_PAYMENT"),
            sa.Column("sale_snapshot_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("reconciled_at", sa.DateTime(), nullable=True),
        )

    if "comercio_venta_item" not in existing:
        op.create_table(
            "comercio_venta_item",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("comercio_venta_id", sa.BigInteger(), sa.ForeignKey("comercio_venta.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("catalog_item_id", sa.BigInteger(), sa.ForeignKey("comercio_catalogo_item.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("description", sa.String(255), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("unit_amount_bs", sa.Numeric(12, 2), nullable=False),
            sa.Column("total_amount_bs", sa.Numeric(12, 2), nullable=False),
            sa.Column("metadata_json", sa.Text(), nullable=True),
        )


def downgrade() -> None:
    op.drop_table("comercio_venta_item")
    op.drop_table("comercio_venta")
    op.drop_table("barrier_authorization")
    op.drop_table("factura_solicitud")
    op.drop_table("tarifa_pasaje")
    op.drop_table("desglose_pago")
    op.drop_table("boleto")
    op.drop_table("orden_cobro_item")
    op.drop_table("orden_cobro")
    op.drop_table("parking_stay")
    op.drop_table("parking_plate_event")
    op.drop_table("caja_sesion")
