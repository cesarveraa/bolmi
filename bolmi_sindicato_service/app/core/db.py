from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase

from bolmi_commons.db import make_engine, make_session_factory, get_db_factory
from app.core.config import get_settings

_s = get_settings()


class Base(DeclarativeBase):
    pass


engine = make_engine(_s.DATABASE_URL, _s.DB_SSLMODE)
SessionLocal = make_session_factory(engine)
get_db = get_db_factory(SessionLocal)
