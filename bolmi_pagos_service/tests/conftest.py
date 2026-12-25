from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("DB_SSLMODE", "disable")
os.environ.setdefault("JWT_ALGORITHM", "HS256")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret")
os.environ.setdefault("JWT_PRIVATE_KEY_PEM", "test-secret")
os.environ.setdefault("PAYMENT_TOKEN_PUBLIC_KEY_PEM", "test-secret")
os.environ.setdefault("PAYMENT_TOKEN_ISSUER", "bolmi-payments-test")
os.environ.setdefault("PAYMENT_TOKEN_KEY_ID", "bolmi-payments-test-key")
os.environ.setdefault("PAYMENT_TOKEN_TTL_SECONDS", "900")
os.environ.setdefault("PAYMENT_TOKEN_MAX_TTL_SECONDS", "3600")
os.environ.setdefault("DEFAULT_WALLET_BOOTSTRAP_CENTS", "2000")
os.environ.setdefault("DEV_CREDIT_ENABLED", "true")
os.environ.setdefault("AUTH_STRICT_DB_CHECK", "true")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.db import get_db
from app.main import create_app
from app.models.models import Base, PerfilPasajero, Usuario, UsuarioSindicato


TEST_SECRET = "test-secret"


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _make_token(
    *,
    sub: int,
    email: str,
    typ: str,
    app_id: str,
    device_id: str,
    usuario_sindicato_id: int | None = None,
    terminal_id: int | None = None,
    usuario_terminal_id: int | None = None,
    taquilla_id: int | None = None,
) -> str:
    payload = {
        "sub": str(sub),
        "email": email,
        "typ": typ,
        "app_id": app_id,
        "device_id": device_id,
        "iat": int(datetime.utcnow().timestamp()),
    }
    if usuario_sindicato_id is not None:
        payload["current_usuario_sindicato_id"] = usuario_sindicato_id
        payload["current_sindicato_id"] = 1
        payload["current_role_id"] = 1
    if terminal_id is not None:
        payload["terminal_id"] = terminal_id
    if usuario_terminal_id is not None:
        payload["usuario_terminal_id"] = usuario_terminal_id
    if taquilla_id is not None:
        payload["taquilla_id"] = taquilla_id
    return jwt.encode(payload, TEST_SECRET, algorithm="HS256")


@pytest.fixture(scope="session")
def engine():
    eng = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=eng)
    return eng


@pytest.fixture(scope="function")
def db_session(engine):
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()

    for table in reversed(Base.metadata.sorted_tables):
        db.execute(table.delete())
    db.commit()

    passenger = Usuario(id=101, email="cliente@bolmi.test", estado="ACTIVO")
    conductor = Usuario(id=202, email="conductor@bolmi.test", estado="ACTIVO")
    terminal_staff = Usuario(id=303, email="terminal@bolmi.test", estado="ACTIVO")
    db.add_all([passenger, conductor, terminal_staff])
    db.flush()

    db.add(
        PerfilPasajero(
            id=1001,
            usuario_id=passenger.id,
            telefono_normalizado="70000001",
            estado_verificacion="VERIFICADO",
        )
    )
    db.add(
        UsuarioSindicato(
            id=2001,
            tipo="CONDUCTOR",
            usuario_id=conductor.id,
            sindicato_id=1,
            rol_id=1,
        )
    )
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
    return TestClient(app)


@pytest.fixture(scope="function")
def tokens():
    return {
        "cliente": _make_token(
            sub=101,
            email="cliente@bolmi.test",
            typ="CLIENTE",
            app_id="com.bolmi.cliente",
            device_id="cliente-device-1",
        ),
        "conductor": _make_token(
            sub=202,
            email="conductor@bolmi.test",
            typ="CONDUCTOR",
            app_id="com.bolmi.conductor",
            device_id="conductor-device-9",
            usuario_sindicato_id=2001,
        ),
        "terminal": _make_token(
            sub=303,
            email="terminal@bolmi.test",
            typ="TERMINAL",
            app_id="app.bolmi.terminal",
            device_id="terminal-device-1",
            terminal_id=10,
            usuario_terminal_id=3001,
            taquilla_id=3,
        ),
    }
