from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.roles import router as roles_router
from app.api.v1.users import router as users_router
from app.api.v1.memberships import router as memberships_router

api_router = APIRouter()

api_router.include_router(roles_router)
api_router.include_router(users_router)
api_router.include_router(memberships_router)
