# app/routes/viajes.py
import logging
from typing import List, Optional
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Path, status, Query
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import TokenPayload, get_current_principal
from app.models.models import Localizacion, RecorridoReal, RutaVivo, Viaje
from app.schemas.viaje import (
    LocalizacionCreate,
    LocalizacionOut,
    LocalizacionRegistradaOut,
    ViajeFinalizadoOut,
    ViajeIniciarRequest,
    ViajeIniciadoOut,
    ViajeSimpleOut,
    RecorridoPuntoOut,
    RutaVivoDetalleOut,
    ViajeDetalleOut,
    # ViajeListadoItemOut ya no es estrictamente necesario si usamos ViajeDetalleOut, 
    # pero lo dejamos por si acaso o lo puedes quitar.
)
from app.services.viaje_service import ViajeService

router = APIRouter(
    tags=["viajes"],
    responses={500: {"description": "Error interno del servidor"}},
)

logger = logging.getLogger("viajes_routes")


def _viaje_to_simple_out(viaje) -> ViajeSimpleOut:
    return ViajeSimpleOut.model_validate(viaje)


def _construir_viaje_detalle(viaje: Viaje) -> ViajeDetalleOut:
    """
    Helper para convertir un objeto Viaje (con sus relaciones cargadas)
    en el esquema de respuesta detallada con ruta_vivo y recorrido.
    """
    ruta_vivo = viaje.ruta_vivo
    recorrido_out = []

    if ruta_vivo and ruta_vivo.recorrido:
        # Ordenar los puntos por 'orden'
        puntos_ordenados = sorted(
            ruta_vivo.recorrido,
            key=lambda r: r.orden,
        )
        recorrido_out = [
            RecorridoPuntoOut(
                id=rec.id,
                orden=rec.orden,
                localizacion=LocalizacionOut.model_validate(rec.localizacion),
            )
            for rec in puntos_ordenados
        ]

    # Construir objeto ruta_vivo detallado (si existe)
    ruta_vivo_out = None
    if ruta_vivo:
        ruta_vivo_out = RutaVivoDetalleOut(
            id=ruta_vivo.id,
            fecha=ruta_vivo.fecha,
            estado=ruta_vivo.estado,
            hora_inicio=ruta_vivo.hora_inicio,
            hora_final=ruta_vivo.hora_final,
            recorrido=recorrido_out,
        )

    return ViajeDetalleOut(
        viaje=_viaje_to_simple_out(viaje),
        ruta_vivo=ruta_vivo_out,
    )


@router.post(
    "/viajes/iniciar",
    response_model=ViajeIniciadoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Iniciar un viaje",
    description="Inicia un viaje para el conductor autenticado (user_id en el token).",
)
def iniciar_viaje(
    payload: ViajeIniciarRequest,
    principal: TokenPayload = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    """
    Inicia un viaje para el conductor autenticado.

    Usa:
    - principal.user_id como id del usuario_conductor
    - payload.ruta_id como ruta seleccionada en la app
    """
    try:
        if principal.user_id is None:  # seguridad extra
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token sin user_id",
            )

        conductor_id = principal.user_id

        logger.info(
            "Iniciando viaje para conductor_id=%s ruta_id=%s",
            conductor_id,
            payload.ruta_id,
        )

        viaje = ViajeService.iniciar_viaje(db, conductor_id, payload)

        logger.info(
            "Viaje iniciado id=%s ruta_vivo_id=%s",
            viaje.id,
            viaje.ruta_vivo_id,
        )

        return ViajeIniciadoOut(
            viaje=_viaje_to_simple_out(viaje),
            ruta_vivo_id=viaje.ruta_vivo_id,
        )
    except SQLAlchemyError as e:
        logger.exception("Error SQLAlchemy al iniciar viaje")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error al iniciar viaje en la base de datos",
        ) from e
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error inesperado al iniciar viaje")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error inesperado al iniciar viaje",
        ) from e


