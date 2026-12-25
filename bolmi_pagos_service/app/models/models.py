from __future__ import annotations

import uuid

from sqlalchemy import (
    BIGINT,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
)

from app.core.db import Base


class Usuario(Base):
    __tablename__ = "usuario"

    id = Column(BIGINT, primary_key=True)
    email = Column(String(150))
    estado = Column(String(20))


class PerfilPasajero(Base):
    __tablename__ = "perfil_pasajero"

    id = Column(BIGINT, primary_key=True)
    usuario_id = Column(BIGINT, ForeignKey("usuario.id"), nullable=False)
    telefono_normalizado = Column(String(20))
    estado_verificacion = Column(String(50))


class UsuarioSindicato(Base):
    __tablename__ = "usuario_sindicato"

    id = Column(BIGINT, primary_key=True)
    tipo = Column(String(20), nullable=False)
    usuario_id = Column(BIGINT, ForeignKey("usuario.id"), nullable=False)
    sindicato_id = Column(BIGINT, nullable=False)
    rol_id = Column(BIGINT, nullable=False)


class Billetera(Base):
    __tablename__ = "billetera"

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    tickets = Column(Integer, default=0)
    saldo_monetario_cents = Column(BIGINT, default=0, nullable=False)
    divisa = Column(String(3), default="BOB", nullable=False)
    estado = Column(String(20), default="ACTIVO", nullable=False)
    fecha_creacion = Column(DateTime, server_default=func.now(), nullable=False)
    fecha_actualizacion = Column(DateTime, server_default=func.now(), nullable=False)
    usuario_id = Column(BIGINT, ForeignKey("usuario.id"), nullable=False)


class MovimientoBilletera(Base):
    __tablename__ = "movimiento_billetera"

    id = Column(BIGINT, primary_key=True)
    tipo = Column(String(20))
    delta_tickets = Column(Integer, default=0)
    delta_monetario_cents = Column(BIGINT, default=0)
    tickets_antes = Column(Integer, default=0)
    tickets_despues = Column(Integer, default=0)
    saldo_antes_cents = Column(BIGINT, default=0)
    saldo_despues_cents = Column(BIGINT, default=0)
    descripcion = Column(String(255))
    fecha_hora = Column(DateTime, server_default=func.now(), nullable=False)
    billetera_id = Column(BIGINT, ForeignKey("billetera.id"), nullable=False)


class PaymentToken(Base):
    __tablename__ = "payment_token"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id = Column(BIGINT, ForeignKey("usuario.id"), nullable=False)
    billetera_id = Column(BIGINT, ForeignKey("billetera.id"), nullable=False)
    amount_cents = Column(BIGINT, nullable=False)
    currency = Column(String(3), nullable=False, default="BOB")
    kind = Column(String(40), nullable=False, default="SIGNED_PAYMENT_TOKEN")
    version = Column(Integer, nullable=False, default=1)
    nonce_or_serial = Column(String(120), nullable=False, unique=True)
    issuer = Column(String(120), nullable=False)
    issuer_key_id = Column(String(120), nullable=False)
    app_identifier = Column(String(80))
    device_binding = Column(String(100))
    reference_charge_order_id = Column(String(120), index=True)
    max_redemptions = Column(Integer, nullable=False, default=1)
    redemption_count = Column(Integer, nullable=False, default=0)
    revocable = Column(Boolean, nullable=False, default=True)
    metadata_hash = Column(String(128))
    token_jws = Column(Text, nullable=False)
    token_signature = Column(Text, nullable=False)
    status = Column(String(32), nullable=False, default="ISSUED")
    status_hint = Column(String(32), nullable=False, default="ISSUED")
    issued_at = Column(DateTime, server_default=func.now(), nullable=False)
    expires_at = Column(DateTime, nullable=False)
    spent_at = Column(DateTime)
    revoked_at = Column(DateTime)
    revocation_reason = Column(String(255))
    reserved_movement_id = Column(BIGINT, ForeignKey("movimiento_billetera.id"))
    released_movement_id = Column(BIGINT, ForeignKey("movimiento_billetera.id"))
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="chk_payment_token_amount_positive"),
        CheckConstraint(
            "status IN ('ISSUED', 'REDEEMED', 'SPENT', 'REVOKED', 'EXPIRED')",
            name="chk_payment_token_status",
        ),
        CheckConstraint(
            "status_hint IN ('ISSUED', 'PENDING_REDEMPTION', 'SPENT', 'REVOKED', 'EXPIRED')",
            name="chk_payment_token_status_hint",
        ),
        Index("idx_payment_token_owner_status", "owner_user_id", "status"),
        Index("idx_payment_token_expires_at", "expires_at"),
    )


