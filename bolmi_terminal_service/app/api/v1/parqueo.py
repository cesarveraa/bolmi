from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, require_roles
from app.models.models import ParkingLane, ParkingTarifa
from app.schemas.common import PageMeta
from app.schemas.parking import (
    ParkingLaneCreate,
    ParkingLaneListResponse,
    ParkingLaneOut,
    ParkingLaneUpdate,
    ParkingTarifaCreate,
    ParkingTarifaListResponse,
    ParkingTarifaOut,
    ParkingTarifaUpdate,
)

router = APIRouter(prefix="/api/v1/parqueo", tags=["Parqueo"])

READ_ROLES = ["ADMIN_TERMINAL", "CAJERO_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]
WRITE_ROLES = ["ADMIN_TERMINAL", "SUPER_ADMIN", "ADMIN_GLOBAL"]


@router.get("/tarifas", response_model=ParkingTarifaListResponse)
def list_parking_tarifas(
    terminal_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)
    stmt = select(ParkingTarifa)
    count_stmt = select(func.count()).select_from(ParkingTarifa)
    scoped_terminal_id = terminal_id or principal.terminal_id
    if scoped_terminal_id is not None:
        stmt = stmt.where(ParkingTarifa.terminal_id == scoped_terminal_id)
        count_stmt = count_stmt.where(ParkingTarifa.terminal_id == scoped_terminal_id)
    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(ParkingTarifa.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return ParkingTarifaListResponse(items=items, meta=PageMeta(page=page, page_size=page_size, total=total))


@router.post("/tarifas", response_model=ParkingTarifaOut, status_code=status.HTTP_201_CREATED)
def create_parking_tarifa(
    payload: ParkingTarifaCreate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    if principal.terminal_id is not None and payload.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Tarifa de parqueo fuera del alcance del terminal autenticado")
    tarifa = ParkingTarifa(**payload.model_dump())
    db.add(tarifa)
    db.commit()
    db.refresh(tarifa)
    return tarifa


@router.get("/tarifas/{tarifa_id}", response_model=ParkingTarifaOut)
def get_parking_tarifa(
    tarifa_id: int,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    tarifa = db.execute(select(ParkingTarifa).where(ParkingTarifa.id == tarifa_id)).scalar_one_or_none()
    if not tarifa:
        raise HTTPException(status_code=404, detail="Tarifa de parqueo no encontrada")
    if principal.terminal_id is not None and tarifa.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Tarifa de parqueo fuera del alcance del terminal autenticado")
    return tarifa


@router.patch("/tarifas/{tarifa_id}", response_model=ParkingTarifaOut)
def update_parking_tarifa(
    tarifa_id: int,
    payload: ParkingTarifaUpdate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    tarifa = db.execute(select(ParkingTarifa).where(ParkingTarifa.id == tarifa_id)).scalar_one_or_none()
    if not tarifa:
        raise HTTPException(status_code=404, detail="Tarifa de parqueo no encontrada")
    if principal.terminal_id is not None and tarifa.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Tarifa de parqueo fuera del alcance del terminal autenticado")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(tarifa, key, value)
    db.commit()
    db.refresh(tarifa)
    return tarifa


@router.delete("/tarifas/{tarifa_id}", response_model=ParkingTarifaOut)
def delete_parking_tarifa(
    tarifa_id: int,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    tarifa = db.execute(select(ParkingTarifa).where(ParkingTarifa.id == tarifa_id)).scalar_one_or_none()
    if not tarifa:
        raise HTTPException(status_code=404, detail="Tarifa de parqueo no encontrada")
    if principal.terminal_id is not None and tarifa.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Tarifa de parqueo fuera del alcance del terminal autenticado")
    tarifa.estado = "INACTIVO"
    db.commit()
    db.refresh(tarifa)
    return tarifa


@router.get("/carriles", response_model=ParkingLaneListResponse)
def list_parking_lanes(
    terminal_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)
    stmt = select(ParkingLane)
    count_stmt = select(func.count()).select_from(ParkingLane)
    scoped_terminal_id = terminal_id or principal.terminal_id
    if scoped_terminal_id is not None:
        stmt = stmt.where(ParkingLane.terminal_id == scoped_terminal_id)
        count_stmt = count_stmt.where(ParkingLane.terminal_id == scoped_terminal_id)
    total = db.execute(count_stmt).scalar_one()
    items = list(
        db.execute(
            stmt.order_by(ParkingLane.id.desc()).offset((page - 1) * page_size).limit(page_size),
        ).scalars().all(),
    )
    return ParkingLaneListResponse(items=items, meta=PageMeta(page=page, page_size=page_size, total=total))


@router.post("/carriles", response_model=ParkingLaneOut, status_code=status.HTTP_201_CREATED)
def create_parking_lane(
    payload: ParkingLaneCreate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    if principal.terminal_id is not None and payload.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Carril de parqueo fuera del alcance del terminal autenticado")
    lane = ParkingLane(**payload.model_dump())
    db.add(lane)
    db.commit()
    db.refresh(lane)
    return lane


@router.patch("/carriles/{lane_id}", response_model=ParkingLaneOut)
def update_parking_lane(
    lane_id: int,
    payload: ParkingLaneUpdate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    lane = db.execute(select(ParkingLane).where(ParkingLane.id == lane_id)).scalar_one_or_none()
    if not lane:
        raise HTTPException(status_code=404, detail="Carril de parqueo no encontrado")
    if principal.terminal_id is not None and lane.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Carril de parqueo fuera del alcance del terminal autenticado")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(lane, key, value)
    db.commit()
    db.refresh(lane)
    return lane


@router.delete("/carriles/{lane_id}", response_model=ParkingLaneOut)
def delete_parking_lane(
    lane_id: int,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    lane = db.execute(select(ParkingLane).where(ParkingLane.id == lane_id)).scalar_one_or_none()
    if not lane:
        raise HTTPException(status_code=404, detail="Carril de parqueo no encontrado")
    if principal.terminal_id is not None and lane.terminal_id != principal.terminal_id:
        raise HTTPException(status_code=403, detail="Carril de parqueo fuera del alcance del terminal autenticado")
    lane.estado = "INACTIVO"
    db.commit()
    db.refresh(lane)
    return lane
