from __future__ import annotations

from datetime import datetime, date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status, Body
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, aliased
from sqlalchemy import func, and_

from app.core.db import get_db
from app.core.security import Principal, get_current_principal, require_roles
from app.models.models import (
    Localizacion,
    RecorridoReal,
    Ruta,
    RutaVivo,
    UsuarioSindicato,
    Vehiculo,
    Viaje,
    ViajeIncidencia,
)
from app.schemas.viajes import (
    LocalizacionOut,
    RecorridoBatchIn,
    RutaVivoOut,
    RutaVivoDetalleOut,
    ViajeIncidenciaCreate,
    ViajeIncidenciaOut,
    ViajeDetalleOut,
    ViajeFinishRequest,
    ViajeOut,
    ViajeStartRequest,
    ViajeUltimaUbicacionOut,
    ViajeUpdate,
)

router = APIRouter(prefix="/viajes", tags=["viajes"])

READ_ROLES = ["CONDUCTOR", "ADMIN_SINDICATO", "PRESIDENTE"]
WRITE_ROLES = ["CONDUCTOR", "ADMIN_SINDICATO", "PRESIDENTE"]
ADMIN_ROLES = ["ADMIN_SINDICATO", "PRESIDENTE"]


def _ensure_role(principal: Principal, allowed: List[str]):
    if principal.role not in allowed:
        raise HTTPException(status_code=403, detail="Insufficient role")


def _ensure_same_sindicato(db: Session, usuario_sindicato_id: int, principal: Principal) -> UsuarioSindicato:
    us = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == usuario_sindicato_id).first()
    if not us or us.sindicato_id != principal.sindicato_id:
        raise HTTPException(status_code=400, detail="usuario_sindicato_id no pertenece a tu sindicato")
    return us


def _resolve_conductor_usid(payload_usid: Optional[int], principal: Principal) -> int:
    if principal.role == "CONDUCTOR":
        return principal.usuario_sindicato_id
    return payload_usid or principal.usuario_sindicato_id


def _resolve_vehiculo_id(db: Session, usuario_sindicato_id: int, vehiculo_id: Optional[int]) -> int:
    if vehiculo_id is not None:
        v = db.query(Vehiculo).filter(Vehiculo.id == vehiculo_id).first()
        if not v:
            raise HTTPException(status_code=400, detail="vehiculo_id no existe")
        if v.usuario_sindicato_id != usuario_sindicato_id:
            raise HTTPException(status_code=400, detail="vehiculo_id no pertenece al conductor")
        if v.estado and v.estado != "ACTIVO":
            raise HTTPException(status_code=400, detail="vehiculo_id no está ACTIVO")
        return int(v.id)

    v = (
        db.query(Vehiculo)
        .filter(Vehiculo.usuario_sindicato_id == usuario_sindicato_id)
        .filter((Vehiculo.estado == None) | (Vehiculo.estado == "ACTIVO"))
        .order_by(Vehiculo.id.desc())
        .first()
    )
    if not v:
        raise HTTPException(status_code=400, detail="No hay vehículo ACTIVO para este conductor")
    return int(v.id)


def _get_viaje_scoped(db: Session, viaje_id: int, principal: Principal) -> Viaje:
    v = db.query(Viaje).filter(Viaje.id == viaje_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Viaje no encontrado")

    if principal.role in ["ADMIN_SINDICATO", "PRESIDENTE"]:
        us = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == v.usuario_sindicato_id).first()
        if not us or us.sindicato_id != principal.sindicato_id:
            raise HTTPException(status_code=403, detail="Viaje fuera de tu sindicato")
        return v

    if getattr(principal, "usuario_sindicato_id", None) is None:
        raise HTTPException(status_code=403, detail="Principal sin usuario_sindicato_id")
    if v.usuario_sindicato_id != principal.usuario_sindicato_id:
        raise HTTPException(status_code=403, detail="No puedes acceder a viajes de otro conductor")

    return v
# ==========================
# HEATMAP - ULTIMAS UBICACIONES
# ==========================