class PaymentTokenRedemption(Base):
    __tablename__ = "payment_token_redemption"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    payment_token_id = Column(Uuid, ForeignKey("payment_token.id"), nullable=False)
    tx_id = Column(String(120), nullable=False, unique=True)
    conductor_usuario_sindicato_id = Column(
        BIGINT,
        ForeignKey("usuario_sindicato.id"),
        nullable=False,
    )
    conductor_device_id = Column(String(100))
    payer_user_id = Column(BIGINT, ForeignKey("usuario.id"))
    payer_device_id = Column(String(100))
    payer_cert_thumbprint = Column(String(150))
    amount_cents = Column(BIGINT, nullable=False)
    currency = Column(String(3), nullable=False, default="BOB")
    source_channel = Column(String(20), nullable=False, default="BLE")
    local_status = Column(String(40), nullable=False)
    local_verification_reason = Column(Text)
    backend_status = Column(String(40), nullable=False, default="PENDING")
    decision_code = Column(String(80))
    token_status_after = Column(String(32))
    duplicate_of_redemption_id = Column(Uuid, ForeignKey("payment_token_redemption.id"))
    rejection_reason = Column(String(255))
    raw_payload_json = Column(Text)
    observed_at = Column(DateTime, nullable=False)
    requested_at = Column(DateTime, server_default=func.now(), nullable=False)
    resolved_at = Column(DateTime)

    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="chk_redemption_amount_positive"),
        CheckConstraint(
            "backend_status IN ('PENDING', 'CONFIRMED', 'REJECTED_DUPLICATE', 'REJECTED_INVALID', 'REJECTED_REVOKED', 'REJECTED_EXPIRED')",
            name="chk_redemption_backend_status",
        ),
        Index("idx_redemption_payment_token_id", "payment_token_id"),
        Index("idx_redemption_observed_at", "observed_at"),
    )


class PaymentStatusReceipt(Base):
    __tablename__ = "payment_status_receipt"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    payment_token_id = Column(Uuid, ForeignKey("payment_token.id"), nullable=False)
    redemption_id = Column(Uuid, ForeignKey("payment_token_redemption.id"))
    tx_id = Column(String(120))
    status = Column(String(20), nullable=False)
    reason_code = Column(String(80))
    signed_by_backend = Column(String(120), nullable=False)
    checked_at = Column(DateTime, nullable=False)
    expires_at = Column(DateTime)
    signature = Column(Text, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE', 'REVOKED', 'SPENT', 'EXPIRED', 'UNKNOWN')",
            name="chk_payment_status_receipt_status",
        ),
        Index("idx_payment_status_receipt_token_checked", "payment_token_id", "checked_at"),
        Index("idx_payment_status_receipt_tx_id", "tx_id"),
    )

    @property
    def issuer(self) -> str:
        return self.signed_by_backend


class ChargeOrderTokenRedemption(Base):
    __tablename__ = "charge_order_token_redemption"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    payment_token_id = Column(Uuid, ForeignKey("payment_token.id"), nullable=False)
    tx_id = Column(String(120), nullable=False, unique=True)
    reference_charge_order_id = Column(String(120), nullable=True)
    usuario_terminal_id = Column(BIGINT, nullable=False)
    terminal_id = Column(BIGINT, nullable=False)
    taquilla_id = Column(BIGINT)
    terminal_device_id = Column(String(100))
    payer_user_id = Column(BIGINT, ForeignKey("usuario.id"))
    payer_device_id = Column(String(100))
    payer_cert_thumbprint = Column(String(150))
    amount_cents = Column(BIGINT, nullable=False)
    currency = Column(String(3), nullable=False, default="BOB")
    source_channel = Column(String(20), nullable=False, default="BLE")
    local_status = Column(String(40), nullable=False)
    local_verification_reason = Column(Text)
    backend_status = Column(String(40), nullable=False, default="PENDING")
    decision_code = Column(String(80))
    token_status_after = Column(String(32))
    rejection_reason = Column(String(255))
    raw_payload_json = Column(Text)
    observed_at = Column(DateTime, nullable=False)
    requested_at = Column(DateTime, server_default=func.now(), nullable=False)
    resolved_at = Column(DateTime)

    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="chk_charge_order_redemption_amount_positive"),
        CheckConstraint(
            "backend_status IN ('PENDING', 'CONFIRMED', 'REJECTED_DUPLICATE', 'REJECTED_INVALID', 'REJECTED_REVOKED', 'REJECTED_EXPIRED')",
            name="chk_charge_order_redemption_backend_status",
        ),
        Index("idx_charge_order_redemption_payment_token_id", "payment_token_id"),
        Index("idx_charge_order_redemption_order_ref", "reference_charge_order_id"),
        Index("idx_charge_order_redemption_terminal_id", "terminal_id"),
    )


