from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, validator

try:
    from pydantic import ConfigDict
except ImportError:  # pragma: no cover - pydantic v1 fallback
    ConfigDict = None

PYDANTIC_V2 = hasattr(BaseModel, "model_validate")


class ORMBaseModel(BaseModel):
    if PYDANTIC_V2 and ConfigDict is not None:
        model_config = ConfigDict(from_attributes=True)
    else:  # pragma: no cover - pydantic v1 fallback
        class Config:
            from_attributes = True
            from_attributes = True


class WalletSummaryOut(BaseModel):
    wallet_id: int
    owner_user_id: int
    currency: str
    available_balance_bs: Decimal
    active_tokens_count: int
    active_tokens_amount_bs: Decimal


class StatusReceiptOut(ORMBaseModel):
    payment_token_id: UUID
    tx_id: Optional[str] = None
    status: Literal["ACTIVE", "REVOKED", "SPENT", "EXPIRED", "UNKNOWN"]
    reason_code: Optional[str] = None
    issuer: str
    signed_by_backend: str
    checked_at: datetime
    expires_at: Optional[datetime] = None
    signature: str

class PaymentTokenOut(BaseModel):
    payment_token_id: UUID
    owner_user_id: int
    amount_bs: Decimal
    currency: str
    issued_at: datetime
    expires_at: datetime
    nonce_or_serial: str
    issuer: str
    issuer_key_id: str
    signature: str
    signed_token: str
    status_hint: Literal["ISSUED", "PENDING_REDEMPTION", "SPENT", "REVOKED", "EXPIRED"]
    kind: Literal["SIGNED_PAYMENT_TOKEN", "SIGNED_TICKET_TOKEN"]
    version: int
    device_binding: Optional[str] = None
    app_identifier: Optional[str] = None
    reference_charge_order_id: Optional[str] = None
    max_redemptions: int
    revocable: bool
    metadata_hash: Optional[str] = None
    latest_status_receipt: Optional[StatusReceiptOut] = None


class PaymentTokenListResponse(BaseModel):
    wallet: WalletSummaryOut
    items: List[PaymentTokenOut]


class PaymentTokenIssueRequest(BaseModel):
    amount_bs: Decimal = Field(..., gt=0)
    currency: str = Field(default="BOB", min_length=3, max_length=3)
    kind: Literal["SIGNED_PAYMENT_TOKEN", "SIGNED_TICKET_TOKEN"] = "SIGNED_PAYMENT_TOKEN"
    count: int = Field(default=1, ge=1, le=10)
    ttl_seconds: Optional[int] = Field(default=None, ge=60)
    bind_to_device: bool = True
    app_identifier: Optional[str] = Field(default=None, max_length=80)
    reference_charge_order_id: Optional[str] = Field(default=None, max_length=120)
    max_redemptions: int = Field(default=1, ge=1, le=1)
    revocable: bool = True

    @validator("currency")
    def normalize_currency(cls, value: str) -> str:
        return value.strip().upper()


class PaymentTokenIssueResponse(BaseModel):
    wallet: WalletSummaryOut
    items: List[PaymentTokenOut]


