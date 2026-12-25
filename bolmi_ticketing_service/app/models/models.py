from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Integer, Numeric, String, Table, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

# BigInteger for PostgreSQL BIGSERIAL; fall back to plain INTEGER for SQLite
# (SQLite only auto-increments a PK declared as INTEGER, not BIGINT).
PK_INT = BigInteger().with_variant(Integer, "sqlite")


# Tablas externas del subdominio terminal gestionadas por otros servicios.
# Solo se declaran como referencias para permitir FKs y create_all selectivo.
TerminalRef = Table("terminal", Base.metadata, Column("id", PK_INT, primary_key=True), extend_existing=True)
TaquillaRef = Table("taquilla", Base.metadata, Column("id", PK_INT, primary_key=True), extend_existing=True)
UsuarioRef = Table("usuario", Base.metadata, Column("id", PK_INT, primary_key=True), extend_existing=True)
EmpresaTransporteRef = Table(
    "empresa_transporte",
    Base.metadata,
    Column("id", PK_INT, primary_key=True),
    extend_existing=True,
)
ComercioInternoRef = Table(
    "comercio_interno",
    Base.metadata,
    Column("id", PK_INT, primary_key=True),
    Column("terminal_id", BigInteger),
    Column("categoria", String(40)),
    Column("settlement_mode", String(30)),
    Column("cuenta_recaudacion_ref", String(120)),
    Column("metadata_json", Text),
    Column("estado", String(20)),
    extend_existing=True,
)
ComercioCatalogoItemRef = Table(
    "comercio_catalogo_item",
    Base.metadata,
    Column("id", PK_INT, primary_key=True),
    Column("comercio_interno_id", BigInteger),
    Column("nombre", String(160)),
    Column("tipo_servicio", String(40)),
    Column("precio_bs", Numeric(12, 2)),
    Column("currency", String(3)),
    Column("estado", String(20)),
    extend_existing=True,
)
ParkingTarifaRef = Table(
    "parking_tarifa",
    Base.metadata,
    Column("id", PK_INT, primary_key=True),
    Column("terminal_id", BigInteger),
    Column("code", String(40)),
    Column("name", String(160)),
    Column("tolerance_minutes", Integer),
    Column("fraction_minutes", Integer),
    Column("base_amount_bs", Numeric(12, 2)),
    Column("fraction_amount_bs", Numeric(12, 2)),
    Column("max_amount_bs", Numeric(12, 2)),
    Column("currency", String(3)),
    Column("estado", String(20)),
    extend_existing=True,
)
ParkingLaneRef = Table(
    "parking_lane",
    Base.metadata,
    Column("id", PK_INT, primary_key=True),
    Column("terminal_id", BigInteger),
    Column("codigo", String(40)),
    Column("nombre", String(120)),
    Column("lane_type", String(20)),
    Column("camera_code", String(60)),
    Column("barrier_code", String(60)),
    Column("estado", String(20)),
    extend_existing=True,
)

LOCAL_TABLE_NAMES = {
    "usuario_terminal",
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


class UsuarioTerminal(Base):
    __tablename__ = "usuario_terminal"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    usuario_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id"), nullable=False, index=True)
    rol_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    taquilla_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("taquilla.id"))
    estado: Mapped[str] = mapped_column(String(20), server_default="ACTIVO", nullable=False)


class CajaSesion(Base):
    __tablename__ = "caja_sesion"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id"), nullable=False, index=True)
    taquilla_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("taquilla.id"))
    opened_by_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    usuario_terminal_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("usuario_terminal.id"))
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


class OrdenCobro(Base):
    __tablename__ = "orden_cobro"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    external_ref: Mapped[str | None] = mapped_column(String(80), index=True)
    tipo: Mapped[str] = mapped_column(String(40), nullable=False)
    receiver_type: Mapped[str] = mapped_column(String(40), nullable=False)
    buyer_reference: Mapped[str | None] = mapped_column(String(120))
    terminal_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("terminal.id"), index=True)
    taquilla_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("taquilla.id"), index=True)
    empresa_transporte_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("empresa_transporte.id"))
    comercio_interno_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("comercio_interno.id"))
    parking_stay_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("parking_stay.id"))
    caja_sesion_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("caja_sesion.id"))
    seller_user_id: Mapped[int | None] = mapped_column(BigInteger)
    usuario_terminal_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("usuario_terminal.id"))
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


class OrdenCobroItem(Base):
    __tablename__ = "orden_cobro_item"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    orden_cobro_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("orden_cobro.id"), nullable=False, index=True)
    item_type: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    unit_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    total_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    metadata_json: Mapped[str | None] = mapped_column(Text)

    orden: Mapped["OrdenCobro"] = relationship(back_populates="items")


class Boleto(Base):
    __tablename__ = "boleto"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    orden_cobro_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("orden_cobro.id"), nullable=False, index=True)
    terminal_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("terminal.id"), index=True)
    empresa_transporte_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("empresa_transporte.id"))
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
    orden_cobro_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("orden_cobro.id"), nullable=False, index=True)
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
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id"), nullable=False, index=True)
    empresa_transporte_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("empresa_transporte.id"))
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
    orden_cobro_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("orden_cobro.id"), nullable=False, index=True)
    buyer_user_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("usuario.id"))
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
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id"), nullable=False, index=True)
    parking_lane_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("parking_lane.id"))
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
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id"), nullable=False, index=True)
    parking_tarifa_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("parking_tarifa.id"))
    plate_number: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    entry_event_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("parking_plate_event.id"))
    exit_event_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("parking_plate_event.id"))
    entry_at: Mapped[datetime | None] = mapped_column(DateTime)
    exit_at: Mapped[datetime | None] = mapped_column(DateTime)
    stayed_minutes: Mapped[int | None] = mapped_column(Integer)
    total_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, server_default="0")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="BOB")
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="OPEN")
    charge_order_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("orden_cobro.id"))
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
    parking_stay_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("parking_stay.id"), nullable=False, index=True)
    decision: Mapped[str] = mapped_column(String(30), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255))
    gate_code: Mapped[str | None] = mapped_column(String(40))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class ComercioVenta(Base):
    __tablename__ = "comercio_venta"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    terminal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("terminal.id"), nullable=False, index=True)
    comercio_interno_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("comercio_interno.id"), nullable=False, index=True)
    caja_sesion_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("caja_sesion.id"))
    orden_cobro_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("orden_cobro.id"), index=True)
    seller_user_id: Mapped[int | None] = mapped_column(BigInteger)
    usuario_terminal_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("usuario_terminal.id"))
    total_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="BOB")
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="READY_FOR_PAYMENT")
    sale_snapshot_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime)


class ComercioVentaItem(Base):
    __tablename__ = "comercio_venta_item"

    id: Mapped[int] = mapped_column(PK_INT, primary_key=True, autoincrement=True)
    comercio_venta_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("comercio_venta.id"), nullable=False, index=True)
    catalog_item_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("comercio_catalogo_item.id"))
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    unit_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    total_amount_bs: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    metadata_json: Mapped[str | None] = mapped_column(Text)
