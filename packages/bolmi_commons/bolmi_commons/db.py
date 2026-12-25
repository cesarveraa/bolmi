"""Database engine / session factories for Bolmi services.

Each service calls these factories from its own ``app/core/db.py`` to
create the module-level ``engine``, ``SessionLocal``, and ``get_db``
objects — preserving the public API that every route already imports.

The factories handle:
* SQLite detection (tests use ``sqlite:///:memory:``)
* PostgreSQL SSL mode (``DB_SSLMODE`` env var)
* ``pool_pre_ping`` to detect stale connections on Cloud SQL
* ``StaticPool`` for SQLite so in-memory DBs survive across calls

Usage
-----
    # app/core/db.py  (in each service)
    from sqlalchemy.orm import declarative_base

    from bolmi_commons.db import make_engine, make_session_factory, get_db_factory
    from app.core.config import get_settings

    settings = get_settings()
    Base = declarative_base()
    engine = make_engine(settings.DATABASE_URL, settings.DB_SSLMODE)
    SessionLocal = make_session_factory(engine)
    get_db = get_db_factory(SessionLocal)
"""
from __future__ import annotations

from typing import Callable, Generator, Optional

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


def make_engine(
    database_url: str,
    db_sslmode: Optional[str] = None,
    pool_size: int = 5,
    max_overflow: int = 5,
) -> Engine:
    """Create a SQLAlchemy engine suitable for either SQLite (tests) or PostgreSQL.

    Parameters
    ----------
    database_url:
        Full SQLAlchemy connection string.
    db_sslmode:
        PostgreSQL ``sslmode`` value (e.g. ``"require"``, ``"disable"``).
        Ignored for SQLite.
    pool_size:
        Number of persistent connections in the pool (PostgreSQL only).
    max_overflow:
        Extra connections allowed beyond *pool_size* (PostgreSQL only).
    """
    url = make_url(database_url)
    is_sqlite = url.get_backend_name() == "sqlite"

    connect_args: dict = {}
    engine_kwargs: dict = {"pool_pre_ping": True, "future": True}

    if is_sqlite:
        connect_args["check_same_thread"] = False
        engine_kwargs["connect_args"] = connect_args
        engine_kwargs["poolclass"] = StaticPool
    else:
        if db_sslmode and db_sslmode != "disable":
            connect_args["sslmode"] = db_sslmode
        engine_kwargs["connect_args"] = connect_args
        engine_kwargs["pool_size"] = pool_size
        engine_kwargs["max_overflow"] = max_overflow

    return create_engine(database_url, **engine_kwargs)


def make_session_factory(engine: Engine) -> sessionmaker:
    """Return a ``sessionmaker`` bound to *engine*."""
    return sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
        future=True,
    )


def get_db_factory(session_factory: sessionmaker) -> Callable[[], Generator[Session, None, None]]:
    """Return a FastAPI-compatible dependency that yields and closes a DB session.

    The returned function is used as::

        from app.core.db import get_db
        ...
        def my_endpoint(db: Session = Depends(get_db)):
            ...
    """

    def get_db() -> Generator[Session, None, None]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    return get_db
