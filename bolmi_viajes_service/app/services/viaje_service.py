# app/services/viaje_service.py
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, date
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import and_, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.models.models import (
    Localizacion,
    RecorridoReal,
    Ruta,
    RutaVivo,
    UsuarioSindicato,
    Vehiculo,
    Viaje,
)

DEFAULT_DIRECCION = "SIN_DIRECCION"


@dataclass
class PuntoIn:
    latitud: float
    longitud: float
    direccion: Optional[str] = None
    hora: Optional[datetime] = None


class ViajeService:
    # =========================================================
    # Helpers
    # =========================================================
    @staticmethod
    def _as_punto(p: Any) -> PuntoIn:
        """
        Acepta:
        - Pydantic model con atributos: latitud, longitud, direccion?, hora?
        - dict con claves latitud/longitud/direccion/hora
        """
        if isinstance(p, dict):
            return PuntoIn(
                latitud=float(p["latitud"]),
                longitud=float(p["longitud"]),
                direccion=p.get("direccion"),
                hora=p.get("hora"),
            )
        return PuntoIn(
            latitud=float(getattr(p, "latitud")),
            longitud=float(getattr(p, "longitud")),
            direccion=getattr(p, "direccion", None),
            hora=getattr(p, "hora", None),
        )

    @staticmethod
    def _get_max_orden(db: Session, ruta_vivo_id: int) -> int:
        max_orden = db.execute(
            select(func.coalesce(func.max(RecorridoReal.orden), 0)).where(
                RecorridoReal.ruta_vivo_id == ruta_vivo_id
            )
        ).scalar_one()
        return int(max_orden or 0)

    @staticmethod
    def _ultima_localizacion_from_loaded(viaje: Viaje) -> Optional[Localizacion]:
        """
        Requiere que viaje.ruta_vivo.recorrido.localizacion esté cargado.
        Determina la última por:
        - mayor orden
        - si hay empates, por hora
        """
        if not viaje.ruta_vivo or not viaje.ruta_vivo.recorrido:
            return None
        recorrido = list(viaje.ruta_vivo.recorrido)
        recorrido.sort(
            key=lambda rr: (
                rr.orden or 0,
                (rr.localizacion.hora if rr.localizacion and rr.localizacion.hora else datetime.min),
            )
        )
        last = recorrido[-1] if recorrido else None
        return last.localizacion if last else None

    # =========================================================
    # Crear / actualizar viaje
    # =========================================================
    @staticmethod
    def iniciar_viaje(
        db: Session,
        usuario_sindicato_id: int,
        ruta_id: int,
        vehiculo_id: int,
        estado_viaje: str = "ACTIVO",
        estado_ruta_vivo: str = "ACTIVO",
        pagado: str = "NO",
    ) -> Viaje:
        """
        Crea:
        - RutaVivo
        - Viaje (pagado=NO, estado=ACTIVO)
        """
        try:
            now = datetime.utcnow()

            # Validaciones básicas (puedes moverlas al router si prefieres)
            ruta = db.get(Ruta, ruta_id)
            if not ruta:
                raise ValueError("RUTA_NO_EXISTE")

            veh = db.get(Vehiculo, vehiculo_id)
            if not veh:
                raise ValueError("VEHICULO_NO_EXISTE")
            if int(veh.usuario_sindicato_id) != int(usuario_sindicato_id):
                raise ValueError("VEHICULO_NO_PERTENECE_AL_CONDUCTOR")

            rv = RutaVivo(
                fecha=now,
                estado=estado_ruta_vivo,
                hora_inicio=now,
                hora_final=None,
            )
            db.add(rv)
            db.flush()

            vj = Viaje(
                pagado=pagado,
                fecha=date.today(),
                hora_inicio=now,
                hora_fin=None,
                estado=estado_viaje,
                usuario_sindicato_id=usuario_sindicato_id,
                ruta_id=ruta_id,
                ruta_vivo_id=rv.id,
                vehiculo_id=vehiculo_id,
            )
            db.add(vj)

            db.commit()
            db.refresh(vj)
            return vj
        except SQLAlchemyError:
            db.rollback()
            raise

    @staticmethod
    def actualizar_viaje(
        db: Session,
        viaje_id: int,
        pagado: Optional[str] = None,
        estado: Optional[str] = None,
        ruta_id: Optional[int] = None,
        vehiculo_id: Optional[int] = None,
    ) -> Viaje:
        """
        Actualiza campos de Viaje. (Para admin/presidente normalmente)
        """
        try:
            vj = db.get(Viaje, viaje_id)
            if not vj:
                raise ValueError("VIAJE_NO_ENCONTRADO")

            if pagado is not None:
                vj.pagado = pagado
            if estado is not None:
                vj.estado = estado

            if ruta_id is not None:
                ruta = db.get(Ruta, ruta_id)
                if not ruta:
                    raise ValueError("RUTA_NO_EXISTE")
                vj.ruta_id = ruta_id

            if vehiculo_id is not None:
                veh = db.get(Vehiculo, vehiculo_id)
                if not veh:
                    raise ValueError("VEHICULO_NO_EXISTE")
                if int(veh.usuario_sindicato_id) != int(vj.usuario_sindicato_id):
                    raise ValueError("VEHICULO_NO_PERTENECE_AL_CONDUCTOR")
                vj.vehiculo_id = vehiculo_id

            db.commit()
            db.refresh(vj)
            return vj
        except SQLAlchemyError:
            db.rollback()
            raise

    @staticmethod
    def finalizar_viaje(
        db: Session,
        viaje_id: int,
        pagado: Optional[str] = None,
        estado_viaje_final: str = "FINALIZADO",
        estado_ruta_vivo_final: str = "FINALIZADO",
    ) -> Viaje:
        """
        Cierra:
        - Viaje.hora_fin, Viaje.estado
        - RutaVivo.hora_final, RutaVivo.estado
        """
        try:
            now = datetime.utcnow()
            vj = db.get(Viaje, viaje_id)
            if not vj:
                raise ValueError("VIAJE_NO_ENCONTRADO")

            vj.hora_fin = now
            vj.estado = estado_viaje_final
            if pagado is not None:
                vj.pagado = pagado

            rv = db.get(RutaVivo, int(vj.ruta_vivo_id))
            if rv:
                rv.hora_final = now
                rv.estado = estado_ruta_vivo_final

            db.commit()
            db.refresh(vj)
            return vj
        except SQLAlchemyError:
            db.rollback()
            raise

    # =========================================================
    # Puntos / Recorrido real
    # =========================================================
    @staticmethod
    def registrar_puntos_batch(
        db: Session,
        viaje_id: int,
        puntos: Sequence[Any],
        estado_localizacion: str = "ACTIVO",
    ) -> Dict[str, Any]:
        """
        Inserta puntos (Localizacion) y los asocia a RecorridoReal del RutaVivo del viaje.

        Retorna:
        - insertados
        - ruta_vivo_id
        - viaje_id
        - ultima_localizacion (id/lat/lng/hora/direccion)
        """
        if not puntos:
            raise ValueError("PUNTOS_VACIO")

        try:
            vj = db.get(Viaje, viaje_id)
            if not vj:
                raise ValueError("VIAJE_NO_ENCONTRADO")

            ruta_vivo_id = int(vj.ruta_vivo_id)
            rv = db.get(RutaVivo, ruta_vivo_id)
            if not rv:
                raise ValueError("RUTA_VIVO_NO_ENCONTRADA")

            max_orden = ViajeService._get_max_orden(db, ruta_vivo_id)
            orden = max_orden

            last_loc: Optional[Localizacion] = None
            inserted = 0

            for raw in puntos:
                p = ViajeService._as_punto(raw)
                orden += 1

                loc = Localizacion(
                    direccion=p.direccion or DEFAULT_DIRECCION,
                    latitud=p.latitud,
                    longitud=p.longitud,
                    hora=p.hora or datetime.utcnow(),
                    estado=estado_localizacion,
                )
                db.add(loc)
                db.flush()

                rr = RecorridoReal(
                    orden=orden,
                    localizacion_id=loc.id,
                    ruta_vivo_id=ruta_vivo_id,
                )
                db.add(rr)

                last_loc = loc
                inserted += 1

            db.commit()

            ultima = None
            if last_loc:
                ultima = {
                    "id": int(last_loc.id),
                    "direccion": last_loc.direccion,
                    "latitud": float(last_loc.latitud),
                    "longitud": float(last_loc.longitud),
                    "hora": last_loc.hora,
                    "estado": last_loc.estado,
                }

            return {
                "insertados": inserted,
                "ruta_vivo_id": ruta_vivo_id,
                "viaje_id": int(viaje_id),
                "ultima_localizacion": ultima,
            }
        except SQLAlchemyError:
            db.rollback()
            raise

    # =========================================================
    # Queries detalle / listas
    # =========================================================
    @staticmethod
    def obtener_viaje_con_detalle(
        db: Session,
        viaje_id: int,
    ) -> Optional[Viaje]:
        """
        Devuelve el Viaje con:
        - ruta_vivo
        - ruta_vivo.recorrido
        - recorrido.localizacion
        """
        stmt = (
            select(Viaje)
            .options(
                joinedload(Viaje.ruta_vivo)
                .joinedload(RutaVivo.recorrido)
                .joinedload(RecorridoReal.localizacion)
            )
            .where(Viaje.id == viaje_id)
        )
        return db.execute(stmt).unique().scalar_one_or_none()

    @staticmethod
    def obtener_viaje_detalle_y_ultima_localizacion(
        db: Session,
        viaje_id: int,
    ) -> Tuple[Optional[Viaje], Optional[Localizacion]]:
        """
        Retorna (viaje_detalle, ultima_localizacion).
        """
        viaje = ViajeService.obtener_viaje_con_detalle(db, viaje_id)
        if not viaje:
            return None, None
        ultima = ViajeService._ultima_localizacion_from_loaded(viaje)
        return viaje, ultima

    @staticmethod
    def listar_viajes_por_conductor(
        db: Session,
        usuario_sindicato_id: int,
        estado: Optional[str] = None,
        fecha_desde: Optional[date] = None,
        fecha_hasta: Optional[date] = None,
        include_detalle: bool = False,
    ) -> List[Viaje]:
        """
        Lista viajes del conductor.
        Si include_detalle=True trae ruta_vivo.recorrido.localizacion (útil para mapas, más pesado).
        """
        opts = []
        if include_detalle:
            opts = [
                joinedload(Viaje.ruta_vivo)
                .joinedload(RutaVivo.recorrido)
                .joinedload(RecorridoReal.localizacion)
            ]

        stmt = (
            select(Viaje)
            .options(*opts)
            .where(Viaje.usuario_sindicato_id == usuario_sindicato_id)
            .order_by(Viaje.id.desc())
        )
        if estado:
            stmt = stmt.where(Viaje.estado == estado)
        if fecha_desde is not None:
            stmt = stmt.where(Viaje.fecha >= fecha_desde)
        if fecha_hasta is not None:
            stmt = stmt.where(Viaje.fecha <= fecha_hasta)

        return list(db.execute(stmt).unique().scalars().all())

    @staticmethod
    def listar_viajes_por_sindicato(
        db: Session,
        sindicato_id: int,
        estado: Optional[str] = None,
        usuario_sindicato_id: Optional[int] = None,
        ruta_id: Optional[int] = None,
        fecha_desde: Optional[date] = None,
        fecha_hasta: Optional[date] = None,
        include_detalle: bool = False,
    ) -> List[Viaje]:
        """
        Lista viajes por sindicato (join con usuario_sindicato).
        """
        opts = []
        if include_detalle:
            opts = [
                joinedload(Viaje.ruta_vivo)
                .joinedload(RutaVivo.recorrido)
                .joinedload(RecorridoReal.localizacion)
            ]

        stmt = (
            select(Viaje)
            .join(UsuarioSindicato, UsuarioSindicato.id == Viaje.usuario_sindicato_id)
            .options(*opts)
            .where(UsuarioSindicato.sindicato_id == sindicato_id)
            .order_by(Viaje.id.desc())
        )

        if estado:
            stmt = stmt.where(Viaje.estado == estado)
        if usuario_sindicato_id is not None:
            stmt = stmt.where(Viaje.usuario_sindicato_id == usuario_sindicato_id)
        if ruta_id is not None:
            stmt = stmt.where(Viaje.ruta_id == ruta_id)
        if fecha_desde is not None:
            stmt = stmt.where(Viaje.fecha >= fecha_desde)
        if fecha_hasta is not None:
            stmt = stmt.where(Viaje.fecha <= fecha_hasta)

        return list(db.execute(stmt).unique().scalars().all())

    # =========================================================
    # Heatmap / últimas ubicaciones
    # =========================================================
    @staticmethod
    def ultimas_localizaciones_viajes_activos(
        db: Session,
        sindicato_id: Optional[int] = None,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        """
        Devuelve lista para heatmap:
        - viaje_id, ruta_vivo_id, usuario_sindicato_id, ruta_id, vehiculo_id
        - latitud, longitud, hora, direccion
        Solo viajes ACTIVO (y opcionalmente filtrado por sindicato).

        Estrategia eficiente:
        1) subquery max orden por ruta_vivo
        2) join a RecorridoReal (orden=max)
        3) join a Localizacion
        4) join a Viaje
        """
        rr_max = (
            select(
                RecorridoReal.ruta_vivo_id.label("rv_id"),
                func.max(RecorridoReal.orden).label("max_orden"),
            )
            .group_by(RecorridoReal.ruta_vivo_id)
            .subquery()
        )

        stmt = (
            select(
                Viaje.id.label("viaje_id"),
                Viaje.ruta_vivo_id.label("ruta_vivo_id"),
                Viaje.usuario_sindicato_id.label("usuario_sindicato_id"),
                Viaje.ruta_id.label("ruta_id"),
                Viaje.vehiculo_id.label("vehiculo_id"),
                Localizacion.latitud.label("latitud"),
                Localizacion.longitud.label("longitud"),
                Localizacion.hora.label("hora"),
                Localizacion.direccion.label("direccion"),
            )
            .join(rr_max, rr_max.c.rv_id == Viaje.ruta_vivo_id)
            .join(
                RecorridoReal,
                and_(
                    RecorridoReal.ruta_vivo_id == rr_max.c.rv_id,
                    RecorridoReal.orden == rr_max.c.max_orden,
                ),
            )
            .join(Localizacion, Localizacion.id == RecorridoReal.localizacion_id)
            .where(Viaje.estado == "ACTIVO")
            .order_by(Localizacion.hora.desc())
            .limit(int(limit))
        )

        if sindicato_id is not None:
            stmt = stmt.join(
                UsuarioSindicato, UsuarioSindicato.id == Viaje.usuario_sindicato_id
            ).where(UsuarioSindicato.sindicato_id == sindicato_id)

        rows = db.execute(stmt).all()
        out: List[Dict[str, Any]] = []
        for r in rows:
            out.append(
                {
                    "viaje_id": int(r.viaje_id),
                    "ruta_vivo_id": int(r.ruta_vivo_id),
                    "usuario_sindicato_id": int(r.usuario_sindicato_id),
                    "ruta_id": int(r.ruta_id),
                    "vehiculo_id": int(r.vehiculo_id),
                    "latitud": float(r.latitud),
                    "longitud": float(r.longitud),
                    "hora": r.hora,
                    "direccion": r.direccion,
                }
            )
        return out
