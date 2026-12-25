"""HU-026 — Detección de desvíos de ruta.

Compara el último punto reportado por el conductor con el trazo planeado
de la ruta (RecorridoPlaneado + Esquinas) y, si la distancia supera el
umbral configurado, persiste una `DesvioAlerta`.

La función está pensada para invocarse desde dentro de la transacción de
inserción de puntos pero protegerse con try/except externo para no
bloquear el commit del punto si algo sale mal (tabla inexistente, ruta
sin recorrido planeado, etc).

Configuración por ENV (lee del environment del servicio):
- `DESVIO_UMBRAL_METROS`   (default: 150) — umbral en metros.
- `DESVIO_COOLDOWN_SECONDS` (default: 300) — mínimo entre alertas del
  mismo viaje.

`umbral=0` desactiva la detección (modo bypass).
"""

from __future__ import annotations

import logging
import math
import os
from datetime import datetime, timedelta
from typing import Iterable, Optional, Tuple

from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.models.models import (
    AvisoOperativo,
    DesvioAlerta,
    Esquinas,
    Localizacion,
    RecorridoPlaneado,
    UsuarioSindicato,
    Viaje,
)

logger = logging.getLogger("desvio_detector")


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _umbral_metros() -> int:
    return _env_int("DESVIO_UMBRAL_METROS", 150)


def _cooldown_seconds() -> int:
    return _env_int("DESVIO_COOLDOWN_SECONDS", 300)


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371000.0
    rlat1 = math.radians(lat1)
    rlat2 = math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2.0) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return R * c


def _min_distance_to_planned(
    lat: float, lon: float, planned: Iterable[Tuple[float, float]]
) -> Optional[float]:
    best: Optional[float] = None
    for plat, plon in planned:
        d = _haversine_m(lat, lon, plat, plon)
        if best is None or d < best:
            best = d
    return best


def _planned_points_for_ruta(db: Session, ruta_id: int) -> list[Tuple[float, float]]:
    rows = (
        db.query(Esquinas.latitud, Esquinas.longitud)
        .join(RecorridoPlaneado, RecorridoPlaneado.esquinas_id == Esquinas.id)
        .filter(RecorridoPlaneado.ruta_id == ruta_id)
        .order_by(RecorridoPlaneado.orden.asc())
        .all()
    )
    out: list[Tuple[float, float]] = []
    for (lat, lon) in rows:
        if lat is None or lon is None:
            continue
        try:
            out.append((float(lat), float(lon)))
        except (TypeError, ValueError):
            continue
    return out


def evaluate_punto(
    db: Session,
    viaje: Viaje,
    localizacion: Localizacion,
) -> Optional[DesvioAlerta]:
    """Evalúa un punto recién insertado. Devuelve la alerta creada
    (sin commitear) si correspondió generarla, o None.

    El caller es responsable de hacer commit. En caso de excepción
    interna se loguea como warning y se devuelve None (no se propaga).
    """
    umbral = _umbral_metros()
    if umbral <= 0:
        return None

    if localizacion is None or localizacion.latitud is None or localizacion.longitud is None:
        return None

    if not viaje or not viaje.ruta_id or not viaje.ruta_vivo_id:
        return None

    try:
        planned = _planned_points_for_ruta(db, int(viaje.ruta_id))
    except Exception as exc:
        logger.warning("desvio: no se pudo leer recorrido planeado ruta_id=%s: %s", viaje.ruta_id, exc)
        return None

    if not planned:
        # Ruta sin trazo autorizado → no podemos evaluar; degradar silencioso.
        return None

    try:
        lat = float(localizacion.latitud)
        lon = float(localizacion.longitud)
    except (TypeError, ValueError):
        return None

    dist = _min_distance_to_planned(lat, lon, planned)
    if dist is None or dist <= umbral:
        return None

    # Cooldown: si hay una alerta abierta o reciente para este viaje, no spam.
    cooldown = _cooldown_seconds()
    since = datetime.utcnow() - timedelta(seconds=cooldown)
    try:
        recent = (
            db.query(DesvioAlerta)
            .filter(DesvioAlerta.viaje_id == viaje.id)
            .filter(DesvioAlerta.detectado_en >= since)
            .order_by(desc(DesvioAlerta.detectado_en))
            .first()
        )
    except Exception as exc:
        # Caso típico: tabla aún no existe en la DB. Degradamos silencioso.
        logger.warning("desvio: query de cooldown falló (¿tabla inexistente?): %s", exc)
        return None

    if recent is not None:
        return None

    alerta = DesvioAlerta(
        viaje_id=viaje.id,
        ruta_vivo_id=viaje.ruta_vivo_id,
        ruta_id=viaje.ruta_id,
        usuario_sindicato_id=viaje.usuario_sindicato_id,
        vehiculo_id=viaje.vehiculo_id,
        latitud=localizacion.latitud,
        longitud=localizacion.longitud,
        direccion=localizacion.direccion,
        distancia_metros=round(dist, 2),
        umbral_metros=umbral,
        estado="ABIERTA",
        detectado_en=datetime.utcnow(),
    )
    try:
        db.add(alerta)
        db.flush()
    except Exception as exc:
        logger.warning("desvio: no se pudo persistir alerta viaje_id=%s: %s", viaje.id, exc)
        return None
    logger.info(
        "desvio detectado viaje_id=%s ruta_id=%s dist=%.1fm umbral=%dm",
        viaje.id, viaje.ruta_id, dist, umbral,
    )

    # HU-026: notificación al chofer. Generamos un aviso operativo dirigido
    # al conductor del viaje. Es best-effort: si falla (tabla aún no creada,
    # etc.) la alerta de desvío NO se ve afectada.
    _crear_aviso_desvio(db, viaje, alerta, dist, umbral)

    return alerta


def _crear_aviso_desvio(
    db: Session,
    viaje: Viaje,
    alerta: DesvioAlerta,
    dist: float,
    umbral: int,
) -> None:
    """Crea un AvisoOperativo scope=CONDUCTOR para notificar el desvío al
    chofer. El conductor lo recibe vía polling de GET /api/v1/avisos/me."""
    try:
        us = (
            db.query(UsuarioSindicato)
            .filter(UsuarioSindicato.id == viaje.usuario_sindicato_id)
            .first()
        )
        if not us:
            return

        direccion = alerta.direccion or "ubicación no especificada"
        aviso = AvisoOperativo(
            sindicato_id=us.sindicato_id,
            # Aviso generado por el sistema: usamos el propio usid del
            # conductor como autor para satisfacer el FK NOT NULL; el
            # título deja claro que el origen es automático.
            autor_usuario_sindicato_id=viaje.usuario_sindicato_id,
            scope="CONDUCTOR",
            target_usuario_sindicato_id=viaje.usuario_sindicato_id,
            titulo="Desvío de ruta detectado",
            mensaje=(
                f"El sistema detectó un desvío de aproximadamente "
                f"{round(dist)} m respecto al recorrido autorizado "
                f"(umbral {umbral} m), cerca de {direccion}. "
                f"Verifica que estés sobre la ruta asignada."
            ),
            prioridad="ALTA",
            estado="ACTIVO",
            creado_en=datetime.utcnow(),
        )
        db.add(aviso)
        db.flush()
        logger.info(
            "desvio: aviso al chofer creado aviso_id=%s viaje_id=%s",
            aviso.id, viaje.id,
        )
    except Exception as exc:
        logger.warning(
            "desvio: no se pudo crear aviso al chofer viaje_id=%s: %s",
            viaje.id, exc,
        )
