from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.payment_tokens import router as payment_tokens_router

api_router = APIRouter()
api_router.include_router(payment_tokens_router)