class PaymentTokenVerifyRequest(BaseModel):
    payment_token_id: Optional[UUID] = None
    signed_token: Optional[str] = None
    tx_id: Optional[str] = Field(default=None, min_length=8, max_length=120)
    amount_bs: Optional[Decimal] = Field(default=None, gt=0)
    currency: Optional[str] = Field(default=None, min_length=3, max_length=3)
    payer_user_id: Optional[int] = None
    payer_device_id: Optional[str] = None

    @validator("currency")
    def normalize_verify_currency(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return value.strip().upper()


class PaymentTokenVerifyResponse(BaseModel):
    valid: bool
    reason: str
    decision_code: str
    recommended_client_status: Optional[
        Literal[
            "PENDING_REMOTE_CONFIRMATION",
            "REMOTE_CONFIRMED",
            "REMOTE_REJECTED",
            "REVIEW_REQUIRED",
        ]
    ] = None
    token: Optional[PaymentTokenOut] = None
    latest_status_receipt: Optional[StatusReceiptOut] = None
    latest_redemption: Optional["PaymentTokenRedemptionOut"] = None
    matching_redemption: Optional["PaymentTokenRedemptionOut"] = None


class PaymentTokenRedeemRequest(BaseModel):
    tx_id: str = Field(..., min_length=8, max_length=120)
    amount_bs: Decimal = Field(..., gt=0)
    currency: str = Field(default="BOB", min_length=3, max_length=3)
    observed_at: datetime
    local_status: str = Field(..., min_length=4, max_length=40)
    local_verification_reason: Optional[str] = Field(default=None, max_length=4000)
    payer_user_id: int
    payer_device_id: Optional[str] = Field(default=None, max_length=100)
    payer_cert_thumbprint: Optional[str] = Field(default=None, max_length=200)
    conductor_device_id: Optional[str] = Field(default=None, max_length=100)
    raw_payload_json: Optional[str] = None

    @validator("currency")
    def normalize_redeem_currency(cls, value: str) -> str:
        return value.strip().upper()


class PaymentTokenRedemptionOut(BaseModel):
    redemption_id: UUID
    payment_token_id: UUID
    tx_id: str
    redemption_channel: Optional[str] = None
    backend_status: str
    decision_code: Optional[str] = None
    token_status_after: Optional[str] = None
    duplicate_of_redemption_id: Optional[UUID] = None
    rejection_reason: Optional[str] = None
    requested_at: datetime
    resolved_at: Optional[datetime] = None
    idempotent_replay: bool = False


class PaymentTokenRedeemResponse(BaseModel):
    recommended_conductor_status: str
    recommended_client_status: Literal["REMOTE_CONFIRMED", "REMOTE_REJECTED"]
    decision_code: str
    token: Optional[PaymentTokenOut] = None
    redemption: PaymentTokenRedemptionOut
    status_receipt: Optional[StatusReceiptOut] = None


class ChargeOrderTokenRedeemRequest(BaseModel):
    tx_id: str = Field(..., min_length=8, max_length=120)
    reference_charge_order_id: Optional[str] = Field(default=None, max_length=120)
    amount_bs: Decimal = Field(..., gt=0)
    currency: str = Field(default="BOB", min_length=3, max_length=3)
    observed_at: datetime
    local_status: str = Field(..., min_length=4, max_length=40)
    local_verification_reason: Optional[str] = Field(default=None, max_length=4000)
    payer_user_id: int
    payer_device_id: Optional[str] = Field(default=None, max_length=100)
    payer_cert_thumbprint: Optional[str] = Field(default=None, max_length=200)
    terminal_device_id: Optional[str] = Field(default=None, max_length=100)
    taquilla_id: Optional[int] = None
    raw_payload_json: Optional[str] = None

    @validator("currency")
    def normalize_charge_order_currency(cls, value: str) -> str:
        return value.strip().upper()


class ChargeOrderTokenRedemptionOut(BaseModel):
    redemption_id: UUID
    payment_token_id: UUID
    tx_id: str
    reference_charge_order_id: Optional[str] = None
    usuario_terminal_id: int
    terminal_id: int
    taquilla_id: Optional[int] = None
    backend_status: str
    decision_code: Optional[str] = None
    token_status_after: Optional[str] = None
    rejection_reason: Optional[str] = None
    requested_at: datetime
    resolved_at: Optional[datetime] = None
    idempotent_replay: bool = False


class ChargeOrderTokenRedeemResponse(BaseModel):
    recommended_terminal_status: str
    recommended_client_status: Literal["REMOTE_CONFIRMED", "REMOTE_REJECTED"]
    decision_code: str
    token: Optional[PaymentTokenOut] = None
    redemption: ChargeOrderTokenRedemptionOut
    status_receipt: Optional[StatusReceiptOut] = None


class PaymentTokenRevokeRequest(BaseModel):
    reason: str = Field(..., min_length=4, max_length=255)


class WalletCreditRequest(BaseModel):
    amount_bs: Decimal = Field(..., gt=0)
    description: Optional[str] = Field(default=None, max_length=255)


class IssuerConfigOut(BaseModel):
    issuer: str
    key_id: str
    algorithm: str
    public_key_pem: str
    public_key_fingerprint: str
    fetched_at: datetime


class PaymentSyncFeedOut(BaseModel):
    issuer: str
    generated_at: datetime
    receipts: List[StatusReceiptOut]


class PaymentRedemptionStatusResponse(BaseModel):
    decision_code: str
    recommended_conductor_status: str
    recommended_client_status: Literal["REMOTE_CONFIRMED", "REMOTE_REJECTED"]
    token: PaymentTokenOut
    redemption: PaymentTokenRedemptionOut
    status_receipt: Optional[StatusReceiptOut] = None


if PYDANTIC_V2:
    PaymentTokenVerifyResponse.model_rebuild()
else:  # pragma: no cover - pydantic v1 fallback
    PaymentTokenVerifyResponse.update_forward_refs()
