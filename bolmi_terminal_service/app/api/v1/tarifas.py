from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, require_roles
from app.models.models import TarifaPasaje
from app.schemas.common import PageMeta
from app.schemas.tarifas import FareCreate, FareListResponse, FareOut, FareUpdate

router = APIRouter(prefix="/api/v1/fares", tags=["Fares"])

READ_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]
WRITE_ROLES = ["ADMIN_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]


def _validate_total(payload: FareCreate | FareUpdate) -> None:
    passenger = Decimal(str(getattr(payload, "passenger_amount_bs", 0) or 0))
    terminal_fee = Decimal(str(getattr(payload, "terminal_fee_bs", 0) or 0))
    total = getattr(payload, "total_amount_bs", None)
    if total is None:
        return
    if Decimal(str(total)) <= Decimal("0.00"):
        raise HTTPException(status_code=400, detail="total_amount_bs debe ser mayor a cero")
    expected = (passenger + terminal_fee).quantize(Decimal("0.01"))
    actual = Decimal(str(total)).quantize(Decimal("0.01"))
    if actual != expected:
        raise HTTPException(status_code=400, detail="La tarifa debe cumplir total_amount_bs = passenger_amount_bs + terminal_fee_bs")


@router.get("", response_model=FareListResponse)
def list_fares(
    terminal_id: int | None = None,
    empresa_transporte_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)

    stmt = select(TarifaPasaje)
    count_stmt = select(func.count()).select_from(TarifaPasaje)
    scoped_terminal_id = terminal_id or principal.terminal_id
    if scoped_terminal_id is not None:
        stmt = stmt.where(TarifaPasaje.terminal_id == scoped_terminal_id)
        count_stmt = count_stmt.where(TarifaPasaje.terminal_id == scoped_terminal_id)
    if empresa_transporte_id is not None:
        stmt = stmt.where(TarifaPasaje.empresa_transporte_id == empresa_transporte_id)
        count_stmt = count_stmt.where(TarifaPasaje.empresa_transporte_id == empresa_transporte_id)

    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(TarifaPasaje.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return FareListResponse(items=[FareOut.model_validate(item) for item in items], meta=PageMeta(page=page, page_size=page_size, total=total))


@router.post("", response_model=FareOut, status_code=status.HTTP_201_CREATED)
def create_fare(
    payload: FareCreate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    if principal.terminal_id is not None and payload.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Tarifa fuera del alcance del terminal autenticado")
    _validate_total(payload)
    fare = TarifaPasaje(**payload.model_dump())
    db.add(fare)
    db.commit()
    db.refresh(fare)
    return FareOut.model_validate(fare)


@router.get("/{fare_id}", response_model=FareOut)
def get_fare(
    fare_id: int,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    fare = db.execute(select(TarifaPasaje).where(TarifaPasaje.id == fare_id)).scalar_one_or_none()
    if not fare:
        raise HTTPException(status_code=404, detail="Tarifa no encontrada")
    if principal.terminal_id is not None and fare.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Tarifa fuera del alcance del terminal autenticado")
    return FareOut.model_validate(fare)


@router.patch("/{fare_id}", response_model=FareOut)
def update_fare(
    fare_id: int,
    payload: FareUpdate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    fare = db.execute(select(TarifaPasaje).where(TarifaPasaje.id == fare_id)).scalar_one_or_none()
    if not fare:
        raise HTTPException(status_code=404, detail="Tarifa no encontrada")
    if principal.terminal_id is not None and fare.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Tarifa fuera del alcance del terminal autenticado")

    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(fare, key, value)
    _validate_total(fare)
    db.commit()
    db.refresh(fare)
    return FareOut.model_validate(fare)


@router.delete("/{fare_id}", response_model=FareOut)
def delete_fare(
    fare_id: int,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    fare = db.execute(select(TarifaPasaje).where(TarifaPasaje.id == fare_id)).scalar_one_or_none()
    if not fare:
        raise HTTPException(status_code=404, detail="Tarifa no encontrada")
    if principal.terminal_id is not None and fare.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Tarifa fuera del alcance del terminal autenticado")

    fare.status = "INACTIVE"
    db.commit()
    db.refresh(fare)
    return FareOut.model_validate(fare)
