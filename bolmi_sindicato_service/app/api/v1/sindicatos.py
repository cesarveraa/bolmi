from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import select, func

from app.core.db import get_db
from app.core.security import Principal, require_roles, require_same_sindicato_or_superadmin
from app.core.rate_limit import RateLimit, rate_limit
from app.models.models import Sindicato
from app.schemas.sindicato import SindicatoCreate, SindicatoUpdate, SindicatoOut, SindicatoListResponse, PageMeta
from app.core.config import get_settings

settings = get_settings()
router = APIRouter(prefix="/api/v1/sindicatos", tags=["Sindicatos"])


READ_ROLES = ["CONDUCTOR", "ADMIN_SINDICATO", "PRESIDENTE"] + settings.SUPERADMIN_ROLES
WRITE_ROLES = ["ADMIN_SINDICATO", "PRESIDENTE"] + settings.SUPERADMIN_ROLES


@router.get("/me", response_model=SindicatoOut, dependencies=[rate_limit(RateLimit(limit=settings.RATE_LIMIT_DEFAULT_PER_MINUTE))])
def get_my_sindicato(
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    stmt = select(Sindicato).where(Sindicato.id == principal.sindicato_id)
    sindicato = db.execute(stmt).scalar_one_or_none()
    if not sindicato:
        raise HTTPException(status_code=404, detail="Sindicato not found")
    return sindicato


@router.get("", response_model=SindicatoListResponse, dependencies=[rate_limit(RateLimit(limit=settings.RATE_LIMIT_DEFAULT_PER_MINUTE))])
def list_sindicatos(
    search: str | None = None,
    page: int = 1,
    page_size: int = 50,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 200)

    stmt = select(Sindicato)
    count_stmt = select(func.count()).select_from(Sindicato)

    # scope: only superadmins can list all
    if principal.role not in set(settings.SUPERADMIN_ROLES):
        stmt = stmt.where(Sindicato.id == principal.sindicato_id)
        count_stmt = count_stmt.where(Sindicato.id == principal.sindicato_id)

    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(Sindicato.nombre.ilike(like))
        count_stmt = count_stmt.where(Sindicato.nombre.ilike(like))

    total = db.execute(count_stmt).scalar_one()
    stmt = stmt.order_by(Sindicato.id.desc()).offset((page - 1) * page_size).limit(page_size)
    items = list(db.execute(stmt).scalars().all())

    return SindicatoListResponse(items=items, meta=PageMeta(page=page, page_size=page_size, total=total))


@router.post("", response_model=SindicatoOut, status_code=status.HTTP_201_CREATED,
             dependencies=[rate_limit(RateLimit(limit=settings.RATE_LIMIT_WRITE_PER_MINUTE))])
def create_sindicato(
    data: SindicatoCreate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    sindicato = Sindicato(**data.model_dump())
    db.add(sindicato)
    db.commit()
    db.refresh(sindicato)
    return sindicato


@router.get("/{sindicato_id}", response_model=SindicatoOut,
            dependencies=[rate_limit(RateLimit(limit=settings.RATE_LIMIT_DEFAULT_PER_MINUTE))])
def get_sindicato(
    sindicato_id: int,
    principal: Principal = Depends(require_roles(READ_ROLES)),
    db: Session = Depends(get_db),
):
    require_same_sindicato_or_superadmin(sindicato_id, principal)

    sindicato = db.execute(select(Sindicato).where(Sindicato.id == sindicato_id)).scalar_one_or_none()
    if not sindicato:
        raise HTTPException(status_code=404, detail="Sindicato not found")
    return sindicato


@router.put("/{sindicato_id}", response_model=SindicatoOut,
            dependencies=[rate_limit(RateLimit(limit=settings.RATE_LIMIT_WRITE_PER_MINUTE))])
def update_sindicato_put(
    sindicato_id: int,
    data: SindicatoCreate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    require_same_sindicato_or_superadmin(sindicato_id, principal)

    sindicato = db.execute(select(Sindicato).where(Sindicato.id == sindicato_id)).scalar_one_or_none()
    if not sindicato:
        raise HTTPException(status_code=404, detail="Sindicato not found")

    for k, v in data.model_dump().items():
        setattr(sindicato, k, v)

    db.commit()
    db.refresh(sindicato)
    return sindicato


@router.patch("/{sindicato_id}", response_model=SindicatoOut,
              dependencies=[rate_limit(RateLimit(limit=settings.RATE_LIMIT_WRITE_PER_MINUTE))])
def update_sindicato_patch(
    sindicato_id: int,
    data: SindicatoUpdate,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    require_same_sindicato_or_superadmin(sindicato_id, principal)

    sindicato = db.execute(select(Sindicato).where(Sindicato.id == sindicato_id)).scalar_one_or_none()
    if not sindicato:
        raise HTTPException(status_code=404, detail="Sindicato not found")

    payload = data.model_dump(exclude_unset=True)
    if not payload:
        return sindicato

    for k, v in payload.items():
        setattr(sindicato, k, v)

    db.commit()
    db.refresh(sindicato)
    return sindicato


@router.delete("/{sindicato_id}", status_code=status.HTTP_204_NO_CONTENT,
               dependencies=[rate_limit(RateLimit(limit=settings.RATE_LIMIT_WRITE_PER_MINUTE))])
def delete_sindicato(
    sindicato_id: int,
    principal: Principal = Depends(require_roles(WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    require_same_sindicato_or_superadmin(sindicato_id, principal)

    sindicato = db.execute(select(Sindicato).where(Sindicato.id == sindicato_id)).scalar_one_or_none()
    if not sindicato:
        raise HTTPException(status_code=404, detail="Sindicato not found")

    db.delete(sindicato)
    db.commit()
    return None
