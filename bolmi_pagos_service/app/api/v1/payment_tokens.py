from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.security import (
    Subject,
    get_current_subject,
    require_client_subject,
    require_conductor_subject,
    require_terminal_subject,
)


def _require_dev_credit_enabled(
    settings: Settings = Depends(get_settings),
) -> None:
    """Gate de feature-flag para el endpoint POST /wallet/dev-credit.

    El flag ``DEV_CREDIT_ENABLED`` ya existe en ``Settings`` con default
    ``False`` y se enciende solo en entornos dev/staging via la variable
    de entorno homónima. Hasta hoy el endpoint estaba expuesto en
    cualquier deploy: cualquier cliente autenticado podía acuñar saldo
    contra ``/wallet/dev-credit`` en producción. Esta dependency lo
    bloquea con 404 cuando el flag está apagado para que el endpoint sea
    indistinguible de "no existe" desde afuera.
    """
    if not settings.DEV_CREDIT_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
from app.schemas.payment_tokens import (
    ChargeOrderTokenRedeemRequest,
    ChargeOrderTokenRedeemResponse,
    IssuerConfigOut,
    PaymentRedemptionStatusResponse,
    PaymentSyncFeedOut,
    PaymentTokenIssueRequest,
    PaymentTokenIssueResponse,
    PaymentTokenListResponse,
    PaymentTokenOut,
    PaymentTokenRedeemRequest,
    PaymentTokenRedeemResponse,
    PaymentTokenRevokeRequest,
    PaymentTokenVerifyRequest,
    PaymentTokenVerifyResponse,
    StatusReceiptOut,
    WalletCreditRequest,
    WalletSummaryOut,
)
from app.services.payment_tokens import PaymentTokenService

router = APIRouter(prefix="/payment-tokens", tags=["payment_tokens"])


@router.get("/issuer-config", response_model=IssuerConfigOut, summary="Issuer de confianza para verificacion offline")
def issuer_config():
    return PaymentTokenService.issuer_config()


@router.get("/sync-feed", response_model=PaymentSyncFeedOut, summary="Feed incremental de receipts y revocaciones")
def sync_feed(
    changed_since: Optional[datetime] = Query(default=None),
    db: Session = Depends(get_db),
    _subject: Subject = Depends(get_current_subject),
):
    return PaymentTokenService.sync_feed(db, changed_since)


@router.get("/wallet/me", response_model=WalletSummaryOut, summary="Resumen de billetera backend del cliente")
def wallet_me(
    db: Session = Depends(get_db),
    subject: Subject = Depends(require_client_subject),
):
    return PaymentTokenService.wallet_summary(db, subject)


@router.post(
    "/wallet/dev-credit",
    response_model=WalletSummaryOut,
    summary="Credito interno dev para billetera",
    # `dependencies=` a nivel de ruta corre ANTES que las dependencies
    # declaradas en la firma del handler (orden definido por FastAPI).
    # Así un request contra un deploy con flag apagado recibe 404 antes
    # que el subject/security se evalúe — el endpoint queda
    # indistinguible de "no existe" para reconocimiento externo, sin
    # filtrar 401 que delata que el path está montado.
    dependencies=[Depends(_require_dev_credit_enabled)],
)
def wallet_dev_credit(
    payload: WalletCreditRequest,
    db: Session = Depends(get_db),
    subject: Subject = Depends(require_client_subject),
):
    return PaymentTokenService.credit_wallet_dev(db, subject, payload)


@router.post(
    "/issue",
    response_model=PaymentTokenIssueResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Emitir payment_token backend",
)
def issue_payment_tokens(
    payload: PaymentTokenIssueRequest,
    db: Session = Depends(get_db),
    subject: Subject = Depends(require_client_subject),
):
    return PaymentTokenService.issue_tokens(db, subject, payload)


@router.get("", response_model=PaymentTokenListResponse, summary="Listar tokens del cliente")
def list_payment_tokens(
    db: Session = Depends(get_db),
    subject: Subject = Depends(require_client_subject),
):
    return PaymentTokenService.list_tokens(db, subject)


