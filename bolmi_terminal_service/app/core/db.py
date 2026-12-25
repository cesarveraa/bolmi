from __future__ import annotations


from sqlalchemy.orm import DeclarativeBase

from bolmi_commons.db import make_engine, make_session_factory, get_db_factory
from app.core.config import get_settings

settings = get_settings()

POSTGRES_COMPATIBILITY_PATCHES = (
    """
    ALTER TABLE usuario_terminal
      ADD COLUMN IF NOT EXISTS puede_operar_caja BOOLEAN
    """,
    """
    UPDATE usuario_terminal
    SET puede_operar_caja = TRUE
    WHERE puede_operar_caja IS NULL
    """,
    """
    ALTER TABLE usuario_terminal
      ALTER COLUMN puede_operar_caja SET DEFAULT TRUE
    """,
    """
    ALTER TABLE parking_tarifa
      ADD COLUMN IF NOT EXISTS lost_ticket_amount_bs NUMERIC(12,2)
    """,
)


class Base(DeclarativeBase):
    pass


engine = make_engine(settings.DATABASE_URL, settings.DB_SSLMODE)
SessionLocal = make_session_factory(engine)
get_db = get_db_factory(SessionLocal)


def _apply_postgres_compatibility_patches() -> None:
    if engine.dialect.name != "postgresql":
        return
    with engine.begin() as connection:
        for statement in POSTGRES_COMPATIBILITY_PATCHES:
            connection.exec_driver_sql(statement)


def init_schema() -> None:
    if settings.AUTO_CREATE_SCHEMA:
        from app.models import models

        tables = [
            Base.metadata.tables[name]
            for name in models.LOCAL_TABLE_NAMES
            if name in Base.metadata.tables
        ]
        Base.metadata.create_all(bind=engine, tables=tables)
        _apply_postgres_compatibility_patches()