@router.get(
    "/ultimas",
    response_model=List[ViajeUltimaUbicacionOut],
    dependencies=[Depends(require_roles(ADMIN_ROLES))],
)
def get_ultimas_ubicaciones(
    limit: int = 200,
    solo_tracking_activo: bool = True,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    """
    Devuelve la última localización POR VIAJE ACTIVO para el sindicato del
    usuario, enriquecida con matrícula del vehículo, nombre de ruta y
    segundos transcurridos desde la última posición reportada.

    Pensado para alimentar el dashboard de tiempo real (HU-020) sin tener
    que pedir /detalle por cada viaje.
    """

    last_rr = (
        db.query(
            RecorridoReal.ruta_vivo_id.label("rv_id"),
            func.max(RecorridoReal.orden).label("max_orden"),
        )
        .group_by(RecorridoReal.ruta_vivo_id)
        .subquery()
    )

    rr_last = aliased(RecorridoReal)
    loc = aliased(Localizacion)
    us = aliased(UsuarioSindicato)

    q = (
        db.query(Viaje, RutaVivo, loc, Vehiculo, Ruta)
        .join(us, us.id == Viaje.usuario_sindicato_id)
        .join(RutaVivo, RutaVivo.id == Viaje.ruta_vivo_id)
        .join(last_rr, last_rr.c.rv_id == RutaVivo.id)
        .join(
            rr_last,
            and_(
                rr_last.ruta_vivo_id == RutaVivo.id,
                rr_last.orden == last_rr.c.max_orden,
            ),
        )
        .join(loc, loc.id == rr_last.localizacion_id)
        .outerjoin(Vehiculo, Vehiculo.id == Viaje.vehiculo_id)
        .outerjoin(Ruta, Ruta.id == Viaje.ruta_id)
        .filter(us.sindicato_id == principal.sindicato_id)
        .filter(Viaje.estado == "ACTIVO")
    )

    if solo_tracking_activo:
        q = q.filter(RutaVivo.estado == "ACTIVO")

    rows = q.order_by(Viaje.id.desc()).limit(limit).all()

    now = datetime.utcnow()
    result: List[dict] = []
    for (v, rv, l, veh, ruta) in rows:
        loc_payload = LocalizacionOut.model_validate(l).dict() if l else None
        segundos_desde_ultima: Optional[int] = None
        if l is not None and l.hora is not None:
            try:
                delta = (now - l.hora).total_seconds()
                if delta >= 0:
                    segundos_desde_ultima = int(delta)
            except Exception:
                segundos_desde_ultima = None

        result.append({
            "viaje_id": v.id,
            "ruta_vivo_id": rv.id,
            "usuario_sindicato_id": v.usuario_sindicato_id,
            "ruta_id": v.ruta_id,
            "vehiculo_id": v.vehiculo_id,
            "viaje_estado": v.estado,
            "tracking_estado": rv.estado,
            "ruta_nombre": ruta.nombre if ruta else None,
            "matricula": veh.matricula if veh else None,
            "segundos_desde_ultima": segundos_desde_ultima,
            "ultima_localizacion": loc_payload,
        })

    return result


# ==========================
# VIAJES - CRUD / FLOW
# ==========================

@router.post(
    "/start",
    response_model=ViajeOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(WRITE_ROLES))],
)
def start_viaje(
    payload: ViajeStartRequest,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    _ensure_role(principal, READ_ROLES)

    usuario_sindicato_id = _resolve_conductor_usid(payload.usuario_sindicato_id, principal)

    if principal.role in ADMIN_ROLES and usuario_sindicato_id != principal.usuario_sindicato_id:
        _ensure_same_sindicato(db, usuario_sindicato_id, principal)

    ruta = db.query(Ruta).filter(Ruta.id == payload.ruta_id).first()
    if not ruta:
        raise HTTPException(status_code=400, detail="ruta_id no existe")
    if ruta.estado and ruta.estado != "ACTIVO":
        raise HTTPException(status_code=400, detail="ruta_id no está ACTIVA")

    vehiculo_id = _resolve_vehiculo_id(db, usuario_sindicato_id, payload.vehiculo_id)

    rv = RutaVivo(estado="ACTIVO", hora_inicio=datetime.utcnow())
    db.add(rv)
    db.flush()

    vj = Viaje(
        pagado="NO",
        fecha=date.today(),
        hora_inicio=datetime.utcnow(),
        estado="ACTIVO",
        usuario_sindicato_id=usuario_sindicato_id,
        ruta_id=payload.ruta_id,
        ruta_vivo_id=rv.id,
        vehiculo_id=vehiculo_id,
    )
    db.add(vj)

    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail="Conflicto al crear viaje") from e

    db.refresh(vj)
    return vj


