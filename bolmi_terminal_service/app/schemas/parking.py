from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PageMeta
from app.schemas.ordenes import ChargeOrderOut


class ParkingTarifaBase(BaseModel):
    terminal_id: Optional[int] = None
    code: Optional[str] = Field(default=None, max_length=40)
    name: Optional[str] = Field(default=None, max_length=160)
    tolerance_minutes: Optional[int] = Field(default=10, ge=0)
    fraction_minutes: Optional[int] = Field(default=30, ge=1)
    base_amount_bs: Optional[float] = Field(default=0, ge=0)
    fraction_amount_bs: Optional[float] = Field(default=0, ge=0)
    max_amount_bs: Optional[float] = Field(default=None, ge=0)
    lost_ticket_amount_bs: Optional[float] = Field(default=None, ge=0)
    currency: Optional[str] = Field(default="BOB", min_length=3, max_length=3)
    estado: Optional[str] = Field(default="ACTIVO", max_length=20)
    metadata_json: Optional[str] = None


class ParkingTarifaCreate(ParkingTarifaBase):
    terminal_id: int
    code: str = Field(..., max_length=40)
    name: str = Field(..., max_length=160)


class ParkingTarifaUpdate(ParkingTarifaBase):
    pass


class ParkingTarifaOut(ParkingTarifaBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    terminal_id: int
    code: str
    name: str
    tolerance_minutes: int
    fraction_minutes: int
    base_amount_bs: float
    fraction_amount_bs: float
    currency: str
    estado: str
    created_at: datetime
    updated_at: datetime


class ParkingTarifaListResponse(BaseModel):
    items: List[ParkingTarifaOut]
    meta: PageMeta


class ParkingLaneBase(BaseModel):
    terminal_id: Optional[int] = None
    codigo: Optional[str] = Field(default=None, max_length=40)
    nombre: Optional[str] = Field(default=None, max_length=120)
    lane_type: Optional[str] = Field(default="ENTRY", max_length=20)
    camera_code: Optional[str] = Field(default=None, max_length=60)
    barrier_code: Optional[str] = Field(default=None, max_length=60)
    estado: Optional[str] = Field(default="ACTIVO", max_length=20)
    metadata_json: Optional[str] = None


class ParkingLaneCreate(ParkingLaneBase):
    terminal_id: int
    codigo: str = Field(..., max_length=40)
    nombre: str = Field(..., max_length=120)


class ParkingLaneUpdate(ParkingLaneBase):
    pass


class ParkingLaneOut(ParkingLaneBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    terminal_id: int
    codigo: str
    nombre: str
    lane_type: str
    estado: str
    created_at: datetime
    updated_at: datetime


class ParkingLaneListResponse(BaseModel):
    items: List[ParkingLaneOut]
    meta: PageMeta


# ── Merged from ticketing service ──────────────────────────────────────────────

class ParkingPlateEventIngestRequest(BaseModel):
    terminal_id: Optional[int] = None
    parking_lane_id: Optional[int] = None
    parking_tarifa_id: Optional[int] = None
    plate_number: str = Field(..., min_length=4, max_length=32)
    event_type: str = Field(..., max_length=20)
    source_type: str = Field(default="MANUAL", max_length=20)
    gate_code: Optional[str] = Field(default=None, max_length=40)
    capture_image_url: Optional[str] = Field(default=None, max_length=255)
    raw_payload_json: Optional[str] = None
    correlation_key: Optional[str] = Field(default=None, max_length=120)
    occurred_at: Optional[datetime] = None
    vehicle_category: Optional[str] = Field(default=None, max_length=40)


class ParkingPlateEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    terminal_id: int
    parking_lane_id: Optional[int] = None
    plate_number: str
    event_type: str
    source_type: str
    gate_code: Optional[str] = None
    capture_image_url: Optional[str] = None
    raw_payload_json: Optional[str] = None
    correlation_key: Optional[str] = None
    occurred_at: datetime
    created_at: datetime


class ParkingStayOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    terminal_id: int
    parking_tarifa_id: Optional[int] = None
    plate_number: str
    entry_event_id: Optional[int] = None
    exit_event_id: Optional[int] = None
    entry_at: Optional[datetime] = None
    exit_at: Optional[datetime] = None
    stayed_minutes: Optional[int] = None
    total_amount_bs: float
    currency: str
    status: str
    charge_order_id: Optional[int] = None
    payment_validation_status: str
    barrier_status: str
    vehicle_category: Optional[str] = None
    pricing_snapshot_json: Optional[str] = None
    audit_log_json: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class ParkingStayListResponse(BaseModel):
    items: List[ParkingStayOut]
    meta: PageMeta


class BarrierAuthorizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    parking_stay_id: int
    decision: str
    reason: Optional[str] = None
    gate_code: Optional[str] = None
    expires_at: Optional[datetime] = None
    consumed_at: Optional[datetime] = None
    created_at: datetime


class BarrierAuthorizationListResponse(BaseModel):
    items: List[BarrierAuthorizationOut]
    meta: PageMeta


class ParkingQuoteOut(BaseModel):
    terminal_id: int
    parking_tarifa_id: Optional[int] = None
    plate_number: str
    stayed_minutes: int
    billable_minutes: int
    currency: str
    total_amount_bs: float
    pricing_snapshot_json: str


class ParkingEventIngestOut(BaseModel):
    event: ParkingPlateEventOut
    stay: ParkingStayOut
    quote: Optional[ParkingQuoteOut] = None


class ParkingChargeOrderCreate(BaseModel):
    buyer_reference: Optional[str] = Field(default=None, max_length=120)
    taquilla_id: Optional[int] = None
    caja_sesion_id: Optional[int] = None
    expires_at: Optional[datetime] = None


class BarrierAuthorizationRequest(BaseModel):
    gate_code: Optional[str] = Field(default=None, max_length=40)
    allow_deferred_exit: bool = False
    reason: Optional[str] = Field(default=None, max_length=255)


class ParkingChargeOrderOut(BaseModel):
    stay: ParkingStayOut
    order: ChargeOrderOut