@router.post(
    "/viajes/{ruta_vivo_id}/localizacion",
    response_model=LocalizacionRegistradaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar localización durante un viaje",
    description="Registra un nuevo punto de localización para una ruta en vivo.",
)
def registrar_localizacion(
    ruta_vivo_id: int = Path(..., description="ID de la ruta en vivo"),
    payload: LocalizacionCreate = ...,
    principal: TokenPayload = Depends(get_current_principal),  # solo autenticación
    db: Session = Depends(get_db),
):
    try:
        recorrido: RecorridoReal = ViajeService.registrar_localizacion(
            db, ruta_vivo_id, payload
        )
        loc: Localizacion = recorrido.localizacion
        ruta_vivo: RutaVivo = recorrido.ruta_vivo

        return LocalizacionRegistradaOut(
            ruta_vivo_id=ruta_vivo.id,
            recorrido_id=recorrido.id,
            orden=recorrido.orden,
            localizacion=LocalizacionOut.model_validate(loc),
        )
    except ValueError as ve:
        msg = str(ve)
        logger.warning("Error de negocio al registrar localización: %s", msg)
        if msg == "RUTA_VIVO_NO_ENCONTRADA":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Ruta viva no encontrada",
            )
        if msg == "RUTA_VIVO_NO_EN_CURSO":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="La ruta viva no está en curso",
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Error de validación al registrar localización",
        )
    except SQLAlchemyError as e:
        logger.exception("Error SQLAlchemy al registrar localización")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error al registrar localización en la base de datos",
        ) from e
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error inesperado al registrar localización")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error inesperado al registrar localización",
        ) from e


@router.post(
    "/viajes/{ruta_vivo_id}/finalizar",
    response_model=ViajeFinalizadoOut,
    summary="Finalizar un viaje",
    description="Finaliza una ruta en vivo y su viaje asociado.",
)
def finalizar_viaje(
    ruta_vivo_id: int = Path(..., description="ID de la ruta en vivo"),
    principal: TokenPayload = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    try:
        viaje = ViajeService.finalizar_viaje(db, ruta_vivo_id)

        # Validar que el viaje pertenece al conductor logueado
        if principal.user_id is None or viaje.usuario_conductor_id != principal.user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No tienes permiso para finalizar este viaje",
            )

        ruta_vivo: RutaVivo = viaje.ruta_vivo

        return ViajeFinalizadoOut(
            viaje=_viaje_to_simple_out(viaje),
            ruta_vivo_estado=ruta_vivo.estado,
            hora_final_ruta_vivo=ruta_vivo.hora_final,
        )
    except ValueError as ve:
        msg = str(ve)
        logger.warning("Error de negocio al finalizar viaje: %s", msg)
        if msg == "RUTA_VIVO_NO_ENCONTRADA":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Ruta viva no encontrada",
            )
        if msg == "RUTA_VIVO_NO_EN_CURSO":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="La ruta viva no está en curso",
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Error de validación al finalizar viaje",
        )
    except SQLAlchemyError as e:
        logger.exception("Error SQLAlchemy al finalizar viaje")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error al finalizar viaje en la base de datos",
        ) from e
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error inesperado al finalizar viaje")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error inesperado al finalizar viaje",
        ) from e


# ========= DETALLE DE UN VIAJE =========

