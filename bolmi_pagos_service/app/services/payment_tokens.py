from __future__ import annotations

import hashlib
import json
import logging
import secrets
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from jose import JWTError, jwt
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import Subject
from app.models.models import (
    Billetera,
    ChargeOrderTokenRedemption,
    MovimientoBilletera,
    PaymentStatusReceipt,
    PaymentToken,
    PaymentTokenRedemption,
    PerfilPasajero,
    Usuario,
)
from app.schemas.payment_tokens import (
    ChargeOrderTokenRedeemRequest,
    ChargeOrderTokenRedeemResponse,
    ChargeOrderTokenRedemptionOut,
    IssuerConfigOut,
    PaymentRedemptionStatusResponse,
    PaymentSyncFeedOut,
    PaymentTokenIssueRequest,
    PaymentTokenIssueResponse,
    PaymentTokenListResponse,
    PaymentTokenOut,
    PaymentTokenRedeemRequest,
    PaymentTokenRedeemResponse,
    PaymentTokenRedemptionOut,
    PaymentTokenVerifyRequest,
    PaymentTokenVerifyResponse,
    StatusReceiptOut,
    WalletCreditRequest,
    WalletSummaryOut,
)

settings = get_settings()
logger = logging.getLogger("bolmi_pagos_service")
MONEY_QUANT = Decimal("0.01")

DECISION_TOKEN_READY = "TOKEN_READY"
DECISION_TOKEN_REDEEMED = "TOKEN_REDEEMED"
DECISION_REPLAY_TX = "REDEMPTION_REPLAY_TX"
DECISION_TOKEN_ALREADY_REDEEMED = "TOKEN_ALREADY_REDEEMED"
DECISION_TOKEN_REVOKED = "TOKEN_REVOKED"
DECISION_TOKEN_EXPIRED = "TOKEN_EXPIRED"
DECISION_TOKEN_SIGNATURE_INVALID = "TOKEN_SIGNATURE_INVALID"
DECISION_TOKEN_OWNER_MISMATCH = "TOKEN_OWNER_MISMATCH"
DECISION_TOKEN_AMOUNT_MISMATCH = "TOKEN_AMOUNT_MISMATCH"
DECISION_TOKEN_CURRENCY_MISMATCH = "TOKEN_CURRENCY_MISMATCH"
DECISION_TOKEN_DEVICE_MISMATCH = "TOKEN_DEVICE_MISMATCH"
DECISION_TOKEN_NOT_FOUND = "TOKEN_NOT_FOUND"


def _now() -> datetime:
    return datetime.utcnow()


def _normalize_bs(value: Decimal | float | int) -> Decimal:
    return Decimal(str(value)).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def _bs_to_cents(value: Decimal | float | int) -> int:
    amount = _normalize_bs(value)
    return int((amount * 100).to_integral_value(rounding=ROUND_HALF_UP))


def _cents_to_bs(value: int) -> Decimal:
    return (Decimal(value) / Decimal("100")).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def _signature_piece(compact_jws: str) -> str:
    try:
        return compact_jws.split(".")[2]
    except Exception:
        return compact_jws


def _public_key_fingerprint(public_key_pem: str) -> str:
    return hashlib.sha256(public_key_pem.encode("utf-8")).hexdigest()


def _metadata_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _is_sqlite(db: Session) -> bool:
    return db.bind is not None and db.bind.dialect.name == "sqlite"


def _next_bigint_id(db: Session, model) -> int:
    current = db.query(model).order_by(model.id.desc()).first()
    return int(current.id if current and current.id is not None else 0) + 1


def _status_receipt_out(receipt: Optional[PaymentStatusReceipt]) -> Optional[StatusReceiptOut]:
    if receipt is None:
        return None
    if hasattr(StatusReceiptOut, "model_validate"):
        return StatusReceiptOut.model_validate(receipt)
    return StatusReceiptOut.model_validate(receipt)


def _log_payments_redemption(event: str, **details) -> None:
    logger.info("[BOLMI_PAYMENTS_REDEMPTION] %s %s", event, details)


