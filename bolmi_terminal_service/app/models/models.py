from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, Numeric, String, Table, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

# BigInteger for PostgreSQL BIGSERIAL; fall back to plain INTEGER for SQLite
# (SQLite only auto-increments a PK declared as INTEGER, not BIGINT).
PK_INT = BigInteger().with_variant(Integer, "sqlite")

# Tablas externas referenciadas por FK y gestionadas por otros servicios.
Table("usuario", Base.metadata, Column("id", PK_INT, primary_key=True), extend_existing=True)
Table("rol", Base.metadata, Column("id", PK_INT, primary_key=True), extend_existing=True)

LOCAL_TABLE_NAMES = {
    "terminal",
    "empresa_transporte",
    "terminal_empresa",
    "taquilla",
    "usuario_terminal",
    "comercio_interno",
    "comercio_catalogo_item",
    "parking_tarifa",
    "parking_lane",
    # Merged from ticketing service
    "caja_sesion",
    "orden_cobro",
    "orden_cobro_item",
    "boleto",
    "desglose_pago",
    "tarifa_pasaje",
    "factura_solicitud",
    "parking_plate_event",
    "parking_stay",
    "barrier_authorization",
    "comercio_venta",
    "comercio_venta_item",
}


class Terminal(Base):
    __tablename__ = "terminal"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    codigo: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    ciudad: Mapped[str | None] = mapped_column(String(80))
    direccion: Mapped[str | None] = mapped_column(String(200))
    telefono: Mapped[str | None] = mapped_column(String(30))
    estado: Mapped[str] = mapped_column(String(20), server_default="ACTIVO", nullable=False)
    metadata_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


class EmpresaTransporte(Base):
    __tablename__ = "empresa_transporte"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    codigo: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    nit: Mapped[str | None] = mapped_column(String(40))
    telefono: Mapped[str | None] = mapped_column(String(30))
    estado: Mapped[str] = mapped_column(String(20), server_default="ACTIVO", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


class TerminalEmpresa(Base):
    __tablename__ = "terminal_empresa"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True)
    empresa_transporte_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("empresa_transporte.id", ondelete="RESTRICT"), nullable=False, index=True)
    estado: Mapped[str] = mapped_column(String(20), server_default="ACTIVO", nullable=False)
    porcentaje_terminal: Mapped[float | None] = mapped_column(Numeric(5, 2))
    porcentaje_empresa: Mapped[float | None] = mapped_column(Numeric(5, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class Taquilla(Base):
    __tablename__ = "taquilla"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True)
    codigo: Mapped[str] = mapped_column(String(40), nullable=False)
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    tipo: Mapped[str] = mapped_column(String(30), server_default="VENTA", nullable=False)
    ble_node_code: Mapped[str | None] = mapped_column(String(60))
    estado: Mapped[str] = mapped_column(String(20), server_default="ACTIVO", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


class UsuarioTerminal(Base):
    __tablename__ = "usuario_terminal"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    usuario_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("usuario.id", ondelete="CASCADE"), nullable=False, index=True)
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True)
    rol_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("rol.id", ondelete="RESTRICT"), nullable=False, index=True)
    taquilla_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("taquilla.id", ondelete="RESTRICT"))
    estado: Mapped[str] = mapped_column(String(20), server_default="ACTIVO", nullable=False)
    puede_operar_caja: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class ComercioInterno(Base):
    __tablename__ = "comercio_interno"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True)
    codigo: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    categoria: Mapped[str] = mapped_column(String(40), nullable=False, server_default="COMERCIO")
    settlement_mode: Mapped[str] = mapped_column(String(30), nullable=False, server_default="DIRECT_MERCHANT")
    cuenta_recaudacion_ref: Mapped[str | None] = mapped_column(String(120))
    ble_node_code: Mapped[str | None] = mapped_column(String(60))
    estado: Mapped[str] = mapped_column(String(20), server_default="ACTIVO", nullable=False)
    metadata_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


class ComercioCatalogoItem(Base):
    __tablename__ = "comercio_catalogo_item"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    comercio_interno_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("comercio_interno.id", ondelete="RESTRICT"), nullable=False, index=True)
    codigo: Mapped[str] = mapped_column(String(40), nullable=False)
    nombre: Mapped[str] = mapped_column(String(160), nullable=False)
    tipo_servicio: Mapped[str] = mapped_column(String(40), nullable=False, server_default="SERVICIO")
    precio_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="BOB")
    estado: Mapped[str] = mapped_column(String(20), nullable=False, server_default="ACTIVO")
    metadata_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