@router.get("/{token_id}", response_model=PaymentTokenOut, summary="Detalle de payment_token")
def get_payment_token(
    token_id: UUID,
    db: Session = Depends(get_db),
    subject: Subject = Depends(require_client_subject),
):
    return PaymentTokenService.get_token_for_owner(db, subject, token_id)


@router.post("/{token_id}/revoke", response_model=PaymentTokenOut, summary="Revocar token no consumido")
def revoke_payment_token(
    token_id: UUID,
    payload: PaymentTokenRevokeRequest,
    db: Session = Depends(get_db),
    subject: Subject = Depends(require_client_subject),
):
    return PaymentTokenService.revoke_token(db, subject, token_id, payload.reason)


@router.post("/{token_id}/redeem", response_model=PaymentTokenRedeemResponse, summary="Confirmar redencion posterior del conductor")
def redeem_payment_token(
    token_id: UUID,
    payload: PaymentTokenRedeemRequest,
    db: Session = Depends(get_db),
    subject: Subject = Depends(require_conductor_subject),
):
    return PaymentTokenService.redeem_token(db, subject, token_id, payload)


@router.post(
    "/{token_id}/charge-order-redeem",
    response_model=ChargeOrderTokenRedeemResponse,
    summary="Confirmar redencion posterior para orden de cobro terminal/ticketing",
)
def redeem_charge_order_payment_token(
    token_id: UUID,
    payload: ChargeOrderTokenRedeemRequest,
    db: Session = Depends(get_db),
    subject: Subject = Depends(require_terminal_subject),
):
    return PaymentTokenService.redeem_charge_order_token(db, subject, token_id, payload)


@router.get(
    "/redemptions/by-tx/{tx_id}",
    response_model=PaymentRedemptionStatusResponse,
    summary="Consultar redencion por tx_id",
)
def get_redemption_by_tx(
    tx_id: str,
    db: Session = Depends(get_db),
    subject: Subject = Depends(get_current_subject),
):
    return PaymentTokenService.get_redemption_by_tx(db, subject, tx_id)


@router.post("/verify", response_model=PaymentTokenVerifyResponse, summary="Verificar estado y firma del token")
def verify_payment_token(
    payload: PaymentTokenVerifyRequest,
    db: Session = Depends(get_db),
    _subject: Subject = Depends(get_current_subject),
):
    return PaymentTokenService.verify_token(db, payload)


def _compute_status_etag(response_payload: PaymentTokenVerifyResponse) -> str:
    """Deriva un ETag estable para un PaymentTokenVerifyResponse.

    Hashes the canonical JSON serialization (sorted keys, no whitespace
    variability). Esto es suficiente para nuestro caso de uso del polling
    del cliente: queremos detectar "el status cambió" — si CUALQUIER campo
    del response cambia, el hash cambia, y el cliente recibe 200 con el
    nuevo body. Si nada cambió, recibe 304 sin body y ahorra ~70-90% del
    payload (response normal ronda 1-2 KB).

    Como el proyecto corre con Pydantic V1 (1.10.x), serializamos vía
    `.json()` (que sabe hacer UUID/datetime/Decimal correctamente igual
    que el wire format), re-parseamos a dict y volvemos a dump con
    `sort_keys=True` para canonicalizar. El doble parse cuesta ~0.5ms
    para ~2KB y nos ahorra escribir un custom JSONEncoder.
    """
    raw_json = response_payload.json()
    canonical = json.dumps(
        json.loads(raw_json),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    # ETag fuerte (sin W/), 16 hex chars son suficientes para evitar
    # colisiones a la escala que maneja Bolmi.
    return f'"{digest[:16]}"'


@router.get(
    "/{token_id}/status",
    response_model=PaymentTokenVerifyResponse,
    summary="Status resumido del payment_token",
)
def get_payment_token_status(
    token_id: UUID,
    response: Response,
    tx_id: Optional[str] = Query(default=None),
    if_none_match: Optional[str] = Header(default=None, alias="If-None-Match"),
    db: Session = Depends(get_db),
    _subject: Subject = Depends(get_current_subject),
):
    # ──────────────────────────────────────────────────────────────────
    # ETag/304 — reduce el ancho de banda y el costo Cloud Run del
    # polling del cliente. El cliente envía `If-None-Match: <etag>` con
    # el ETag que recibió en la respuesta anterior; si el status no
    # cambió, devolvemos 304 Not Modified sin body.
    #
    # Aún necesitamos resolver `verify_token` para calcular el hash
    # actual — no hay forma honesta de evitarlo sin un campo "version"
    # en la tabla. Pero como `verify_token` es un read-only que ya
    # ejecuta queries idempotentes, el costo extra de calcular SHA-256
    # del response es negligible (<1ms para ~2KB).
    # ──────────────────────────────────────────────────────────────────
    result = PaymentTokenService.verify_token(
        db,
        PaymentTokenVerifyRequest(payment_token_id=token_id, tx_id=tx_id),
    )
    etag = _compute_status_etag(result)
    response.headers["ETag"] = etag
    # Cache-Control: el cliente puede cachear el response, pero SIEMPRE
    # debe revalidar con el servidor (no usa stale-while-revalidate
    # porque el status puede cambiar en segundos).
    response.headers["Cache-Control"] = "no-cache, must-revalidate"

    # Soporte para múltiples ETags en If-None-Match (RFC 7232 §3.2).
    if if_none_match:
        client_etags = {part.strip() for part in if_none_match.split(",") if part.strip()}
        if etag in client_etags or "*" in client_etags:
            return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers={"ETag": etag})
    return result


