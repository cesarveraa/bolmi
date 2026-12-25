# app/core/db.py
from __future__ import annotations

from bolmi_commons.db import get_db_factory, make_engine, make_session_factory
from sqlalchemy.orm import declarative_base

from app.core.config import settings

Base = declarative_base()
engine = make_engine(settings.database_url, settings.db_sslmode)
SessionLocal = make_session_factory(engine)
get_db = get_db_factory(SessionLocal)