class ParkingTarifa(Base):
    __tablename__ = "parking_tarifa"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    tolerance_minutes: Mapped[int] = mapped_column(nullable=False, server_default="10")
    fraction_minutes: Mapped[int] = mapped_column(nullable=False, server_default="30")
    base_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, server_default="0")
    fraction_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, server_default="0")
    max_amount_bs: Mapped[float | None] = mapped_column(Numeric(12, 2))
    lost_ticket_amount_bs: Mapped[float | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="BOB")
    estado: Mapped[str] = mapped_column(String(20), nullable=False, server_default="ACTIVO")
    metadata_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


class ParkingLane(Base):
    __tablename__ = "parking_lane"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True)
    codigo: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    lane_type: Mapped[str] = mapped_column(String(20), nullable=False, server_default="ENTRY")
    camera_code: Mapped[str | None] = mapped_column(String(60))
    barrier_code: Mapped[str | None] = mapped_column(String(60))
    estado: Mapped[str] = mapped_column(String(20), nullable=False, server_default="ACTIVO")
    metadata_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


# ── Merged from ticketing service ──────────────────────────────────────────────

class CajaSesion(Base):
    __tablename__ = "caja_sesion"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True)
    taquilla_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("taquilla.id", ondelete="RESTRICT"))
    opened_by_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    usuario_terminal_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("usuario_terminal.id", ondelete="RESTRICT"))
    opening_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, server_default="0")
    closing_amount_bs: Mapped[float | None] = mapped_column(Numeric(12, 2))
    expected_amount_bs: Mapped[float | None] = mapped_column(Numeric(12, 2))
    difference_amount_bs: Mapped[float | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="BOB")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="OPEN")
    notes: Mapped[str | None] = mapped_column(Text)
    opened_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


class OrdenCobroItem(Base):
    __tablename__ = "orden_cobro_item"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    orden_cobro_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("orden_cobro.id", ondelete="CASCADE"), nullable=False, index=True)
    item_type: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    unit_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    total_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    metadata_json: Mapped[str | None] = mapped_column(Text)

    orden: Mapped["OrdenCobro"] = relationship(back_populates="items")


class OrdenCobro(Base):
    __tablename__ = "orden_cobro"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    external_ref: Mapped[str | None] = mapped_column(String(80), index=True)
    tipo: Mapped[str] = mapped_column(String(40), nullable=False)
    receiver_type: Mapped[str] = mapped_column(String(40), nullable=False)
    buyer_reference: Mapped[str | None] = mapped_column(String(120))
    terminal_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("terminal.id", ondelete="RESTRICT"), index=True)
    taquilla_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("taquilla.id", ondelete="RESTRICT"), index=True)
    empresa_transporte_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("empresa_transporte.id", ondelete="RESTRICT"))
    comercio_interno_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("comercio_interno.id", ondelete="RESTRICT"))
    parking_stay_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("parking_stay.id", ondelete="RESTRICT"))
    caja_sesion_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("caja_sesion.id", ondelete="RESTRICT"))
    seller_user_id: Mapped[int | None] = mapped_column(BigInteger)
    usuario_terminal_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("usuario_terminal.id", ondelete="RESTRICT"))
    total_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="BOB")
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="CREATED")
    status_reason: Mapped[str | None] = mapped_column(String(255))
    payment_token_id: Mapped[str | None] = mapped_column(String(80))
    payment_tx_id: Mapped[str | None] = mapped_column(String(120), index=True)
    pricing_snapshot_json: Mapped[str | None] = mapped_column(Text)
    split_snapshot_json: Mapped[str | None] = mapped_column(Text)
    ble_payload_hint_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime)

    items: Mapped[list["OrdenCobroItem"]] = relationship(back_populates="orden", cascade="all, delete-orphan")


class Boleto(Base):
    __tablename__ = "boleto"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    orden_cobro_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("orden_cobro.id", ondelete="CASCADE"), nullable=False, index=True)
    terminal_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("terminal.id", ondelete="RESTRICT"), index=True)
    empresa_transporte_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("empresa_transporte.id", ondelete="RESTRICT"))
    ticket_number: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    passenger_name: Mapped[str | None] = mapped_column(String(160))
    trip_reference: Mapped[str | None] = mapped_column(String(120))
    total_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="BOB")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="ISSUED")
    issued_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class DesglosePago(Base):
    __tablename__ = "desglose_pago"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    orden_cobro_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("orden_cobro.id", ondelete="CASCADE"), nullable=False, index=True)
    recipient_type: Mapped[str] = mapped_column(String(40), nullable=False)
    recipient_reference: Mapped[str | None] = mapped_column(String(120))
    amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="BOB")
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="PENDING")
    settlement_mode: Mapped[str | None] = mapped_column(String(30))
    destination_account_ref: Mapped[str | None] = mapped_column(String(120))
    liquidation_status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="PENDING")
    liquidation_reference: Mapped[str | None] = mapped_column(String(120))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime)
    metadata_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class TarifaPasaje(Base):
    __tablename__ = "tarifa_pasaje"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True)
    empresa_transporte_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("empresa_transporte.id", ondelete="RESTRICT"))
    code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    origin_label: Mapped[str | None] = mapped_column(String(120))
    destination_label: Mapped[str | None] = mapped_column(String(120))
    passenger_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    terminal_fee_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, server_default="0")
    company_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, server_default="0")
    total_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="BOB")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="ACTIVE")
    metadata_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