class PaymentTokenService:
    @staticmethod
    def _assert_client_user(db: Session, user_id: int) -> Usuario:
        user = db.query(Usuario).filter(Usuario.id == user_id).first()
        if not user or (user.estado and user.estado != "ACTIVO"):
            raise HTTPException(status_code=404, detail="Usuario no encontrado")
        profile = db.query(PerfilPasajero).filter(PerfilPasajero.usuario_id == user_id).first()
        if not profile:
            raise HTTPException(
                status_code=403,
                detail="El usuario no tiene perfil pasajero",
            )
        return user

    @staticmethod
    def _ensure_wallet(
        db: Session,
        owner_user_id: int,
        *,
        for_update: bool = False,
    ) -> Billetera:
        # `for_update=True` aplica `SELECT ... FOR UPDATE` sobre la fila
        # de la billetera. Postgres serializa el acceso concurrente: dos
        # requests que intenten descontar/acreditar el mismo wallet al
        # mismo tiempo se ordenan (uno espera al otro). Sin esto, dos
        # `issue_tokens` casi simultáneos podían leer el mismo
        # `saldo_monetario_cents`, calcular `saldo - amount` por separado
        # y ambos commit-ear → balance final inconsistente.
        #
        # En SQLite (tests) el dialect ignora `with_for_update()` y no
        # falla, así que el flag es seguro de pasar siempre.
        query = db.query(Billetera).filter(Billetera.usuario_id == owner_user_id)
        if for_update:
            query = query.with_for_update()
        wallet = query.first()
        if wallet:
            return wallet

        wallet_kwargs = {}
        if _is_sqlite(db):
            wallet_kwargs["id"] = _next_bigint_id(db, Billetera)

        wallet = Billetera(
            usuario_id=owner_user_id,
            tickets=0,
            saldo_monetario_cents=0,
            divisa="BOB",
            estado="ACTIVO",
            fecha_actualizacion=_now(),
            **wallet_kwargs,
        )
        db.add(wallet)
        db.flush()

        bootstrap_cents = max(0, int(settings.DEFAULT_WALLET_BOOTSTRAP_CENTS))
        if bootstrap_cents > 0:
            PaymentTokenService._apply_wallet_delta(
                db=db,
                wallet=wallet,
                movement_type="DEV_CREDIT",
                delta_cents=bootstrap_cents,
                description="Bootstrap de billetera interna Bolmi",
            )
            logger.info(
                "wallet_bootstrap user_id=%s wallet_id=%s delta_cents=%s",
                owner_user_id,
                wallet.id,
                bootstrap_cents,
            )

        return wallet

    @staticmethod
    def _apply_wallet_delta(
        db: Session,
        wallet: Billetera,
        movement_type: str,
        delta_cents: int,
        description: str,
    ) -> MovimientoBilletera:
        saldo_antes = int(wallet.saldo_monetario_cents or 0)
        saldo_despues = saldo_antes + int(delta_cents)
        if saldo_despues < 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Saldo backend insuficiente",
            )

        wallet.saldo_monetario_cents = saldo_despues
        wallet.fecha_actualizacion = _now()

        movement_kwargs = {}
        if _is_sqlite(db):
            movement_kwargs["id"] = _next_bigint_id(db, MovimientoBilletera)

        movement = MovimientoBilletera(
            tipo=movement_type,
            delta_tickets=0,
            delta_monetario_cents=delta_cents,
            tickets_antes=int(wallet.tickets or 0),
            tickets_despues=int(wallet.tickets or 0),
            saldo_antes_cents=saldo_antes,
            saldo_despues_cents=saldo_despues,
            descripcion=description[:255],
            billetera_id=wallet.id,
            **movement_kwargs,
        )
        db.add(movement)
        db.flush()
        return movement

    @staticmethod
    def _issue_token_payload(
        *,
        token_id: UUID,
        owner_user_id: int,
        amount_bs: Decimal,
        amount_cents: int,
        currency: str,
        issued_at: datetime,
        expires_at: datetime,
        nonce_or_serial: str,
        device_binding: Optional[str],
        app_identifier: Optional[str],
        reference_charge_order_id: Optional[str],
        kind: str,
        max_redemptions: int,
        revocable: bool,
    ) -> dict:
        payload = {
            "iss": settings.PAYMENT_TOKEN_ISSUER,
            "sub": str(owner_user_id),
            "jti": str(token_id),
            "kind": kind,
            "version": 1,
            "owner_user_id": owner_user_id,
            "amount_bs": float(amount_bs),
            "amount_cents": amount_cents,
            "currency": currency,
            "issued_at": issued_at.isoformat(),
            "expires_at": expires_at.isoformat(),
            "iat": int(issued_at.timestamp()),
            "exp": int(expires_at.timestamp()),
            "nonce_or_serial": nonce_or_serial,
            "issuer": settings.PAYMENT_TOKEN_ISSUER,
            "issuer_key_id": settings.PAYMENT_TOKEN_KEY_ID,
            "device_binding": device_binding,
            "app_identifier": app_identifier,
            "reference_charge_order_id": reference_charge_order_id,
            "max_redemptions": max_redemptions,
            "revocable": revocable,
        }
        payload["metadata_hash"] = _metadata_hash(payload)
        return payload

    @staticmethod
    def _sign_payload(payload: dict) -> str:
        headers = {
            "kid": settings.PAYMENT_TOKEN_KEY_ID,
            "typ": "JWT",
            "alg": settings.JWT_ALGORITHM,
        }
        return jwt.encode(
            payload,
            settings.payment_private_key_pem,
            algorithm=settings.JWT_ALGORITHM,
            headers=headers,
        )

    @staticmethod
    def _decode_token_signature(compact_jws: str) -> dict:
        return jwt.decode(
            compact_jws,
            settings.payment_public_key_pem,
            algorithms=[settings.JWT_ALGORITHM],
            issuer=settings.PAYMENT_TOKEN_ISSUER,
        )

    @staticmethod
    def _build_status_receipt(
        *,
        payment_token_id: UUID,
        tx_id: Optional[str],
        status_value: str,
        checked_at: datetime,
        expires_at: Optional[datetime],
        reason_code: Optional[str] = None,
    ) -> PaymentStatusReceipt:
        receipt_payload = {
            "iss": settings.PAYMENT_TOKEN_ISSUER,
            "sub": str(payment_token_id),
            "payment_token_id": str(payment_token_id),
            "tx_id": tx_id,
            "status": status_value,
            "reason_code": reason_code,
            "issuer": settings.PAYMENT_TOKEN_ISSUER,
            "checked_at": checked_at.isoformat(),
            "expires_at": expires_at.isoformat() if expires_at else None,
            "iat": int(checked_at.timestamp()),
            "kind": "payment_status_receipt",
        }
        if expires_at:
            receipt_payload["exp"] = int(expires_at.timestamp())

        signature = PaymentTokenService._sign_payload(receipt_payload)
        return PaymentStatusReceipt(
            payment_token_id=payment_token_id,
            tx_id=tx_id,
            status=status_value,
            reason_code=reason_code,
            signed_by_backend=settings.PAYMENT_TOKEN_ISSUER,
            checked_at=checked_at,
            expires_at=expires_at,
            signature=signature,
        )

    @staticmethod
    def _latest_status_receipt(
        db: Session,
        payment_token_id: UUID,
    ) -> Optional[PaymentStatusReceipt]:
        return (
            db.query(PaymentStatusReceipt)
            .filter(PaymentStatusReceipt.payment_token_id == payment_token_id)
            .order_by(PaymentStatusReceipt.checked_at.desc())
            .first()
        )

    @staticmethod
    def _latest_redemption(
        db: Session,
        payment_token_id: UUID,
    ) -> Optional[PaymentTokenRedemption]:
        return (
            db.query(PaymentTokenRedemption)
            .filter(PaymentTokenRedemption.payment_token_id == payment_token_id)
            .order_by(PaymentTokenRedemption.requested_at.desc())
            .first()
        )

    @staticmethod
    def _latest_charge_order_redemption(
        db: Session,
        payment_token_id: UUID,
    ) -> Optional[ChargeOrderTokenRedemption]:
        return (
            db.query(ChargeOrderTokenRedemption)
            .filter(ChargeOrderTokenRedemption.payment_token_id == payment_token_id)
            .order_by(ChargeOrderTokenRedemption.requested_at.desc())
            .first()
        )

    @staticmethod
    def _matching_redemption(
        db: Session,
        payment_token_id: UUID,
        tx_id: Optional[str],
    ) -> Optional[PaymentTokenRedemption]:
        if not tx_id:
            return None
        return (
            db.query(PaymentTokenRedemption)
            .filter(
                PaymentTokenRedemption.payment_token_id == payment_token_id,
                PaymentTokenRedemption.tx_id == tx_id,
            )
            .first()
        )

    @staticmethod
    def _matching_charge_order_redemption(
        db: Session,
        payment_token_id: UUID,
        tx_id: Optional[str],
    ) -> Optional[ChargeOrderTokenRedemption]:
        if not tx_id:
            return None
        return (
            db.query(ChargeOrderTokenRedemption)
            .filter(
                ChargeOrderTokenRedemption.payment_token_id == payment_token_id,
                ChargeOrderTokenRedemption.tx_id == tx_id,
            )
            .first()
        )

    @staticmethod
    def _latest_any_redemption(
        db: Session,
        payment_token_id: UUID,
    ) -> Optional[Any]:
        latest_transport = PaymentTokenService._latest_redemption(db, payment_token_id)
        latest_terminal = PaymentTokenService._latest_charge_order_redemption(db, payment_token_id)
        if latest_transport is None:
            return latest_terminal
        if latest_terminal is None:
            return latest_transport
        if latest_transport.requested_at >= latest_terminal.requested_at:
            return latest_transport
        return latest_terminal

    @staticmethod
    def _matching_any_redemption(
        db: Session,
        payment_token_id: UUID,
        tx_id: Optional[str],
    ) -> Optional[Any]:
        return PaymentTokenService._matching_redemption(
            db,
            payment_token_id,
            tx_id,
        ) or PaymentTokenService._matching_charge_order_redemption(db, payment_token_id, tx_id)

    @staticmethod
    def _payment_redemption_out(
        redemption: Optional[PaymentTokenRedemption],
        *,
        idempotent_replay: bool = False,
    ) -> Optional[PaymentTokenRedemptionOut]:
        if redemption is None:
            return None
        return PaymentTokenRedemptionOut(
            redemption_id=redemption.id,
            payment_token_id=redemption.payment_token_id,
            tx_id=redemption.tx_id,
            redemption_channel="TRANSPORT",
            backend_status=redemption.backend_status,
            decision_code=redemption.decision_code,
            token_status_after=redemption.token_status_after,
            duplicate_of_redemption_id=redemption.duplicate_of_redemption_id,
            rejection_reason=redemption.rejection_reason,
            requested_at=redemption.requested_at,
            resolved_at=redemption.resolved_at,
            idempotent_replay=idempotent_replay,
        )

    @staticmethod
    def _generic_payment_redemption_out(
        redemption: Optional[Any],
        *,
        idempotent_replay: bool = False,
    ) -> Optional[PaymentTokenRedemptionOut]:
        if redemption is None:
            return None
        if isinstance(redemption, PaymentTokenRedemption):
            return PaymentTokenService._payment_redemption_out(
                redemption,
                idempotent_replay=idempotent_replay,
            )
        return PaymentTokenRedemptionOut(
            redemption_id=redemption.id,
            payment_token_id=redemption.payment_token_id,
            tx_id=redemption.tx_id,
            redemption_channel="TERMINAL",
            backend_status=redemption.backend_status,
            decision_code=redemption.decision_code,
            token_status_after=redemption.token_status_after,
            duplicate_of_redemption_id=None,
            rejection_reason=redemption.rejection_reason,
            requested_at=redemption.requested_at,
            resolved_at=redemption.resolved_at,
            idempotent_replay=idempotent_replay,
        )

    @staticmethod
    def _charge_order_redemption_out(
        redemption: Optional[ChargeOrderTokenRedemption],
        *,
        idempotent_replay: bool = False,
    ) -> Optional[ChargeOrderTokenRedemptionOut]:
        if redemption is None:
            return None
        return ChargeOrderTokenRedemptionOut(
            redemption_id=redemption.id,
            payment_token_id=redemption.payment_token_id,
            tx_id=redemption.tx_id,
            reference_charge_order_id=redemption.reference_charge_order_id,
            usuario_terminal_id=redemption.usuario_terminal_id,
            terminal_id=redemption.terminal_id,
            taquilla_id=redemption.taquilla_id,
            backend_status=redemption.backend_status,
            decision_code=redemption.decision_code,
            token_status_after=redemption.token_status_after,
            rejection_reason=redemption.rejection_reason,
            requested_at=redemption.requested_at,
            resolved_at=redemption.resolved_at,
            idempotent_replay=idempotent_replay,
        )

    @staticmethod
    def _first_confirmed_redemption_tx(
        db: Session,
        payment_token_id: UUID,
    ) -> Optional[str]:
        first_transport = (
            db.query(PaymentTokenRedemption)
            .filter(
                PaymentTokenRedemption.payment_token_id == payment_token_id,
                PaymentTokenRedemption.backend_status == "CONFIRMED",
            )
            .order_by(PaymentTokenRedemption.requested_at.asc())
            .first()
        )
        first_terminal = (
            db.query(ChargeOrderTokenRedemption)
            .filter(
                ChargeOrderTokenRedemption.payment_token_id == payment_token_id,
                ChargeOrderTokenRedemption.backend_status == "CONFIRMED",
            )
            .order_by(ChargeOrderTokenRedemption.requested_at.asc())
            .first()
        )
        if first_transport is None and first_terminal is None:
            return None
        if first_transport is None:
            return first_terminal.tx_id
        if first_terminal is None:
            return first_transport.tx_id
        if first_transport.requested_at <= first_terminal.requested_at:
            return first_transport.tx_id
        return first_terminal.tx_id

    @staticmethod
    def _redemption_backend_status(redemption: Optional[Any]) -> Optional[str]:
        return getattr(redemption, "backend_status", None) if redemption is not None else None

    @staticmethod
    def _redemption_tx_id(redemption: Optional[Any]) -> Optional[str]:
        return getattr(redemption, "tx_id", None) if redemption is not None else None

    @staticmethod
    def _recommended_conductor_status(redemption: PaymentTokenRedemption) -> str:
        return "REMOTE_CONFIRMED" if redemption.backend_status == "CONFIRMED" else "REMOTE_REJECTED"

    @staticmethod
    def _recommended_terminal_status(redemption: ChargeOrderTokenRedemption) -> str:
        return "REMOTE_CONFIRMED" if redemption.backend_status == "CONFIRMED" else "REMOTE_REJECTED"

    @staticmethod
    def _recommended_client_status(
        token: Optional[PaymentToken],
        matching_redemption: Optional[Any],
        latest_redemption: Optional[Any],
        tx_id: Optional[str] = None,
    ) -> str:
        if matching_redemption is not None:
            return (
                "REMOTE_CONFIRMED"
                if PaymentTokenService._redemption_backend_status(matching_redemption) == "CONFIRMED"
                else "REMOTE_REJECTED"
            )
        if tx_id and latest_redemption is not None and PaymentTokenService._redemption_tx_id(latest_redemption) != tx_id:
            if token is None:
                return "REMOTE_REJECTED"
            if token.status in {"SPENT", "REVOKED", "EXPIRED"}:
                return "REMOTE_REJECTED"
        if latest_redemption is not None:
            reference = latest_redemption
            return (
                "REMOTE_CONFIRMED"
                if PaymentTokenService._redemption_backend_status(reference) == "CONFIRMED"
                else "REMOTE_REJECTED"
            )
        if token is None:
            return "REMOTE_REJECTED"
        if token.status in {"REVOKED", "EXPIRED"}:
            return "REMOTE_REJECTED"
        if token.status == "SPENT":
            return "REMOTE_CONFIRMED"
        return "PENDING_REMOTE_CONFIRMATION"

    @staticmethod
    def _decision_to_backend_status(decision_code: str) -> str:
        if decision_code == DECISION_TOKEN_ALREADY_REDEEMED:
            return "REJECTED_DUPLICATE"
        if decision_code == DECISION_TOKEN_REVOKED:
            return "REJECTED_REVOKED"
        if decision_code == DECISION_TOKEN_EXPIRED:
            return "REJECTED_EXPIRED"
        return "REJECTED_INVALID"

    @staticmethod
    def _receipt_status_for_decision(token: PaymentToken, decision_code: str) -> str:
        if decision_code == DECISION_TOKEN_ALREADY_REDEEMED or token.status == "SPENT":
            return "SPENT"
        if decision_code == DECISION_TOKEN_REVOKED or token.status == "REVOKED":
            return "REVOKED"
        if decision_code == DECISION_TOKEN_EXPIRED or token.status == "EXPIRED":
            return "EXPIRED"
        return "UNKNOWN"

    @staticmethod
    def _receipt_status_for_verification(
        token: PaymentToken,
        decision_code: str,
        recommended_client_status: Optional[str],
    ) -> str:
        if decision_code == DECISION_TOKEN_READY and recommended_client_status == "PENDING_REMOTE_CONFIRMATION":
            return "ACTIVE"
        return PaymentTokenService._receipt_status_for_decision(token, decision_code)

    @staticmethod
    def _receipt_expiry_for_status(
        token: PaymentToken,
        receipt_status: str,
    ) -> Optional[datetime]:
        if receipt_status == "ACTIVE":
            return token.expires_at
        return None

    @staticmethod
    def _validate_claims_against_request(
        token: PaymentToken,
        claims: dict,
        payload: PaymentTokenVerifyRequest,
    ) -> tuple[bool, str, str]:
        if token.status == "REVOKED":
            return False, DECISION_TOKEN_REVOKED, "payment_token revocado"
        if token.status == "EXPIRED":
            return False, DECISION_TOKEN_EXPIRED, "payment_token expirado"
        if token.status == "SPENT":
            return False, DECISION_TOKEN_ALREADY_REDEEMED, "payment_token ya redimido"

        if payload.amount_bs is not None:
            if int(claims.get("amount_cents", -1)) != _bs_to_cents(payload.amount_bs):
                return (
                    False,
                    DECISION_TOKEN_AMOUNT_MISMATCH,
                    "amount del payment_token no coincide con el cobro esperado",
                )

        if payload.currency is not None:
            if claims.get("currency") != payload.currency:
                return (
                    False,
                    DECISION_TOKEN_CURRENCY_MISMATCH,
                    "currency del payment_token no coincide con el contexto esperado",
                )

        if payload.payer_user_id is not None:
            owner_value = claims.get("owner_user_id") or claims.get("sub")
            if str(owner_value) != str(payload.payer_user_id):
                return (
                    False,
                    DECISION_TOKEN_OWNER_MISMATCH,
                    "owner_user_id del payment_token no coincide con el pasajero esperado",
                )

        if payload.payer_device_id is not None:
            device_binding = claims.get("device_binding")
            if device_binding and str(device_binding) != str(payload.payer_device_id):
                return (
                    False,
                    DECISION_TOKEN_DEVICE_MISMATCH,
                    "device_binding del payment_token no coincide con el dispositivo esperado",
                )

        return True, DECISION_TOKEN_READY, "payment_token firmado y vigente"

    @staticmethod
    def _build_verify_response(
        db: Session,
        *,
        valid: bool,
        reason: str,
        decision_code: str,
        token: Optional[PaymentToken],
        latest_receipt: Optional[PaymentStatusReceipt],
        latest_redemption: Optional[Any],
        matching_redemption: Optional[Any],
        requested_tx_id: Optional[str] = None,
    ) -> PaymentTokenVerifyResponse:
        return PaymentTokenVerifyResponse(
            valid=valid,
            reason=reason,
            decision_code=decision_code,
            recommended_client_status=PaymentTokenService._recommended_client_status(
                token,
                matching_redemption,
                latest_redemption,
                requested_tx_id,
            ),
            token=PaymentTokenService._payment_token_out(db, token, latest_receipt) if token else None,
            latest_status_receipt=_status_receipt_out(latest_receipt),
            latest_redemption=PaymentTokenService._generic_payment_redemption_out(latest_redemption),
            matching_redemption=PaymentTokenService._generic_payment_redemption_out(matching_redemption),
        )

    @staticmethod
    def _reason_for_redemption_status(redemption: Any) -> str:
        if PaymentTokenService._redemption_backend_status(redemption) == "CONFIRMED":
            return f"payment_token redimido por tx_id={PaymentTokenService._redemption_tx_id(redemption)}"
        return getattr(redemption, "rejection_reason", None) or "payment_token rechazado por backend"

    @staticmethod
    def _expire_token_if_needed(db: Session, token: PaymentToken) -> PaymentToken:
        if token.status in {"SPENT", "REVOKED", "EXPIRED"}:
            return token
        if token.expires_at >= _now():
            return token

        token.status = "EXPIRED"
        token.status_hint = "EXPIRED"
        token.updated_at = _now()

        if token.revocable and token.released_movement_id is None:
            # FOR UPDATE en el path de expiración: estamos por devolver
            # saldo (`TOKEN_RELEASE`). Si un issue concurrente para el
            # mismo billetera_id corre en paralelo, este lock garantiza
            # que ambos vean estado consistente.
            wallet = (
                db.query(Billetera)
                .filter(Billetera.id == token.billetera_id)
                .with_for_update()
                .first()
            )
            if wallet:
                movement = PaymentTokenService._apply_wallet_delta(
                    db=db,
                    wallet=wallet,
                    movement_type="TOKEN_RELEASE",
                    delta_cents=int(token.amount_cents),
                    description=f"Liberacion por expiracion token {token.id}",
                )
                token.released_movement_id = movement.id

        receipt = PaymentTokenService._build_status_receipt(
            payment_token_id=token.id,
            tx_id=None,
            status_value="EXPIRED",
            checked_at=_now(),
            expires_at=None,
            reason_code=DECISION_TOKEN_EXPIRED,
        )
        db.add(receipt)
        db.flush()
        return token

    @staticmethod
    def _wallet_summary(db: Session, wallet: Billetera) -> WalletSummaryOut:
        active_tokens = (
            db.query(PaymentToken)
            .filter(
                PaymentToken.owner_user_id == wallet.usuario_id,
                PaymentToken.status == "ISSUED",
            )
            .all()
        )
        active_cents = sum(int(item.amount_cents or 0) for item in active_tokens)
        return WalletSummaryOut(
            wallet_id=wallet.id,
            owner_user_id=wallet.usuario_id,
            currency=wallet.divisa,
            available_balance_bs=_cents_to_bs(int(wallet.saldo_monetario_cents or 0)),
            active_tokens_count=len(active_tokens),
            active_tokens_amount_bs=_cents_to_bs(active_cents),
        )

    @staticmethod
    def _payment_token_out(
        db: Session,
        token: PaymentToken,
        latest_receipt: Optional[PaymentStatusReceipt] = None,
    ) -> PaymentTokenOut:
        latest_receipt = latest_receipt or PaymentTokenService._latest_status_receipt(db, token.id)
        return PaymentTokenOut(
            payment_token_id=token.id,
            owner_user_id=int(token.owner_user_id),
            amount_bs=_cents_to_bs(int(token.amount_cents)),
            currency=token.currency,
            issued_at=token.issued_at,
            expires_at=token.expires_at,
            nonce_or_serial=token.nonce_or_serial,
            issuer=token.issuer,
            issuer_key_id=token.issuer_key_id,
            signature=token.token_signature,
            signed_token=token.token_jws,
            status_hint=token.status_hint,
            kind=token.kind,
            version=int(token.version),
            device_binding=token.device_binding,
            app_identifier=token.app_identifier,
            reference_charge_order_id=token.reference_charge_order_id,
            max_redemptions=int(token.max_redemptions),
            revocable=bool(token.revocable),
            metadata_hash=token.metadata_hash,
            latest_status_receipt=_status_receipt_out(latest_receipt),
        )

    @staticmethod
    def issue_tokens(
        db: Session,
        subject: Subject,
        payload: PaymentTokenIssueRequest,
    ) -> PaymentTokenIssueResponse:
        PaymentTokenService._assert_client_user(db, subject.user_id)
        # for_update=True: el flujo va a descontar saldo más abajo. Sin
        # el lock pesimista, dos issues concurrentes para el mismo
        # `usuario_id` podrían leer el mismo saldo y commit-ear ambos →
        # doble descuento (o saldo negativo).
        wallet = PaymentTokenService._ensure_wallet(
            db, subject.user_id, for_update=True
        )

        if payload.currency != "BOB":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Solo se soporta BOB en esta etapa",
            )

        ttl_seconds = min(
            payload.ttl_seconds or settings.PAYMENT_TOKEN_TTL_SECONDS,
            settings.PAYMENT_TOKEN_MAX_TTL_SECONDS,
        )
        amount_bs = _normalize_bs(payload.amount_bs)
        amount_cents = _bs_to_cents(amount_bs)
        total_required_cents = amount_cents * int(payload.count)
        if int(wallet.saldo_monetario_cents or 0) < total_required_cents:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Saldo backend insuficiente para emitir token",
            )

        now = _now()
        items: list[PaymentTokenOut] = []
        try:
            for _ in range(payload.count):
                token_id = uuid4()
                nonce_or_serial = secrets.token_urlsafe(24)
                expires_at = now + timedelta(seconds=ttl_seconds)
                device_binding = subject.device_id if payload.bind_to_device else None
                app_identifier = payload.app_identifier or subject.app_id

                signed_payload = PaymentTokenService._issue_token_payload(
                    token_id=token_id,
                    owner_user_id=subject.user_id,
                    amount_bs=amount_bs,
                    amount_cents=amount_cents,
                    currency=payload.currency,
                    issued_at=now,
                    expires_at=expires_at,
                    nonce_or_serial=nonce_or_serial,
                    device_binding=device_binding,
                    app_identifier=app_identifier,
                    reference_charge_order_id=payload.reference_charge_order_id,
                    kind=payload.kind,
                    max_redemptions=payload.max_redemptions,
                    revocable=payload.revocable,
                )
                compact_jws = PaymentTokenService._sign_payload(signed_payload)

                movement = PaymentTokenService._apply_wallet_delta(
                    db=db,
                    wallet=wallet,
                    movement_type="TOKEN_ISSUE",
                    delta_cents=-amount_cents,
                    description=f"Reserva para payment_token {token_id}",
                )
                token = PaymentToken(
                    id=token_id,
                    owner_user_id=subject.user_id,
                    billetera_id=wallet.id,
                    amount_cents=amount_cents,
                    currency=payload.currency,
                    kind=payload.kind,
                    version=int(signed_payload["version"]),
                    nonce_or_serial=nonce_or_serial,
                    issuer=settings.PAYMENT_TOKEN_ISSUER,
                    issuer_key_id=settings.PAYMENT_TOKEN_KEY_ID,
                    app_identifier=app_identifier,
                    device_binding=device_binding,
                    reference_charge_order_id=payload.reference_charge_order_id,
                    max_redemptions=payload.max_redemptions,
                    redemption_count=0,
                    revocable=payload.revocable,
                    metadata_hash=signed_payload["metadata_hash"],
                    token_jws=compact_jws,
                    token_signature=_signature_piece(compact_jws),
                    status="ISSUED",
                    status_hint="ISSUED",
                    issued_at=now,
                    expires_at=expires_at,
                    reserved_movement_id=movement.id,
                    updated_at=now,
                )
                db.add(token)
                db.flush()
                receipt = PaymentTokenService._build_status_receipt(
                    payment_token_id=token.id,
                    tx_id=None,
                    status_value="ACTIVE",
                    checked_at=now,
                    expires_at=expires_at,
                    reason_code=DECISION_TOKEN_READY,
                )
                db.add(receipt)
                db.flush()
                items.append(
                    PaymentTokenService._payment_token_out(
                        db,
                        token,
                        latest_receipt=receipt,
                    )
                )

            db.commit()
        except Exception:
            db.rollback()
            raise

        db.refresh(wallet)
        logger.info(
            "payment_token_issue owner_user_id=%s count=%s amount_cents=%s wallet_id=%s",
            subject.user_id,
            payload.count,
            amount_cents,
            wallet.id,
        )
        return PaymentTokenIssueResponse(
            wallet=PaymentTokenService._wallet_summary(db, wallet),
            items=items,
        )

    @staticmethod
    def list_tokens(
        db: Session,
        subject: Subject,
    ) -> PaymentTokenListResponse:
        PaymentTokenService._assert_client_user(db, subject.user_id)
        wallet = PaymentTokenService._ensure_wallet(db, subject.user_id)
        tokens = (
            db.query(PaymentToken)
            .filter(PaymentToken.owner_user_id == subject.user_id)
            .order_by(PaymentToken.issued_at.desc())
            .all()
        )

        for token in tokens:
            PaymentTokenService._expire_token_if_needed(db, token)
        db.commit()

        refreshed_tokens = (
            db.query(PaymentToken)
            .filter(PaymentToken.owner_user_id == subject.user_id)
            .order_by(PaymentToken.issued_at.desc())
            .all()
        )
        items = [
            PaymentTokenService._payment_token_out(db, token)
            for token in refreshed_tokens
        ]
        return PaymentTokenListResponse(
            wallet=PaymentTokenService._wallet_summary(db, wallet),
            items=items,
        )

    @staticmethod
    def get_token_for_owner(
        db: Session,
        subject: Subject,
        token_id: UUID,
    ) -> PaymentTokenOut:
        token = (
            db.query(PaymentToken)
            .filter(
                PaymentToken.id == token_id,
                PaymentToken.owner_user_id == subject.user_id,
            )
            .first()
        )
        if not token:
            raise HTTPException(status_code=404, detail="payment_token no encontrado")
        PaymentTokenService._expire_token_if_needed(db, token)
        db.commit()
        return PaymentTokenService._payment_token_out(db, token)

    @staticmethod
    def revoke_token(
        db: Session,
        subject: Subject,
        token_id: UUID,
        reason: str,
    ) -> PaymentTokenOut:
        token = (
            db.query(PaymentToken)
            .filter(
                PaymentToken.id == token_id,
                PaymentToken.owner_user_id == subject.user_id,
            )
            .first()
        )
        if not token:
            raise HTTPException(status_code=404, detail="payment_token no encontrado")

        PaymentTokenService._expire_token_if_needed(db, token)
        if token.status == "SPENT":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="El token ya fue consumido",
            )
        if token.status in {"REVOKED", "EXPIRED"}:
            return PaymentTokenService._payment_token_out(db, token)
        if not token.revocable:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="El token no es revocable",
            )

        # FOR UPDATE en revoke: estamos por mover saldo. Lock pesimista
        # cubre race entre revoke y issue/redeem para la misma billetera.
        wallet = (
            db.query(Billetera)
            .filter(Billetera.id == token.billetera_id)
            .with_for_update()
            .first()
        )
        if not wallet:
            raise HTTPException(status_code=500, detail="Billetera no encontrada")

        movement = PaymentTokenService._apply_wallet_delta(
            db=db,
            wallet=wallet,
            movement_type="TOKEN_RELEASE",
            delta_cents=int(token.amount_cents),
            description=f"Liberacion por revocacion token {token.id}",
        )

        now = _now()
        token.status = "REVOKED"
        token.status_hint = "REVOKED"
        token.revoked_at = now
        token.revocation_reason = reason
        token.released_movement_id = movement.id
        token.updated_at = now

        receipt = PaymentTokenService._build_status_receipt(
            payment_token_id=token.id,
            tx_id=None,
            status_value="REVOKED",
            checked_at=now,
            expires_at=None,
            reason_code=DECISION_TOKEN_REVOKED,
        )
        db.add(receipt)

        # Outbox event: payment.token.revoked.
        # Atomicidad: si el commit rollback, el evento también se va.
        from app.services.payment_outbox import emit_payment_event
        emit_payment_event(
            db,
            event_type="payment.token.revoked",
            payment_token_id=token.id,
            owner_user_id=int(token.owner_user_id),
            payload={
                "reason": reason,
                "released_amount_cents": int(token.amount_cents),
                "currency": token.currency,
            },
        )

        db.commit()

        logger.info(
            "payment_token_revoke token_id=%s owner_user_id=%s reason=%s",
            token.id,
            subject.user_id,
            reason,
        )
        return PaymentTokenService._payment_token_out(db, token, latest_receipt=receipt)

    @staticmethod
    def verify_token(
        db: Session,
        payload: PaymentTokenVerifyRequest,
    ) -> PaymentTokenVerifyResponse:
        token: Optional[PaymentToken] = None
        claims = None

        # Anotación OTel: el polling del cliente sobre /status pasa
        # `tx_id` en query string. Con esto, todos los polls del mismo
        # pago aparecen agrupados en Cloud Trace por bolmi.tx_id.
        try:
            from app.core.telemetry import annotate_span_with_tx
            annotate_span_with_tx(payload.tx_id)
        except Exception:
            pass

        _log_payments_redemption(
            "status_lookup",
            payment_token_id=str(payload.payment_token_id) if payload.payment_token_id else None,
            tx_id=payload.tx_id,
            has_signed_token=bool(payload.signed_token),
        )

        if payload.payment_token_id is not None:
            token = db.query(PaymentToken).filter(PaymentToken.id == payload.payment_token_id).first()
        if token is None and payload.signed_token:
            try:
                claims = PaymentTokenService._decode_token_signature(payload.signed_token)
            except JWTError:
                claims = None
            except Exception:
                claims = None
            if claims is not None:
                token_id = claims.get("jti")
                if token_id:
                    token = db.query(PaymentToken).filter(PaymentToken.id == token_id).first()

        if token is None:
            response = PaymentTokenVerifyResponse(
                valid=False,
                reason="payment_token no encontrado",
                decision_code=DECISION_TOKEN_NOT_FOUND,
                recommended_client_status="REMOTE_REJECTED",
            )
            _log_payments_redemption(
                "status_response",
                payment_token_id=str(payload.payment_token_id) if payload.payment_token_id else None,
                tx_id=payload.tx_id,
                valid=response.valid,
                decision_code=response.decision_code,
                recommended_client_status=response.recommended_client_status,
                backend_status=None,
                token_status_hint=None,
            )
            return response

        PaymentTokenService._expire_token_if_needed(db, token)
        db.commit()

        latest_receipt = PaymentTokenService._latest_status_receipt(db, token.id)
        latest_redemption = PaymentTokenService._latest_any_redemption(db, token.id)
        matching_redemption = PaymentTokenService._matching_any_redemption(db, token.id, payload.tx_id)

        if matching_redemption is not None and matching_redemption.backend_status != "PENDING":
            response = PaymentTokenService._build_verify_response(
                db,
                valid=matching_redemption.backend_status == "CONFIRMED",
                reason=PaymentTokenService._reason_for_redemption_status(matching_redemption),
                decision_code=matching_redemption.decision_code
                or (
                    DECISION_TOKEN_REDEEMED
                    if matching_redemption.backend_status == "CONFIRMED"
                    else DECISION_TOKEN_ALREADY_REDEEMED
                ),
                token=token,
                latest_receipt=latest_receipt,
                latest_redemption=latest_redemption,
                matching_redemption=matching_redemption,
                requested_tx_id=payload.tx_id,
            )
            _log_payments_redemption(
                "status_response",
                payment_token_id=str(token.id),
                tx_id=payload.tx_id,
                valid=response.valid,
                decision_code=response.decision_code,
                recommended_client_status=response.recommended_client_status,
                backend_status=matching_redemption.backend_status,
                token_status_hint=token.status_hint,
            )
            return response

        if claims is None:
            try:
                claims = PaymentTokenService._decode_token_signature(payload.signed_token or token.token_jws)
            except JWTError as exc:
                response = PaymentTokenService._build_verify_response(
                    db,
                    valid=False,
                    reason=f"Token firmado invalido: {exc}",
                    decision_code=DECISION_TOKEN_SIGNATURE_INVALID,
                    token=token,
                    latest_receipt=latest_receipt,
                    latest_redemption=latest_redemption,
                    matching_redemption=matching_redemption,
                    requested_tx_id=payload.tx_id,
                )
                _log_payments_redemption(
                    "status_response",
                    payment_token_id=str(token.id),
                    tx_id=payload.tx_id,
                    valid=response.valid,
                    decision_code=response.decision_code,
                    recommended_client_status=response.recommended_client_status,
                    backend_status=matching_redemption.backend_status if matching_redemption else None,
                    token_status_hint=token.status_hint,
                )
                return response

        valid, decision_code, reason = PaymentTokenService._validate_claims_against_request(
            token,
            claims,
            payload,
        )
        response = PaymentTokenService._build_verify_response(
            db,
            valid=valid,
            reason=reason,
            decision_code=decision_code,
            token=token,
            latest_receipt=latest_receipt,
            latest_redemption=latest_redemption,
            matching_redemption=matching_redemption,
            requested_tx_id=payload.tx_id,
        )
        _log_payments_redemption(
            "status_response",
            payment_token_id=str(token.id),
            tx_id=payload.tx_id,
            valid=response.valid,
            decision_code=response.decision_code,
            recommended_client_status=response.recommended_client_status,
            backend_status=matching_redemption.backend_status if matching_redemption else None,
            token_status_hint=token.status_hint,
        )
        return response

    @staticmethod
    def _build_redeem_response(
        db: Session,
        *,
        token: Optional[PaymentToken],
        redemption: PaymentTokenRedemption,
        receipt: Optional[PaymentStatusReceipt],
        decision_code: str,
        idempotent_replay: bool = False,
    ) -> PaymentTokenRedeemResponse:
        recommended_conductor_status = PaymentTokenService._recommended_conductor_status(redemption)
        recommended_client_status = (
            "REMOTE_CONFIRMED" if redemption.backend_status == "CONFIRMED" else "REMOTE_REJECTED"
        )
        return PaymentTokenRedeemResponse(
            recommended_conductor_status=recommended_conductor_status,
            recommended_client_status=recommended_client_status,
            decision_code=decision_code,
            token=PaymentTokenService._payment_token_out(db, token, latest_receipt=receipt) if token else None,
            redemption=PaymentTokenService._payment_redemption_out(
                redemption,
                idempotent_replay=idempotent_replay,
            ),
            status_receipt=_status_receipt_out(receipt),
        )

    @staticmethod
    def _build_charge_order_redeem_response(
        db: Session,
        *,
        token: Optional[PaymentToken],
        redemption: ChargeOrderTokenRedemption,
        receipt: Optional[PaymentStatusReceipt],
        decision_code: str,
        idempotent_replay: bool = False,
    ) -> ChargeOrderTokenRedeemResponse:
        recommended_terminal_status = PaymentTokenService._recommended_terminal_status(redemption)
        recommended_client_status = (
            "REMOTE_CONFIRMED" if redemption.backend_status == "CONFIRMED" else "REMOTE_REJECTED"
        )
        return ChargeOrderTokenRedeemResponse(
            recommended_terminal_status=recommended_terminal_status,
            recommended_client_status=recommended_client_status,
            decision_code=decision_code,
            token=PaymentTokenService._payment_token_out(db, token, latest_receipt=receipt) if token else None,
            redemption=PaymentTokenService._charge_order_redemption_out(
                redemption,
                idempotent_replay=idempotent_replay,
            ),
            status_receipt=_status_receipt_out(receipt),
        )

    @staticmethod
    def issue_status_receipt(
        db: Session,
        token_id: UUID,
        tx_id: Optional[str],
    ) -> StatusReceiptOut:
        verify_response = PaymentTokenService.verify_token(
            db,
            PaymentTokenVerifyRequest(payment_token_id=token_id, tx_id=tx_id),
        )
        if verify_response.token is None:
            raise HTTPException(status_code=404, detail="payment_token no encontrado")

        token = db.query(PaymentToken).filter(PaymentToken.id == token_id).first()
        if token is None:
            raise HTTPException(status_code=404, detail="payment_token no encontrado")

        reference_redemption = verify_response.matching_redemption or verify_response.latest_redemption
        receipt_tx_id = tx_id or (reference_redemption.tx_id if reference_redemption else None)
        receipt_status = PaymentTokenService._receipt_status_for_verification(
            token,
            verify_response.decision_code,
            verify_response.recommended_client_status,
        )
        receipt = PaymentTokenService._build_status_receipt(
            payment_token_id=token.id,
            tx_id=receipt_tx_id,
            status_value=receipt_status,
            checked_at=_now(),
            expires_at=PaymentTokenService._receipt_expiry_for_status(token, receipt_status),
            reason_code=verify_response.decision_code,
        )
        if reference_redemption is not None:
            if getattr(reference_redemption, "redemption_channel", None) != "TERMINAL":
                receipt.redemption_id = reference_redemption.redemption_id
        db.add(receipt)
        db.commit()
        db.refresh(receipt)
        return _status_receipt_out(receipt)

    @staticmethod
    def get_redemption_by_tx(
        db: Session,
        subject: Subject,
        tx_id: str,
    ) -> PaymentRedemptionStatusResponse:
        redemption = (
            db.query(PaymentTokenRedemption)
            .filter(PaymentTokenRedemption.tx_id == tx_id)
            .first()
        )
        if redemption is None:
            terminal_redemption = (
                db.query(ChargeOrderTokenRedemption)
                .filter(ChargeOrderTokenRedemption.tx_id == tx_id)
                .first()
            )
            if terminal_redemption is None:
                raise HTTPException(status_code=404, detail="payment_redemption no encontrada")

            token = (
                db.query(PaymentToken)
                .filter(PaymentToken.id == terminal_redemption.payment_token_id)
                .first()
            )
            if not token:
                raise HTTPException(status_code=404, detail="payment_token no encontrado")

            if subject.app_context in {"CLIENTE", "PASAJERO"} and int(token.owner_user_id) != int(subject.user_id):
                raise HTTPException(status_code=403, detail="payment_redemption fuera de alcance")
            if subject.app_context == "TERMINAL" and subject.usuario_terminal_id is not None:
                if int(terminal_redemption.usuario_terminal_id) != int(subject.usuario_terminal_id):
                    raise HTTPException(status_code=403, detail="payment_redemption fuera de alcance")

            latest_receipt = PaymentTokenService._latest_status_receipt(db, token.id)
            response = PaymentTokenService._build_charge_order_redeem_response(
                db,
                token=token,
                redemption=terminal_redemption,
                receipt=latest_receipt,
                decision_code=terminal_redemption.decision_code or DECISION_TOKEN_REDEEMED,
            )
            return PaymentRedemptionStatusResponse(
                decision_code=response.decision_code,
                recommended_conductor_status=response.recommended_terminal_status,
                recommended_client_status=response.recommended_client_status,
                token=response.token,
                redemption=PaymentTokenService._generic_payment_redemption_out(terminal_redemption),
                status_receipt=response.status_receipt,
            )

        token = db.query(PaymentToken).filter(PaymentToken.id == redemption.payment_token_id).first()
        if not token:
            raise HTTPException(status_code=404, detail="payment_token no encontrado")

        if subject.app_context in {"CLIENTE", "PASAJERO"} and int(token.owner_user_id) != int(subject.user_id):
            raise HTTPException(status_code=403, detail="payment_redemption fuera de alcance")
        if subject.app_context == "CONDUCTOR" and subject.usuario_sindicato_id is not None:
            if int(redemption.conductor_usuario_sindicato_id) != int(subject.usuario_sindicato_id):
                raise HTTPException(status_code=403, detail="payment_redemption fuera de alcance")

        latest_receipt = PaymentTokenService._latest_status_receipt(db, token.id)
        response = PaymentTokenService._build_redeem_response(
            db,
            token=token,
            redemption=redemption,
            receipt=latest_receipt,
            decision_code=redemption.decision_code or DECISION_TOKEN_REDEEMED,
        )
        return PaymentRedemptionStatusResponse(
            decision_code=response.decision_code,
            recommended_conductor_status=response.recommended_conductor_status,
            recommended_client_status=response.recommended_client_status,
            token=response.token,
            redemption=response.redemption,
            status_receipt=response.status_receipt,
        )

    @staticmethod
    def redeem_token(
        db: Session,
        subject: Subject,
        token_id: UUID,
        payload: PaymentTokenRedeemRequest,
    ) -> PaymentTokenRedeemResponse:
        if subject.usuario_sindicato_id is None:
            raise HTTPException(status_code=403, detail="Conductor membership missing")

        # Anotamos el span actual con tx_id para correlation cross-process.
        # En Cloud Trace, filtrar por `bolmi.tx_id=...` muestra cliente +
        # backend + DB queries del mismo pago BLE en una sola búsqueda.
        try:
            from app.core.telemetry import annotate_span_with_tx
            annotate_span_with_tx(payload.tx_id)
        except Exception:
            pass

        _log_payments_redemption(
            "redeem_request_received",
            payment_token_id=str(token_id),
            tx_id=payload.tx_id,
            conductor_usuario_sindicato_id=subject.usuario_sindicato_id,
            conductor_device_id=payload.conductor_device_id or subject.device_id,
            payer_user_id=payload.payer_user_id,
            amount_bs=str(payload.amount_bs),
            currency=payload.currency,
            local_status=payload.local_status,
        )

        existing_by_tx = (
            db.query(PaymentTokenRedemption)
            .filter(PaymentTokenRedemption.tx_id == payload.tx_id)
            .first()
        )
        _log_payments_redemption(
            "redeem_lookup_existing_redemption",
            payment_token_id=str(token_id),
            tx_id=payload.tx_id,
            found=existing_by_tx is not None,
            existing_backend_status=existing_by_tx.backend_status if existing_by_tx else None,
        )
        if existing_by_tx:
            existing_token = (
                db.query(PaymentToken)
                .filter(PaymentToken.id == existing_by_tx.payment_token_id)
                .first()
            )
            latest_receipt = (
                PaymentTokenService._latest_status_receipt(db, existing_by_tx.payment_token_id)
                if existing_token
                else None
            )
            return PaymentTokenService._build_redeem_response(
                db,
                token=existing_token,
                redemption=existing_by_tx,
                receipt=latest_receipt,
                decision_code=DECISION_REPLAY_TX,
                idempotent_replay=True,
            )

        token = db.query(PaymentToken).filter(PaymentToken.id == token_id).first()
        _log_payments_redemption(
            "redeem_lookup_token",
            payment_token_id=str(token_id),
            tx_id=payload.tx_id,
            found=token is not None,
            token_status=token.status if token else None,
            token_status_hint=token.status_hint if token else None,
        )
        if not token:
            raise HTTPException(status_code=404, detail="payment_token no encontrado")

        PaymentTokenService._expire_token_if_needed(db, token)

        verify_result = PaymentTokenService.verify_token(
            db,
            PaymentTokenVerifyRequest(
                payment_token_id=token.id,
                tx_id=payload.tx_id,
                amount_bs=payload.amount_bs,
                currency=payload.currency,
                payer_user_id=payload.payer_user_id,
                payer_device_id=payload.payer_device_id,
            ),
        )

        now = _now()
        if not verify_result.valid:
            decision_code = verify_result.decision_code
            backend_status = PaymentTokenService._decision_to_backend_status(decision_code)
            existing_success = None
            rejection_reason = verify_result.reason
            if decision_code == DECISION_TOKEN_ALREADY_REDEEMED:
                existing_success = (
                    db.query(PaymentTokenRedemption)
                    .filter(
                        PaymentTokenRedemption.payment_token_id == token.id,
                        PaymentTokenRedemption.backend_status == "CONFIRMED",
                    )
                    .order_by(PaymentTokenRedemption.requested_at.asc())
                    .first()
                )
                if existing_success is not None:
                    rejection_reason = (
                        f"payment_token ya redimido por tx_id={existing_success.tx_id}"
                    )

            redemption = PaymentTokenRedemption(
                payment_token_id=token.id,
                tx_id=payload.tx_id,
                conductor_usuario_sindicato_id=int(subject.usuario_sindicato_id),
                conductor_device_id=payload.conductor_device_id or subject.device_id,
                payer_user_id=payload.payer_user_id,
                payer_device_id=payload.payer_device_id,
                payer_cert_thumbprint=payload.payer_cert_thumbprint,
                amount_cents=_bs_to_cents(payload.amount_bs),
                currency=payload.currency,
                local_status=payload.local_status,
                local_verification_reason=payload.local_verification_reason,
                backend_status=backend_status,
                decision_code=decision_code,
                token_status_after=token.status,
                duplicate_of_redemption_id=existing_success.id if existing_success else None,
                rejection_reason=rejection_reason,
                raw_payload_json=payload.raw_payload_json,
                observed_at=payload.observed_at,
                resolved_at=now,
            )
            db.add(redemption)
            db.flush()
            receipt_status = PaymentTokenService._receipt_status_for_decision(token, decision_code)
            receipt = PaymentTokenService._build_status_receipt(
                payment_token_id=token.id,
                tx_id=payload.tx_id,
                status_value=receipt_status,
                checked_at=now,
                expires_at=None,
                reason_code=decision_code,
            )
            receipt.redemption_id = redemption.id
            db.add(receipt)
            db.commit()
            _log_payments_redemption(
                "redeem_duplicate_rejected",
                payment_token_id=str(token.id),
                tx_id=payload.tx_id,
                backend_status=backend_status,
                decision_code=decision_code,
                duplicate_of_redemption_id=str(existing_success.id) if existing_success else None,
                rejection_reason=rejection_reason,
            )
            return PaymentTokenService._build_redeem_response(
                db,
                token=token,
                redemption=redemption,
                receipt=receipt,
                decision_code=decision_code,
            )

        existing_success = (
            db.query(PaymentTokenRedemption)
            .filter(
                PaymentTokenRedemption.payment_token_id == token.id,
                PaymentTokenRedemption.backend_status == "CONFIRMED",
            )
            .order_by(PaymentTokenRedemption.requested_at.asc())
            .first()
        )
        if existing_success:
            redemption = PaymentTokenRedemption(
                payment_token_id=token.id,
                tx_id=payload.tx_id,
                conductor_usuario_sindicato_id=int(subject.usuario_sindicato_id),
                conductor_device_id=payload.conductor_device_id or subject.device_id,
                payer_user_id=payload.payer_user_id,
                payer_device_id=payload.payer_device_id,
                payer_cert_thumbprint=payload.payer_cert_thumbprint,
                amount_cents=_bs_to_cents(payload.amount_bs),
                currency=payload.currency,
                local_status=payload.local_status,
                local_verification_reason=payload.local_verification_reason,
                backend_status="REJECTED_DUPLICATE",
                decision_code=DECISION_TOKEN_ALREADY_REDEEMED,
                token_status_after="SPENT",
                duplicate_of_redemption_id=existing_success.id,
                rejection_reason=f"payment_token ya redimido por tx_id={existing_success.tx_id}",
                raw_payload_json=payload.raw_payload_json,
                observed_at=payload.observed_at,
                resolved_at=now,
            )
            db.add(redemption)
            db.flush()
            receipt = PaymentTokenService._build_status_receipt(
                payment_token_id=token.id,
                tx_id=payload.tx_id,
                status_value="SPENT",
                checked_at=now,
                expires_at=None,
                reason_code=DECISION_TOKEN_ALREADY_REDEEMED,
            )
            receipt.redemption_id = redemption.id
            db.add(receipt)
            db.commit()
            _log_payments_redemption(
                "redeem_duplicate_rejected",
                payment_token_id=str(token.id),
                tx_id=payload.tx_id,
                backend_status="REJECTED_DUPLICATE",
                decision_code=DECISION_TOKEN_ALREADY_REDEEMED,
                duplicate_of_redemption_id=str(existing_success.id),
                rejection_reason=f"payment_token ya redimido por tx_id={existing_success.tx_id}",
            )
            return PaymentTokenService._build_redeem_response(
                db,
                token=token,
                redemption=redemption,
                receipt=receipt,
                decision_code=DECISION_TOKEN_ALREADY_REDEEMED,
            )

        token.status = "SPENT"
        token.status_hint = "SPENT"
        token.spent_at = now
        token.redemption_count = int(token.redemption_count or 0) + 1
        token.updated_at = now

        redemption = PaymentTokenRedemption(
            payment_token_id=token.id,
            tx_id=payload.tx_id,
            conductor_usuario_sindicato_id=int(subject.usuario_sindicato_id),
            conductor_device_id=payload.conductor_device_id or subject.device_id,
            payer_user_id=payload.payer_user_id,
            payer_device_id=payload.payer_device_id,
            payer_cert_thumbprint=payload.payer_cert_thumbprint,
            amount_cents=_bs_to_cents(payload.amount_bs),
            currency=payload.currency,
            local_status=payload.local_status,
            local_verification_reason=payload.local_verification_reason,
            backend_status="CONFIRMED",
            decision_code=DECISION_TOKEN_REDEEMED,
            token_status_after="SPENT",
            raw_payload_json=payload.raw_payload_json,
            observed_at=payload.observed_at,
            resolved_at=now,
        )
        db.add(redemption)
        db.flush()

        receipt = PaymentTokenService._build_status_receipt(
            payment_token_id=token.id,
            tx_id=payload.tx_id,
            status_value="SPENT",
            checked_at=now,
            expires_at=None,
            reason_code=DECISION_TOKEN_REDEEMED,
        )
        receipt.redemption_id = redemption.id
        db.add(receipt)

        # Transactional outbox: encolamos `payment.token.redeemed` en la
        # misma transacción. Si la DB rollback abajo, el evento también.
        # El worker `dispatch_outbox` lo va a publicar (FCM al cliente
        # para que apure el polling, webhook a sindicato, etc.).
        from app.services.payment_outbox import emit_payment_event
        emit_payment_event(
            db,
            event_type="payment.token.redeemed",
            payment_token_id=token.id,
            tx_id=payload.tx_id,
            owner_user_id=int(token.owner_user_id),
            payload={
                "backend_status": "CONFIRMED",
                "decision_code": DECISION_TOKEN_REDEEMED,
                "amount_bs": str(payload.amount_bs),
                "currency": payload.currency,
                "conductor_usuario_sindicato_id": int(subject.usuario_sindicato_id),
            },
        )

        try:
            db.commit()
        except IntegrityError:
            db.rollback()

            token = db.query(PaymentToken).filter(PaymentToken.id == token_id).first()
            existing_success = (
                db.query(PaymentTokenRedemption)
                .filter(
                    PaymentTokenRedemption.payment_token_id == token_id,
                    PaymentTokenRedemption.backend_status == "CONFIRMED",
                )
                .order_by(PaymentTokenRedemption.requested_at.asc())
                .first()
            )
            if token is None or existing_success is None:
                raise

            duplicate = PaymentTokenRedemption(
                payment_token_id=token.id,
                tx_id=payload.tx_id,
                conductor_usuario_sindicato_id=int(subject.usuario_sindicato_id),
                conductor_device_id=payload.conductor_device_id or subject.device_id,
                payer_user_id=payload.payer_user_id,
                payer_device_id=payload.payer_device_id,
                payer_cert_thumbprint=payload.payer_cert_thumbprint,
                amount_cents=_bs_to_cents(payload.amount_bs),
                currency=payload.currency,
                local_status=payload.local_status,
                local_verification_reason=payload.local_verification_reason,
                backend_status="REJECTED_DUPLICATE",
                decision_code=DECISION_TOKEN_ALREADY_REDEEMED,
                token_status_after="SPENT",
                duplicate_of_redemption_id=existing_success.id,
                rejection_reason=f"payment_token ya redimido por tx_id={existing_success.tx_id}",
                raw_payload_json=payload.raw_payload_json,
                observed_at=payload.observed_at,
                resolved_at=now,
            )
            db.add(duplicate)
            db.flush()
            receipt = PaymentTokenService._build_status_receipt(
                payment_token_id=token.id,
                tx_id=payload.tx_id,
                status_value="SPENT",
                checked_at=now,
                expires_at=None,
                reason_code=DECISION_TOKEN_ALREADY_REDEEMED,
            )
            receipt.redemption_id = duplicate.id
            db.add(receipt)
            db.commit()
            _log_payments_redemption(
                "redeem_duplicate_rejected",
                payment_token_id=str(token.id),
                tx_id=payload.tx_id,
                backend_status="REJECTED_DUPLICATE",
                decision_code=DECISION_TOKEN_ALREADY_REDEEMED,
                duplicate_of_redemption_id=str(existing_success.id),
                rejection_reason=f"payment_token ya redimido por tx_id={existing_success.tx_id}",
            )
            return PaymentTokenService._build_redeem_response(
                db,
                token=token,
                redemption=duplicate,
                receipt=receipt,
                decision_code=DECISION_TOKEN_ALREADY_REDEEMED,
            )

        logger.info(
            "payment_token_redeem token_id=%s tx_id=%s conductor_usuario_sindicato_id=%s backend_status=%s decision_code=%s",
            token.id,
            payload.tx_id,
            subject.usuario_sindicato_id,
            redemption.backend_status,
            redemption.decision_code,
        )
        _log_payments_redemption(
            "redeem_first_use_confirmed",
            payment_token_id=str(token.id),
            tx_id=payload.tx_id,
            backend_status=redemption.backend_status,
            decision_code=redemption.decision_code,
            token_status_after=token.status,
        )
        return PaymentTokenService._build_redeem_response(
            db,
            token=token,
            redemption=redemption,
            receipt=receipt,
            decision_code=DECISION_TOKEN_REDEEMED,
        )

    @staticmethod
    def redeem_charge_order_token(
        db: Session,
        subject: Subject,
        token_id: UUID,
        payload: ChargeOrderTokenRedeemRequest,
    ) -> ChargeOrderTokenRedeemResponse:
        if subject.usuario_terminal_id is None or subject.terminal_id is None:
            raise HTTPException(status_code=403, detail="Terminal membership missing")

        _log_payments_redemption(
            "charge_order_redeem_request_received",
            payment_token_id=str(token_id),
            tx_id=payload.tx_id,
            usuario_terminal_id=subject.usuario_terminal_id,
            terminal_id=subject.terminal_id,
            taquilla_id=payload.taquilla_id or subject.taquilla_id,
            terminal_device_id=payload.terminal_device_id or subject.device_id,
            payer_user_id=payload.payer_user_id,
            amount_bs=str(payload.amount_bs),
            currency=payload.currency,
            local_status=payload.local_status,
            reference_charge_order_id=payload.reference_charge_order_id,
        )

        existing_by_tx = (
            db.query(ChargeOrderTokenRedemption)
            .filter(ChargeOrderTokenRedemption.tx_id == payload.tx_id)
            .first()
        )
        if existing_by_tx:
            existing_token = (
                db.query(PaymentToken)
                .filter(PaymentToken.id == existing_by_tx.payment_token_id)
                .first()
            )
            latest_receipt = (
                PaymentTokenService._latest_status_receipt(db, existing_by_tx.payment_token_id)
                if existing_token
                else None
            )
            return PaymentTokenService._build_charge_order_redeem_response(
                db,
                token=existing_token,
                redemption=existing_by_tx,
                receipt=latest_receipt,
                decision_code=DECISION_REPLAY_TX,
                idempotent_replay=True,
            )

        legacy_tx = (
            db.query(PaymentTokenRedemption)
            .filter(PaymentTokenRedemption.tx_id == payload.tx_id)
            .first()
        )
        if legacy_tx is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="tx_id ya utilizado por otro flujo de redencion",
            )

        token = db.query(PaymentToken).filter(PaymentToken.id == token_id).first()
        if not token:
            raise HTTPException(status_code=404, detail="payment_token no encontrado")

        if payload.reference_charge_order_id:
            try:
                token_claims = PaymentTokenService._decode_token_signature(token.token_jws)
            except Exception:
                token_claims = {}
            token_reference = str(token_claims.get("reference_charge_order_id") or token.reference_charge_order_id or "").strip()
            expected_reference = str(payload.reference_charge_order_id).strip()
            if token_reference and token_reference != expected_reference:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="payment_token vinculado a otra charge_order",
                )

        PaymentTokenService._expire_token_if_needed(db, token)

        verify_result = PaymentTokenService.verify_token(
            db,
            PaymentTokenVerifyRequest(
                payment_token_id=token.id,
                tx_id=payload.tx_id,
                amount_bs=payload.amount_bs,
                currency=payload.currency,
                payer_user_id=payload.payer_user_id,
                payer_device_id=payload.payer_device_id,
            ),
        )

        now = _now()
        taquilla_id = payload.taquilla_id or subject.taquilla_id
        terminal_device_id = payload.terminal_device_id or subject.device_id

        if not verify_result.valid:
            decision_code = verify_result.decision_code
            backend_status = PaymentTokenService._decision_to_backend_status(decision_code)
            rejection_reason = verify_result.reason

            if decision_code == DECISION_TOKEN_ALREADY_REDEEMED:
                confirmed_tx_id = PaymentTokenService._first_confirmed_redemption_tx(db, token.id)
                if confirmed_tx_id:
                    rejection_reason = f"payment_token ya redimido por tx_id={confirmed_tx_id}"

            redemption = ChargeOrderTokenRedemption(
                payment_token_id=token.id,
                tx_id=payload.tx_id,
                reference_charge_order_id=payload.reference_charge_order_id,
                usuario_terminal_id=int(subject.usuario_terminal_id),
                terminal_id=int(subject.terminal_id),
                taquilla_id=taquilla_id,
                terminal_device_id=terminal_device_id,
                payer_user_id=payload.payer_user_id,
                payer_device_id=payload.payer_device_id,
                payer_cert_thumbprint=payload.payer_cert_thumbprint,
                amount_cents=_bs_to_cents(payload.amount_bs),
                currency=payload.currency,
                local_status=payload.local_status,
                local_verification_reason=payload.local_verification_reason,
                backend_status=backend_status,
                decision_code=decision_code,
                token_status_after=token.status,
                rejection_reason=rejection_reason,
                raw_payload_json=payload.raw_payload_json,
                observed_at=payload.observed_at,
                resolved_at=now,
            )
            db.add(redemption)
            db.flush()

            receipt = PaymentTokenService._build_status_receipt(
                payment_token_id=token.id,
                tx_id=payload.tx_id,
                status_value=PaymentTokenService._receipt_status_for_decision(token, decision_code),
                checked_at=now,
                expires_at=None,
                reason_code=decision_code,
            )
            db.add(receipt)
            db.commit()

            return PaymentTokenService._build_charge_order_redeem_response(
                db,
                token=token,
                redemption=redemption,
                receipt=receipt,
                decision_code=decision_code,
            )

        confirmed_tx_id = PaymentTokenService._first_confirmed_redemption_tx(db, token.id)
        if confirmed_tx_id:
            redemption = ChargeOrderTokenRedemption(
                payment_token_id=token.id,
                tx_id=payload.tx_id,
                reference_charge_order_id=payload.reference_charge_order_id,
                usuario_terminal_id=int(subject.usuario_terminal_id),
                terminal_id=int(subject.terminal_id),
                taquilla_id=taquilla_id,
                terminal_device_id=terminal_device_id,
                payer_user_id=payload.payer_user_id,
                payer_device_id=payload.payer_device_id,
                payer_cert_thumbprint=payload.payer_cert_thumbprint,
                amount_cents=_bs_to_cents(payload.amount_bs),
                currency=payload.currency,
                local_status=payload.local_status,
                local_verification_reason=payload.local_verification_reason,
                backend_status="REJECTED_DUPLICATE",
                decision_code=DECISION_TOKEN_ALREADY_REDEEMED,
                token_status_after="SPENT",
                rejection_reason=f"payment_token ya redimido por tx_id={confirmed_tx_id}",
                raw_payload_json=payload.raw_payload_json,
                observed_at=payload.observed_at,
                resolved_at=now,
            )
            db.add(redemption)
            db.flush()

            receipt = PaymentTokenService._build_status_receipt(
                payment_token_id=token.id,
                tx_id=payload.tx_id,
                status_value="SPENT",
                checked_at=now,
                expires_at=None,
                reason_code=DECISION_TOKEN_ALREADY_REDEEMED,
            )
            db.add(receipt)
            db.commit()

            return PaymentTokenService._build_charge_order_redeem_response(
                db,
                token=token,
                redemption=redemption,
                receipt=receipt,
                decision_code=DECISION_TOKEN_ALREADY_REDEEMED,
            )

        token.status = "SPENT"
        token.status_hint = "SPENT"
        token.spent_at = now
        token.redemption_count = int(token.redemption_count or 0) + 1
        token.updated_at = now

        redemption = ChargeOrderTokenRedemption(
            payment_token_id=token.id,
            tx_id=payload.tx_id,
            reference_charge_order_id=payload.reference_charge_order_id,
            usuario_terminal_id=int(subject.usuario_terminal_id),
            terminal_id=int(subject.terminal_id),
            taquilla_id=taquilla_id,
            terminal_device_id=terminal_device_id,
            payer_user_id=payload.payer_user_id,
            payer_device_id=payload.payer_device_id,
            payer_cert_thumbprint=payload.payer_cert_thumbprint,
            amount_cents=_bs_to_cents(payload.amount_bs),
            currency=payload.currency,
            local_status=payload.local_status,
            local_verification_reason=payload.local_verification_reason,
            backend_status="CONFIRMED",
            decision_code=DECISION_TOKEN_REDEEMED,
            token_status_after="SPENT",
            raw_payload_json=payload.raw_payload_json,
            observed_at=payload.observed_at,
            resolved_at=now,
        )
        db.add(redemption)
        db.flush()

        receipt = PaymentTokenService._build_status_receipt(
            payment_token_id=token.id,
            tx_id=payload.tx_id,
            status_value="SPENT",
            checked_at=now,
            expires_at=None,
            reason_code=DECISION_TOKEN_REDEEMED,
        )
        db.add(receipt)

        try:
            db.commit()
        except IntegrityError:
            db.rollback()

            replay = (
                db.query(ChargeOrderTokenRedemption)
                .filter(ChargeOrderTokenRedemption.tx_id == payload.tx_id)
                .first()
            )
            if replay is not None:
                replay_token = (
                    db.query(PaymentToken)
                    .filter(PaymentToken.id == replay.payment_token_id)
                    .first()
                )
                latest_receipt = (
                    PaymentTokenService._latest_status_receipt(db, replay.payment_token_id)
                    if replay_token
                    else None
                )
                return PaymentTokenService._build_charge_order_redeem_response(
                    db,
                    token=replay_token,
                    redemption=replay,
                    receipt=latest_receipt,
                    decision_code=DECISION_REPLAY_TX,
                    idempotent_replay=True,
                )

            token = db.query(PaymentToken).filter(PaymentToken.id == token_id).first()
            confirmed_tx_id = (
                PaymentTokenService._first_confirmed_redemption_tx(db, token_id)
                if token is not None
                else None
            )
            if token is None or confirmed_tx_id is None:
                raise

            duplicate = ChargeOrderTokenRedemption(
                payment_token_id=token.id,
                tx_id=payload.tx_id,
                reference_charge_order_id=payload.reference_charge_order_id,
                usuario_terminal_id=int(subject.usuario_terminal_id),
                terminal_id=int(subject.terminal_id),
                taquilla_id=taquilla_id,
                terminal_device_id=terminal_device_id,
                payer_user_id=payload.payer_user_id,
                payer_device_id=payload.payer_device_id,
                payer_cert_thumbprint=payload.payer_cert_thumbprint,
                amount_cents=_bs_to_cents(payload.amount_bs),
                currency=payload.currency,
                local_status=payload.local_status,
                local_verification_reason=payload.local_verification_reason,
                backend_status="REJECTED_DUPLICATE",
                decision_code=DECISION_TOKEN_ALREADY_REDEEMED,
                token_status_after="SPENT",
                rejection_reason=f"payment_token ya redimido por tx_id={confirmed_tx_id}",
                raw_payload_json=payload.raw_payload_json,
                observed_at=payload.observed_at,
                resolved_at=now,
            )
            db.add(duplicate)
            db.flush()

            receipt = PaymentTokenService._build_status_receipt(
                payment_token_id=token.id,
                tx_id=payload.tx_id,
                status_value="SPENT",
                checked_at=now,
                expires_at=None,
                reason_code=DECISION_TOKEN_ALREADY_REDEEMED,
            )
            db.add(receipt)
            db.commit()

            return PaymentTokenService._build_charge_order_redeem_response(
                db,
                token=token,
                redemption=duplicate,
                receipt=receipt,
                decision_code=DECISION_TOKEN_ALREADY_REDEEMED,
            )

        _log_payments_redemption(
            "charge_order_redeem_confirmed",
            payment_token_id=str(token.id),
            tx_id=payload.tx_id,
            backend_status=redemption.backend_status,
            decision_code=redemption.decision_code,
            terminal_id=subject.terminal_id,
            usuario_terminal_id=subject.usuario_terminal_id,
        )
        return PaymentTokenService._build_charge_order_redeem_response(
            db,
            token=token,
            redemption=redemption,
            receipt=receipt,
            decision_code=DECISION_TOKEN_REDEEMED,
        )

    @staticmethod
    def wallet_summary(
        db: Session,
        subject: Subject,
    ) -> WalletSummaryOut:
        PaymentTokenService._assert_client_user(db, subject.user_id)
        wallet = PaymentTokenService._ensure_wallet(db, subject.user_id)
        return PaymentTokenService._wallet_summary(db, wallet)

    @staticmethod
    def credit_wallet_dev(
        db: Session,
        subject: Subject,
        payload: WalletCreditRequest,
    ) -> WalletSummaryOut:
        if settings.ENVIRONMENT != "development" or not settings.DEV_CREDIT_ENABLED:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Dev credit disabled",
            )

        PaymentTokenService._assert_client_user(db, subject.user_id)
        # for_update=True: dev-credit muta saldo. Aunque sea endpoint dev,
        # lo aseguramos contra dobles llamadas concurrentes.
        wallet = PaymentTokenService._ensure_wallet(
            db, subject.user_id, for_update=True
        )
        amount_cents = _bs_to_cents(payload.amount_bs)
        PaymentTokenService._apply_wallet_delta(
            db=db,
            wallet=wallet,
            movement_type="DEV_CREDIT",
            delta_cents=amount_cents,
            description=payload.description or "Credito interno dev",
        )
        db.commit()
        logger.info(
            "wallet_dev_credit user_id=%s wallet_id=%s amount_cents=%s",
            subject.user_id,
            wallet.id,
            amount_cents,
        )
        return PaymentTokenService._wallet_summary(db, wallet)

    @staticmethod
    def issuer_config() -> IssuerConfigOut:
        return IssuerConfigOut(
            issuer=settings.PAYMENT_TOKEN_ISSUER,
            key_id=settings.PAYMENT_TOKEN_KEY_ID,
            algorithm=settings.JWT_ALGORITHM,
            public_key_pem=settings.payment_public_key_pem,
            public_key_fingerprint=_public_key_fingerprint(settings.payment_public_key_pem),
            fetched_at=_now(),
        )

    @staticmethod
    def sync_feed(
        db: Session,
        changed_since: Optional[datetime],
    ) -> PaymentSyncFeedOut:
        query = db.query(PaymentStatusReceipt).order_by(PaymentStatusReceipt.checked_at.desc())
        if changed_since is not None:
            query = query.filter(PaymentStatusReceipt.checked_at >= changed_since)
        receipts = query.limit(500).all()
        return PaymentSyncFeedOut(
            issuer=settings.PAYMENT_TOKEN_ISSUER,
            generated_at=_now(),
            receipts=[_status_receipt_out(item) for item in receipts if item is not None],
        )
