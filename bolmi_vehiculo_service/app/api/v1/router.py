from fastapi import APIRouter

from app.api.v1.vehiculos import router as vehiculos_router
from app.api.v1.permisos import router as permisos_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(vehiculos_router)
api_router.include_router(permisos_router)