class FacturaSolicitud(Base):
    __tablename__ = "factura_solicitud"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    orden_cobro_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("orden_cobro.id", ondelete="CASCADE"), nullable=False, index=True)
    buyer_user_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("usuario.id", ondelete="RESTRICT"))
    buyer_email: Mapped[str | None] = mapped_column(String(150))
    requested_by_context: Mapped[str] = mapped_column(String(20), nullable=False, server_default="CLIENTE")
    invoice_mode: Mapped[str] = mapped_column(String(20), nullable=False, server_default="PHYSICAL")
    invoice_document_type: Mapped[str | None] = mapped_column(String(20))
    invoice_document_number: Mapped[str | None] = mapped_column(String(40))
    invoice_display_name: Mapped[str | None] = mapped_column(String(160))
    invoice_tax_id: Mapped[str | None] = mapped_column(String(50))
    delivery_email: Mapped[str | None] = mapped_column(String(150))
    delivery_phone: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="REQUESTED")
    external_system_name: Mapped[str | None] = mapped_column(String(120))
    external_reference: Mapped[str | None] = mapped_column(String(120))
    external_payload_json: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    requested_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    reported_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


class ParkingPlateEvent(Base):
    __tablename__ = "parking_plate_event"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True)
    parking_lane_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("parking_lane.id", ondelete="RESTRICT"))
    plate_number: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, server_default="MANUAL")
    gate_code: Mapped[str | None] = mapped_column(String(40))
    capture_image_url: Mapped[str | None] = mapped_column(String(255))
    raw_payload_json: Mapped[str | None] = mapped_column(Text)
    correlation_key: Mapped[str | None] = mapped_column(String(120), index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class ParkingStay(Base):
    __tablename__ = "parking_stay"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True)
    parking_tarifa_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("parking_tarifa.id", ondelete="RESTRICT"))
    plate_number: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    entry_event_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("parking_plate_event.id", ondelete="RESTRICT"))
    exit_event_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("parking_plate_event.id", ondelete="RESTRICT"))
    entry_at: Mapped[datetime | None] = mapped_column(DateTime)
    exit_at: Mapped[datetime | None] = mapped_column(DateTime)
    stayed_minutes: Mapped[int | None] = mapped_column(Integer)
    total_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, server_default="0")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="BOB")
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="OPEN")
    charge_order_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("orden_cobro.id", ondelete="RESTRICT"))
    payment_validation_status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="NOT_REQUIRED")
    barrier_status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="HOLD")
    vehicle_category: Mapped[str | None] = mapped_column(String(40))
    pricing_snapshot_json: Mapped[str | None] = mapped_column(Text)
    audit_log_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


class BarrierAuthorization(Base):
    __tablename__ = "barrier_authorization"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    parking_stay_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("parking_stay.id", ondelete="RESTRICT"), nullable=False, index=True)
    decision: Mapped[str] = mapped_column(String(30), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255))
    gate_code: Mapped[str | None] = mapped_column(String(40))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class ComercioVentaItem(Base):
    __tablename__ = "comercio_venta_item"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    comercio_venta_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("comercio_venta.id", ondelete="CASCADE"), nullable=False, index=True)
    catalog_item_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("comercio_catalogo_item.id", ondelete="RESTRICT"))
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    unit_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    total_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    metadata_json: Mapped[str | None] = mapped_column(Text)


class ComercioVenta(Base):
    __tablename__ = "comercio_venta"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id", ondelete="RESTRICT"), nullable=False, index=True)
    comercio_interno_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("comercio_interno.id", ondelete="RESTRICT"), nullable=False, index=True)
    caja_sesion_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("caja_sesion.id", ondelete="RESTRICT"))
    orden_cobro_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("orden_cobro.id", ondelete="RESTRICT"), index=True)
    seller_user_id: Mapped[int | None] = mapped_column(BigInteger)
    usuario_terminal_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("usuario_terminal.id", ondelete="RESTRICT"))
    total_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="BOB")
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="READY_FOR_PAYMENT")
    sale_snapshot_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime)
