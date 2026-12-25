"""001 initial schema pagos_service

Revision ID: 001_initial
Revises:
Create Date: 2026-05-28 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "001_pagos"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    # ── billetera ─────────────────────────────────────────────────────────────
    if "billetera" not in existing:
        op.create_table(
            "billetera",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("tickets", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("saldo_monetario_cents", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("divisa", sa.String(3), nullable=False, server_default="BOB"),
            sa.Column("estado", sa.String(20), nullable=False, server_default="ACTIVO"),
            sa.Column("fecha_creacion", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("fecha_actualizacion", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column(
                "usuario_id",
                sa.BigInteger(),
                sa.ForeignKey("usuario.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
        )
        # Unique: one billetera per usuario
        op.execute(
            "CREATE UNIQUE INDEX idx_billetera_usuario_id_unique "
            "ON billetera (usuario_id)"
        )

    # ── movimiento_billetera ──────────────────────────────────────────────────
    if "movimiento_billetera" not in existing:
        op.create_table(
            "movimiento_billetera",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("tipo", sa.String(20), nullable=True),
            sa.Column("delta_tickets", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("delta_monetario_cents", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("tickets_antes", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("tickets_despues", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("saldo_antes_cents", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("saldo_despues_cents", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("descripcion", sa.String(255), nullable=True),
            sa.Column("fecha_hora", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column(
                "billetera_id",
                sa.BigInteger(),
                sa.ForeignKey("billetera.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
        )
        op.create_index(
            "idx_movimiento_billetera_billetera_id_fecha",
            "movimiento_billetera",
            ["billetera_id", "fecha_hora"],
        )

    # ── payment_token ─────────────────────────────────────────────────────────
    if "payment_token" not in existing:
        op.create_table(
            "payment_token",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column(
                "owner_user_id",
                sa.BigInteger(),
                sa.ForeignKey("usuario.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column(
                "billetera_id",
                sa.BigInteger(),
                sa.ForeignKey("billetera.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column("amount_cents", sa.BigInteger(), nullable=False),
            sa.Column("currency", sa.String(3), nullable=False, server_default="BOB"),
            sa.Column("kind", sa.String(40), nullable=False, server_default="SIGNED_PAYMENT_TOKEN"),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("nonce_or_serial", sa.String(120), nullable=False, unique=True),
            sa.Column("issuer", sa.String(120), nullable=False),
            sa.Column("issuer_key_id", sa.String(120), nullable=False),
            sa.Column("app_identifier", sa.String(80), nullable=True),
            sa.Column("device_binding", sa.String(100), nullable=True),
            sa.Column("reference_charge_order_id", sa.String(120), nullable=True),
            sa.Column("max_redemptions", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("redemption_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("revocable", sa.Boolean(), nullable=False, server_default="true"),
            sa.Column("metadata_hash", sa.String(128), nullable=True),
            sa.Column("token_jws", sa.Text(), nullable=False),
            sa.Column("token_signature", sa.Text(), nullable=False),
            sa.Column("status", sa.String(32), nullable=False, server_default="ISSUED"),
            sa.Column("status_hint", sa.String(32), nullable=False, server_default="ISSUED"),
            sa.Column("issued_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("spent_at", sa.DateTime(), nullable=True),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
            sa.Column("revocation_reason", sa.String(255), nullable=True),
            sa.Column(
                "reserved_movement_id",
                sa.BigInteger(),
                sa.ForeignKey("movimiento_billetera.id", ondelete="RESTRICT"),
                nullable=True,
            ),
            sa.Column(
                "released_movement_id",
                sa.BigInteger(),
                sa.ForeignKey("movimiento_billetera.id", ondelete="RESTRICT"),
                nullable=True,
            ),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint("amount_cents > 0", name="chk_payment_token_amount_positive"),
            sa.CheckConstraint(
                "status IN ('ISSUED', 'REDEEMED', 'SPENT', 'REVOKED', 'EXPIRED')",
                name="chk_payment_token_status",
            ),
            sa.CheckConstraint(
                "status_hint IN ('ISSUED', 'PENDING_REDEMPTION', 'SPENT', 'REVOKED', 'EXPIRED')",
                name="chk_payment_token_status_hint",
            ),
        )
        op.create_index(
            "idx_payment_token_owner_status", "payment_token", ["owner_user_id", "status"]
        )
        op.create_index(
            "idx_payment_token_expires_at", "payment_token", ["expires_at"]
        )
        op.create_index(
            "idx_payment_token_charge_order_ref", "payment_token", ["reference_charge_order_id"]
        )

    # ── payment_token_redemption ──────────────────────────────────────────────
    if "payment_token_redemption" not in existing:
        op.create_table(
            "payment_token_redemption",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column(
                "payment_token_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("payment_token.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column("tx_id", sa.String(120), nullable=False, unique=True),
            sa.Column(
                "conductor_usuario_sindicato_id",
                sa.BigInteger(),
                sa.ForeignKey("usuario_sindicato.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column("conductor_device_id", sa.String(100), nullable=True),
            sa.Column(
                "payer_user_id",
                sa.BigInteger(),
                sa.ForeignKey("usuario.id", ondelete="RESTRICT"),
                nullable=True,
            ),
            sa.Column("payer_device_id", sa.String(100), nullable=True),
            sa.Column("payer_cert_thumbprint", sa.String(150), nullable=True),
            sa.Column("amount_cents", sa.BigInteger(), nullable=False),
            sa.Column("currency", sa.String(3), nullable=False, server_default="BOB"),
            sa.Column("source_channel", sa.String(20), nullable=False, server_default="BLE"),
            sa.Column("local_status", sa.String(40), nullable=False),
            sa.Column("local_verification_reason", sa.Text(), nullable=True),
            sa.Column("backend_status", sa.String(40), nullable=False, server_default="PENDING"),
            sa.Column("decision_code", sa.String(80), nullable=True),
            sa.Column("token_status_after", sa.String(32), nullable=True),
            sa.Column(
                "duplicate_of_redemption_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("payment_token_redemption.id", ondelete="RESTRICT"),
                nullable=True,
            ),
            sa.Column("rejection_reason", sa.String(255), nullable=True),
            sa.Column("raw_payload_json", sa.Text(), nullable=True),
            sa.Column("observed_at", sa.DateTime(), nullable=False),
            sa.Column("requested_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("resolved_at", sa.DateTime(), nullable=True),
            sa.CheckConstraint("amount_cents > 0", name="chk_redemption_amount_positive"),
            sa.CheckConstraint(
                "backend_status IN ('PENDING', 'CONFIRMED', 'REJECTED_DUPLICATE', 'REJECTED_INVALID', 'REJECTED_REVOKED', 'REJECTED_EXPIRED')",
                name="chk_redemption_backend_status",
            ),
        )
        op.create_index(
            "idx_redemption_payment_token_id", "payment_token_redemption", ["payment_token_id"]
        )
        op.create_index(
            "idx_redemption_observed_at", "payment_token_redemption", ["observed_at"]
        )

    # ── payment_status_receipt ────────────────────────────────────────────────
    if "payment_status_receipt" not in existing:
        op.create_table(
            "payment_status_receipt",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column(
                "payment_token_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("payment_token.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column(
                "redemption_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("payment_token_redemption.id", ondelete="RESTRICT"),
                nullable=True,
            ),
            sa.Column("tx_id", sa.String(120), nullable=True),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column("reason_code", sa.String(80), nullable=True),
            sa.Column("signed_by_backend", sa.String(120), nullable=False),
            sa.Column("checked_at", sa.DateTime(), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
            sa.Column("signature", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint(
                "status IN ('ACTIVE', 'REVOKED', 'SPENT', 'EXPIRED', 'UNKNOWN')",
                name="chk_payment_status_receipt_status",
            ),
        )
        op.create_index(
            "idx_payment_status_receipt_token_checked",
            "payment_status_receipt",
            ["payment_token_id", "checked_at"],
        )
        op.create_index(
            "idx_payment_status_receipt_tx_id", "payment_status_receipt", ["tx_id"]
        )

    # ── charge_order_token_redemption ─────────────────────────────────────────
    if "charge_order_token_redemption" not in existing:
        op.create_table(
            "charge_order_token_redemption",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column(
                "payment_token_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("payment_token.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column("tx_id", sa.String(120), nullable=False, unique=True),
            sa.Column("reference_charge_order_id", sa.String(120), nullable=True),
            sa.Column("usuario_terminal_id", sa.BigInteger(), nullable=False),
            sa.Column("terminal_id", sa.BigInteger(), nullable=False),
            sa.Column("taquilla_id", sa.BigInteger(), nullable=True),
            sa.Column("terminal_device_id", sa.String(100), nullable=True),
            sa.Column(
                "payer_user_id",
                sa.BigInteger(),
                sa.ForeignKey("usuario.id", ondelete="RESTRICT"),
                nullable=True,
            ),
            sa.Column("payer_device_id", sa.String(100), nullable=True),
            sa.Column("payer_cert_thumbprint", sa.String(150), nullable=True),
            sa.Column("amount_cents", sa.BigInteger(), nullable=False),
            sa.Column("currency", sa.String(3), nullable=False, server_default="BOB"),
            sa.Column("source_channel", sa.String(20), nullable=False, server_default="BLE"),
            sa.Column("local_status", sa.String(40), nullable=False),
            sa.Column("local_verification_reason", sa.Text(), nullable=True),
            sa.Column("backend_status", sa.String(40), nullable=False, server_default="PENDING"),
            sa.Column("decision_code", sa.String(80), nullable=True),
            sa.Column("token_status_after", sa.String(32), nullable=True),
            sa.Column("rejection_reason", sa.String(255), nullable=True),
            sa.Column("raw_payload_json", sa.Text(), nullable=True),
            sa.Column("observed_at", sa.DateTime(), nullable=False),
            sa.Column("requested_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("resolved_at", sa.DateTime(), nullable=True),
            sa.CheckConstraint("amount_cents > 0", name="chk_charge_order_redemption_amount_positive"),
            sa.CheckConstraint(
                "backend_status IN ('PENDING', 'CONFIRMED', 'REJECTED_DUPLICATE', 'REJECTED_INVALID', 'REJECTED_REVOKED', 'REJECTED_EXPIRED')",
                name="chk_charge_order_redemption_backend_status",
            ),
        )
        op.create_index(
            "idx_charge_order_redemption_payment_token_id",
            "charge_order_token_redemption",
            ["payment_token_id"],
        )
        op.create_index(
            "idx_charge_order_redemption_order_ref",
            "charge_order_token_redemption",
            ["reference_charge_order_id"],
        )
        op.create_index(
            "idx_charge_order_redemption_terminal_id",
            "charge_order_token_redemption",
            ["terminal_id"],
        )

    # ── payment_outbox ────────────────────────────────────────────────────────
    if "payment_outbox" not in existing:
        op.create_table(
            "payment_outbox",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("event_type", sa.String(80), nullable=False),
            sa.Column(
                "payment_token_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("payment_token.id", ondelete="RESTRICT"),
                nullable=True,
            ),
            sa.Column("tx_id", sa.String(120), nullable=True),
            sa.Column(
                "owner_user_id",
                sa.BigInteger(),
                sa.ForeignKey("usuario.id", ondelete="RESTRICT"),
                nullable=True,
            ),
            sa.Column("idempotency_key", sa.String(160), nullable=False, unique=True),
            sa.Column("payload_json", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("published_at", sa.DateTime(), nullable=True),
            sa.Column("last_dispatch_error", sa.String(500), nullable=True),
            sa.Column("dispatch_attempts", sa.Integer(), nullable=False, server_default="0"),
        )
        op.execute(
            "CREATE INDEX idx_payment_outbox_pending "
            "ON payment_outbox (created_at) "
            "WHERE published_at IS NULL"
        )
        op.create_index("idx_payment_outbox_payment_token", "payment_outbox", ["payment_token_id"])
        op.create_index("idx_payment_outbox_tx_id", "payment_outbox", ["tx_id"])


def downgrade() -> None:
    op.drop_table("payment_outbox")
    op.drop_table("charge_order_token_redemption")
    op.drop_table("payment_status_receipt")
    op.drop_table("payment_token_redemption")
    op.drop_table("payment_token")
    op.drop_table("movimiento_billetera")
    op.drop_table("billetera")
