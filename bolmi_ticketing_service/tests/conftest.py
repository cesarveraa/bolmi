from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine, insert
from sqlalchemy.orm import close_all_sessions, sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("DB_SSLMODE", "disable")
os.environ.setdefault("JWT_ALGORITHM", "HS256")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret")
os.environ.setdefault("ALLOW_LEGACY_HS256", "true")
os.environ.setdefault("AUTO_CREATE_SCHEMA", "true")
os.environ.setdefault("AUTH_STRICT_DB_CHECK", "false")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import db as db_module
from app.core.db import Base, get_db
from app.main import create_app

TEST_SECRET = "test-secret"


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def make_terminal_token(
    *,
    sub: int = 301,
    email: str = "terminal@bolmi.test",
    terminal_id: int = 10,
    usuario_terminal_id: int = 77,
    taquilla_id: int = 3,
    role: str = "CAJERO_TERMINAL",
) -> str:
    payload = {
        "sub": str(sub),
        "email": email,
        "typ": "TERMINAL",
        "terminal_role": role,
        "terminal_id": terminal_id,
        "usuario_terminal_id": usuario_terminal_id,
        "taquilla_id": taquilla_id,
    }
    return jwt.encode(payload, TEST_SECRET, algorithm="HS256")


def make_client_token(
    *,
    sub: int = 901,
    email: str = "cliente@bolmi.test",
) -> str:
    payload = {
        "sub": str(sub),
        "email": email,
        "typ": "CLIENTE",
        "role": "CLIENTE",
    }
    return jwt.encode(payload, TEST_SECRET, algorithm="HS256")


@pytest.fixture(scope="function")
def engine():
    eng = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    previous_engine = db_module.engine
    previous_session_local = db_module.SessionLocal
    db_module.engine = eng
    db_module.SessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=eng,
        future=True,
    )
    Base.metadata.create_all(bind=eng)
    try:
        yield eng
    finally:
        close_all_sessions()
        db_module.engine = previous_engine
        db_module.SessionLocal = previous_session_local


@pytest.fixture(scope="function")
def db_session(engine):
    testing_session_local = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
        future=True,
    )
    db = testing_session_local()

    for table in reversed(Base.metadata.sorted_tables):
        db.execute(table.delete())
    db.commit()

    db.execute(insert(Base.metadata.tables["terminal"]).values(id=10))
    db.execute(insert(Base.metadata.tables["taquilla"]).values(id=3))
    db.execute(insert(Base.metadata.tables["empresa_transporte"]).values(id=50))
    db.execute(insert(Base.metadata.tables["usuario"]).values(id=901))
    db.commit()

    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="function")
def client(db_session):
    app = create_app()

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="function")
def terminal_token():
    return make_terminal_token()


@pytest.fixture(scope="function")
def client_token():
    return make_client_token()