@router.post(
    "/{viaje_id:int}/finish",
    response_model=ViajeOut,
    dependencies=[Depends(require_roles(WRITE_ROLES))],
)
def finish_viaje(
    viaje_id: int,
    payload: ViajeFinishRequest = Body(default=ViajeFinishRequest()),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    vj = db.query(Viaje).filter(Viaje.id == viaje_id).first()
    if not vj:
        raise HTTPException(status_code=404, detail="Viaje no encontrado")

    if principal.role in ADMIN_ROLES:
        us = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == vj.usuario_sindicato_id).first()
        if not us or us.sindicato_id != principal.sindicato_id:
            raise HTTPException(status_code=403, detail="Forbidden")
    else:
        if vj.usuario_sindicato_id != principal.usuario_sindicato_id:
            raise HTTPException(status_code=403, detail="Forbidden")

    vj.hora_fin = datetime.utcnow()
    if payload.pagado is not None:
        vj.pagado = payload.pagado

    rv = db.query(RutaVivo).filter(RutaVivo.id == vj.ruta_vivo_id).first()
    if rv:
        rv.hora_final = datetime.utcnow()
        rv.estado = "FINALIZADO"

    db.commit()
    db.refresh(vj)
    return vj


@router.post(
    "/{viaje_id:int}/incidencias",
    response_model=ViajeIncidenciaOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(WRITE_ROLES))],
)
def reportar_incidencia_viaje(
    viaje_id: int,
    payload: ViajeIncidenciaCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    viaje = _get_viaje_scoped(db, viaje_id, principal)

    # HU-007: una incidencia es un evento operativo del viaje en curso.
    # Aceptarla sobre un viaje FINALIZADO/INACTIVO genera registros
    # huérfanos: ya no hay ruta_vivo activa, ya no hay vehículo asignado
    # en operación, y el conductor no debería estar reportando porque el
    # turno terminó. Devolvemos 409 con un mensaje claro que la app pueda
    # mostrar al usuario y NO encolar para reintento.
    if (viaje.estado or "").upper() != "ACTIVO":
        raise HTTPException(
            status_code=409,
            detail="El viaje no está activo; inicia una ruta para reportar incidencias.",
        )

    incidencia = ViajeIncidencia(
        viaje_id=viaje.id,
        usuario_sindicato_id=viaje.usuario_sindicato_id,
        vehiculo_id=viaje.vehiculo_id,
        ruta_id=viaje.ruta_id,
        tipo=payload.tipo,
        subtipo=payload.subtipo,
        detalle=payload.detalle,
        direccion=payload.direccion,
        latitud=payload.latitud,
        longitud=payload.longitud,
        reportado_en=payload.hora_reporte or datetime.utcnow(),
        estado="REPORTADO",
        origen="CONDUCTOR_APP" if principal.role == "CONDUCTOR" else "BACKOFFICE",
    )
    db.add(incidencia)

    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Conflicto al registrar la incidencia del viaje",
        ) from e

    db.refresh(incidencia)
    return incidencia