class PaymentOutboxEvent(Base):
    """Transactional Outbox para eventos del rail de pagos.

    Patrón "transactional outbox" canonical: cualquier mutación de
    estado del rail de pagos (redeem confirmado, revoke, expire, etc.)
    inserta una fila acá en la **misma transacción** que la mutación
    primaria. Un worker separado (`POST /payment-tokens/outbox/dispatch`)
    lee filas con `published_at IS NULL` y las envía al broker real
    (FCM data-message al cliente para evitar polling, webhook a
    sindicato, etc.).

    Garantías:
      - **Atomicidad**: si la mutación primaria hace rollback, la fila
        del outbox también — no se publican eventos de cambios que
        nunca ocurrieron.
      - **At-least-once**: el worker reintenta hasta que el destino
        confirma. El consumidor del evento debe ser idempotente
        (típicamente por `(event_type, idempotency_key)`).
      - **Orden no garantizado**: si hay dos events para el mismo
        payment_token_id, pueden publicarse fuera de orden. El
        consumidor decide via `created_at` o reaplica el estado más
        reciente del backend.

    Por qué no Pub/Sub directo desde el endpoint:
      - Sin el outbox, un endpoint que primero publica a Pub/Sub y
        luego commit-ea en DB puede dejar el sistema inconsistente si
        la DB falla (event publicado de algo que rollback-eó).
      - Outbox + worker mantiene la consistencia incluso ante crash
        del proceso entre el insert y el dispatch.
    """

    __tablename__ = "payment_outbox"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    # event_type sigue el formato `payment.<verb>` para que un consumidor
    # pueda filtrar por prefix sin parsear payload.
    event_type = Column(String(80), nullable=False)
    # Referencias opcionales para indexar y para que el consumidor
    # (FCM, webhook) sepa a qué device/cliente notificar sin tener que
    # parsear el JSON entero.
    payment_token_id = Column(Uuid, ForeignKey("payment_token.id"))
    tx_id = Column(String(120))
    owner_user_id = Column(BIGINT, ForeignKey("usuario.id"))
    # idempotency_key: si el mismo evento se intenta encolar dos veces
    # (race con UNIQUE en redemption + retry), el segundo INSERT
    # devuelve conflict y se ignora. Default = `{event_type}:{tx_id}`
    # cuando aplica.
    idempotency_key = Column(String(160), nullable=False, unique=True)
    payload_json = Column(Text, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    # published_at = null → pendiente. != null → ya despachado.
    # No usamos un enum "status" para no requerir migración cuando se
    # agregue un estado (failed, scheduled_retry, etc.); el worker
    # versionado decide via las columnas que ya existen.
    published_at = Column(DateTime)
    # last_dispatch_error guarda el mensaje del último fallo del worker
    # para diagnóstico. Truncado a 500 chars.
    last_dispatch_error = Column(String(500))
    dispatch_attempts = Column(Integer, nullable=False, default=0)

    __table_args__ = (
        # Filtra rápido los pendientes (path caliente del worker).
        Index(
            "idx_payment_outbox_pending",
            "created_at",
            postgresql_where=published_at.is_(None),
        ),
        # Permite buscar todos los eventos de un pago para auditoría.
        Index("idx_payment_outbox_payment_token", "payment_token_id"),
        Index("idx_payment_outbox_tx_id", "tx_id"),
    )
