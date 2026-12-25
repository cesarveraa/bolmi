from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict

from app.schemas.common import PageMeta


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    orden_cobro_id: int
    terminal_id: Optional[int] = None
    empresa_transporte_id: Optional[int] = None
    ticket_number: str
    passenger_name: Optional[str] = None
    trip_reference: Optional[str] = None
    total_amount_bs: Decimal
    currency: str
    status: str
    issued_at: datetime


class TicketHistoryResponse(BaseModel):
    items: List[TicketOut]
    meta: PageMeta