@router.get(
    "/viajes/{viaje_id}",
    response_model=ViajeDetalleOut,
    summary="Obtener detalle de un viaje con su recorrido",
    description="""
    Devuelve la información del viaje (fechas, estado, ruta, etc.)
    y la ruta en vivo asociada con todos los puntos de recorrido
    (real) y sus localizaciones.
    """,
)
def obtener_detalle_viaje(
    viaje_id: int = Path(..., description="ID del viaje"),
    principal: TokenPayload = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    try:
        viaje = ViajeService.obtener_viaje_con_detalle(db, viaje_id)
        if not viaje:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Viaje no encontrado",
            )

        if not viaje.ruta_vivo:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Ruta viva asociada no encontrada",
            )

        # Usamos el helper para construir la respuesta
        return _construir_viaje_detalle(viaje)

    except HTTPException:
        raise
    except SQLAlchemyError as e:
        logger.exception("Error SQLAlchemy al obtener detalle de viaje id=%s", viaje_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error al consultar detalle del viaje en la base de datos",
        ) from e
    except Exception as e:
        logger.exception("Error inesperado al obtener detalle de viaje id=%s", viaje_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error inesperado al obtener detalle del viaje",
        ) from e


# ========= LISTADO POR CONDUCTOR (MODIFICADO) =========

@router.get(
    "/conductores/{conductor_id}/viajes",
    response_model=List[ViajeDetalleOut],
    summary="Listar viajes completos de un conductor",
    description="""
    Devuelve el historial detallado de viajes de un conductor.
    Incluye la ruta en vivo y todos los puntos de localización.
    """,
)
def listar_viajes_por_conductor(
    conductor_id: int = Path(..., description="ID del conductor"),
    fecha_desde: Optional[date] = Query(
        None, description="Fecha mínima (YYYY-MM-DD) del viaje"
    ),
    fecha_hasta: Optional[date] = Query(
        None, description="Fecha máxima (YYYY-MM-DD) del viaje"
    ),
    principal: TokenPayload = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    try:
        # Nota: ViajeService.listar_viajes_por_conductor debe haber sido actualizado
        # para devolver objetos Viaje completos (con joinedload).
        viajes = ViajeService.listar_viajes_por_conductor(
            db,
            conductor_id=conductor_id,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
        )

        # Convertimos cada objeto ORM a la respuesta detallada
        resultados = [
            _construir_viaje_detalle(v) for v in viajes
        ]

        return resultados
    except SQLAlchemyError as e:
        logger.exception(
            "Error SQLAlchemy al listar viajes de conductor_id=%s", conductor_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error al listar viajes del conductor en la base de datos",
        ) from e
    except Exception as e:
        logger.exception(
            "Error inesperado al listar viajes de conductor_id=%s", conductor_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error inesperado al listar viajes del conductor",
        ) from e


# ========= LISTADO POR SINDICATO (MODIFICADO) =========

@router.get(
    "/sindicatos/{sindicato_id}/viajes",
    response_model=List[ViajeDetalleOut],
    summary="Listar viajes completos de un sindicato",
    description="""
    Devuelve el historial detallado de viajes de todos los conductores del sindicato.
    Incluye la ruta en vivo y todos los puntos de localización.
    """,
)
def listar_viajes_por_sindicato(
    sindicato_id: int = Path(..., description="ID del sindicato"),
    fecha_desde: Optional[date] = Query(
        None, description="Fecha mínima (YYYY-MM-DD) del viaje"
    ),
    fecha_hasta: Optional[date] = Query(
        None, description="Fecha máxima (YYYY-MM-DD) del viaje"
    ),
    principal: TokenPayload = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    try:
        # Nota: ViajeService.listar_viajes_por_sindicato debe haber sido actualizado
        # para devolver objetos Viaje completos (con joinedload).
        viajes = ViajeService.listar_viajes_por_sindicato(
            db,
            sindicato_id=sindicato_id,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
        )

        # Convertimos cada objeto ORM a la respuesta detallada
        resultados = [
            _construir_viaje_detalle(v) for v in viajes
        ]

        return resultados
    except SQLAlchemyError as e:
        logger.exception(
            "Error SQLAlchemy al listar viajes de sindicato_id=%s", sindicato_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error al listar viajes del sindicato en la base de datos",
        ) from e
    except Exception as e:
        logger.exception(
            "Error inesperado al listar viajes de sindicato_id=%s", sindicato_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error inesperado al listar viajes del sindicato",
        ) from e