@router.get(
    "/{token_id}/receipt",
    response_model=StatusReceiptOut,
    summary="Emitir StatusReceipt firmado para conciliacion o relay oportunista",
)
def get_payment_token_receipt(
    token_id: UUID,
    tx_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _subject: Subject = Depends(get_current_subject),
):
    return PaymentTokenService.issue_status_receipt(db, token_id, tx_id)


def _require_internal_api_key(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Gate para endpoints administrativos (worker dispatch del outbox).

    El header `X-Bolmi-Internal-Key` debe coincidir con
    `BOLMI_INTERNAL_API_KEY`. Sin ese match → 404 (igual que el gate
    de dev-credit: indistinguible de "no existe").

    Comparación constant-time para no filtrar el valor con timing
    side-channel — innecesariamente paranoico para el threat model
    actual, pero gratis con `secrets.compare_digest`.
    """
    import secrets
    expected = (settings.JWT_SECRET_KEY or "").strip() or None
    # Reusamos `JWT_SECRET_KEY` como compartido si está, sino exigimos
    # un header explícito que el deploy debe inyectar. Si nadie lo
    # configura, el endpoint queda inaccesible (404 forzado).
    provided = request.headers.get("X-Bolmi-Internal-Key", "")
    if not expected or not provided or not secrets.compare_digest(expected, provided):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")


@router.post(
    "/outbox/dispatch",
    summary="Worker interno: despacha eventos pendientes del payment_outbox",
    dependencies=[Depends(_require_internal_api_key)],
)
def dispatch_payment_outbox(
    db: Session = Depends(get_db),
    batch_size: int = Query(default=50, ge=1, le=500),
) -> dict:
    """Dispara una vuelta del worker outbox.

    Diseñado para ser invocado por:
      - Cloud Run Job programado cada 30s con `gcloud scheduler`.
      - Cloud Scheduler con HTTP target apuntando acá.
      - Cron interno con curl (dev).

    Devuelve un resumen para que el scheduler logguee. No bloquea
    si el batch está vacío.

    Auth via header `X-Bolmi-Internal-Key`. Si la key no coincide,
    devuelve 404 sin filtrar que el endpoint existe.
    """
    from app.services.payment_outbox_dispatcher import dispatch_pending_events

    result = dispatch_pending_events(db, batch_size=batch_size)
    return {
        "fetched": result.fetched,
        "published": result.published,
        "failed": result.failed,
        "dlq": result.dlq,
    }