@router.get(
    "/{viaje_id:int}/incidencias",
    response_model=List[ViajeIncidenciaOut],
    dependencies=[Depends(require_roles(READ_ROLES))],
)
def listar_incidencias_viaje(
    viaje_id: int,
    solo_abiertas: bool = False,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    viaje = _get_viaje_scoped(db, viaje_id, principal)

    q = db.query(ViajeIncidencia).filter(ViajeIncidencia.viaje_id == viaje.id)
    if solo_abiertas:
        q = q.filter(ViajeIncidencia.estado.in_(["REPORTADO", "EN_PROCESO"]))

    return q.order_by(
        ViajeIncidencia.reportado_en.desc(),
        ViajeIncidencia.id.desc(),
    ).all()




# ==========================
# LISTADOS
# ==========================

@router.get("/me", response_model=List[ViajeOut], dependencies=[Depends(require_roles(READ_ROLES))])
def list_my_viajes(
    estado: Optional[str] = None,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    q = db.query(Viaje).filter(Viaje.usuario_sindicato_id == principal.usuario_sindicato_id)
    if estado:
        q = q.filter(Viaje.estado == estado)
    return q.order_by(Viaje.id.desc()).all()


@router.get("", response_model=List[ViajeOut], dependencies=[Depends(require_roles(ADMIN_ROLES))])
def list_viajes(
    usuario_sindicato_id: Optional[int] = None,
    ruta_id: Optional[int] = None,
    estado: Optional[str] = None,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    q = (
        db.query(Viaje)
        .join(UsuarioSindicato, UsuarioSindicato.id == Viaje.usuario_sindicato_id)
        .filter(UsuarioSindicato.sindicato_id == principal.sindicato_id)
    )
    if usuario_sindicato_id is not None:
        q = q.filter(Viaje.usuario_sindicato_id == usuario_sindicato_id)
    if ruta_id is not None:
        q = q.filter(Viaje.ruta_id == ruta_id)
    if estado:
        q = q.filter(Viaje.estado == estado)
    return q.order_by(Viaje.id.desc()).all()


# ==========================
# GET/UPDATE/DELETE (robusto con :int)
# ==========================

@router.get("/{viaje_id:int}", response_model=ViajeOut, dependencies=[Depends(require_roles(READ_ROLES))])
def get_viaje(
    viaje_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    vj = db.query(Viaje).filter(Viaje.id == viaje_id).first()
    if not vj:
        raise HTTPException(status_code=404, detail="Viaje no encontrado")

    if principal.role in ADMIN_ROLES:
        us = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == vj.usuario_sindicato_id).first()
        if not us or us.sindicato_id != principal.sindicato_id:
            raise HTTPException(status_code=403, detail="Forbidden")
    else:
        if vj.usuario_sindicato_id != principal.usuario_sindicato_id:
            raise HTTPException(status_code=403, detail="Forbidden")
    return vj


@router.put("/{viaje_id:int}", response_model=ViajeOut, dependencies=[Depends(require_roles(ADMIN_ROLES))])
def update_viaje(
    viaje_id: int,
    payload: ViajeUpdate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    vj = db.query(Viaje).filter(Viaje.id == viaje_id).first()
    if not vj:
        raise HTTPException(status_code=404, detail="Viaje no encontrado")

    us = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == vj.usuario_sindicato_id).first()
    if not us or us.sindicato_id != principal.sindicato_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    if payload.pagado is not None:
        vj.pagado = payload.pagado
    if payload.estado is not None:
        vj.estado = payload.estado
    if payload.ruta_id is not None:
        ruta = db.query(Ruta).filter(Ruta.id == payload.ruta_id).first()
        if not ruta:
            raise HTTPException(status_code=400, detail="ruta_id no existe")
        vj.ruta_id = payload.ruta_id
    if payload.vehiculo_id is not None:
        _resolve_vehiculo_id(db, vj.usuario_sindicato_id, payload.vehiculo_id)
        vj.vehiculo_id = payload.vehiculo_id

    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail="Conflicto al actualizar") from e

    db.refresh(vj)
    return vj


@router.delete("/{viaje_id:int}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_roles(ADMIN_ROLES))])
def delete_viaje(
    viaje_id: int,
    hard: bool = False,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    vj = db.query(Viaje).filter(Viaje.id == viaje_id).first()
    if not vj:
        raise HTTPException(status_code=404, detail="Viaje no encontrado")

    us = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == vj.usuario_sindicato_id).first()
    if not us or us.sindicato_id != principal.sindicato_id:
        raise HTTPException(status_code=403, detail="Forbidden")

    if hard:
        rr_rows = db.query(RecorridoReal).filter(RecorridoReal.ruta_vivo_id == vj.ruta_vivo_id).all()
        loc_ids = [r.localizacion_id for r in rr_rows]

        db.query(RecorridoReal).filter(RecorridoReal.ruta_vivo_id == vj.ruta_vivo_id).delete()
        if loc_ids:
            db.query(Localizacion).filter(Localizacion.id.in_(loc_ids)).delete(synchronize_session=False)

        rv = db.query(RutaVivo).filter(RutaVivo.id == vj.ruta_vivo_id).first()
        if rv:
            db.delete(rv)

        db.delete(vj)
    else:
        vj.estado = "INACTIVO"

    db.commit()
    return None


# ==========================
# RUTA VIVO
# ==========================

@router.get(
    "/ruta-vivo/{ruta_vivo_id:int}",
    response_model=RutaVivoOut,
    dependencies=[Depends(require_roles(READ_ROLES))],
)
def get_ruta_vivo(
    ruta_vivo_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    rv = db.query(RutaVivo).filter(RutaVivo.id == ruta_vivo_id).first()
    if not rv:
        raise HTTPException(status_code=404, detail="RutaVivo no encontrada")

    vj = db.query(Viaje).filter(Viaje.ruta_vivo_id == ruta_vivo_id).first()
    if not vj:
        raise HTTPException(status_code=404, detail="RutaVivo sin viaje asociado")

    if principal.role in ADMIN_ROLES:
        us = db.query(UsuarioSindicato).filter(UsuarioSindicato.id == vj.usuario_sindicato_id).first()
        if not us or us.sindicato_id != principal.sindicato_id:
            raise HTTPException(status_code=403, detail="Forbidden")
    else:
        if vj.usuario_sindicato_id != principal.usuario_sindicato_id:
            raise HTTPException(status_code=403, detail="Forbidden")

    return rv


# ==========================
# PUNTOS (POST y GET) + DETALLE
# ==========================

@router.post(
    "/{viaje_id:int}/puntos",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(WRITE_ROLES))],
)
def add_puntos_viaje(
    viaje_id: int,
    payload: RecorridoBatchIn,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    _ensure_role(principal, WRITE_ROLES)
    v = _get_viaje_scoped(db, viaje_id, principal)

    if not v.ruta_vivo_id:
        raise HTTPException(status_code=400, detail="El viaje no tiene ruta_vivo_id (inicia el viaje primero)")

    if not payload.puntos:
        raise HTTPException(status_code=400, detail="puntos vacío")

    rv = db.query(RutaVivo).filter(RutaVivo.id == v.ruta_vivo_id).first()
    if not rv:
        raise HTTPException(status_code=404, detail="RutaVivo no encontrado")

    max_orden = (
        db.query(func.coalesce(func.max(RecorridoReal.orden), 0))
        .filter(RecorridoReal.ruta_vivo_id == int(v.ruta_vivo_id))
        .scalar()
    ) or 0

    inserted = 0
    orden = int(max_orden)
    last_loc: Optional[Localizacion] = None

    for p in payload.puntos:
        orden += 1
        loc = Localizacion(
            direccion=p.direccion,
            latitud=p.latitud,
            longitud=p.longitud,
            hora=p.hora or datetime.utcnow(),
            estado="ACTIVO",
        )
        db.add(loc)
        db.flush()

        rr = RecorridoReal(
            orden=orden,
            localizacion_id=loc.id,
            ruta_vivo_id=int(v.ruta_vivo_id),
        )
        db.add(rr)
        inserted += 1
        last_loc = loc

    # HU-026: detección de desvíos. La evaluamos contra el último punto
    # del batch para no spamear cuando llega lote grande. Cualquier fallo
    # se loguea y se ignora — la inserción del punto NO debe romper si
    # la detección falla (tabla missing, ruta sin trazo, etc.).
    desvio_alerta = None
    if last_loc is not None:
        try:
            from app.services.desvio_detector import evaluate_punto
            desvio_alerta = evaluate_punto(db, v, last_loc)
        except Exception:
            import logging
            logging.getLogger("viajes_puntos").warning(
                "desvio_detector falló al evaluar punto del viaje_id=%s", viaje_id,
                exc_info=True,
            )

    db.commit()
    response = {
        "insertados": inserted,
        "ruta_vivo_id": int(v.ruta_vivo_id),
        "viaje_id": viaje_id,
    }
    if desvio_alerta is not None:
        response["desvio_alerta_id"] = desvio_alerta.id
    return response


@router.get(
    "/{viaje_id:int}/detalle",
    response_model=ViajeDetalleOut,
    dependencies=[Depends(require_roles(READ_ROLES))],
)
def get_viaje_detalle(
    viaje_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    v = _get_viaje_scoped(db, viaje_id, principal)

    full = (
        db.query(Viaje)
        .options(
            joinedload(Viaje.ruta_vivo)
            .joinedload(RutaVivo.recorrido)
            .joinedload(RecorridoReal.localizacion)
        )
        .filter(Viaje.id == v.id)
        .first()
    )
    if not full:
        raise HTTPException(status_code=404, detail="Viaje no encontrado")

    ultima = None
    if full.ruta_vivo and full.ruta_vivo.recorrido:
        rr_last = max(full.ruta_vivo.recorrido, key=lambda r: r.orden or 0)
        ultima = rr_last.localizacion

    data = full
    return {
        **ViajeOut.model_validate(data).dict(),
        "ruta_vivo": RutaVivoDetalleOut.model_validate(data.ruta_vivo).dict() if data.ruta_vivo else None,
        "ultima_localizacion": LocalizacionOut.model_validate(ultima).dict() if ultima else None,
    }


@router.get(
    "/{viaje_id:int}/puntos",
    response_model=List[LocalizacionOut],
    dependencies=[Depends(require_roles(READ_ROLES))],
)
def get_viaje_puntos(
    viaje_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    v = _get_viaje_scoped(db, viaje_id, principal)

    rows = (
        db.query(Localizacion)
        .join(RecorridoReal, RecorridoReal.localizacion_id == Localizacion.id)
        .filter(RecorridoReal.ruta_vivo_id == v.ruta_vivo_id)
        .order_by(RecorridoReal.orden.asc())
        .all()
    )
    return rows
