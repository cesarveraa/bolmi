from pathlib import Path
import sys
import os

# Ensure project root on PYTHONPATH
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# Set env BEFORE importing app
os.environ.setdefault("JWT_SECRET_KEY", "test-secret")
os.environ.setdefault("JWT_ALGORITHM", "HS256")
os.environ.setdefault("ALLOW_LEGACY_HS256", "true")
os.environ.setdefault("AUTH_STRICT_DB_CHECK", "true")
os.environ.setdefault("RATE_LIMIT_REQUESTS", "1000")
os.environ.setdefault("RATE_LIMIT_WINDOW_SECONDS", "60")

from app.core.db import Base
from app.main import app
from app.core.db import get_db
from app.models.models import (
    Especificaciones,
    Persona,
    Rol,
    Sindicato,
    Usuario,
    UsuarioSindicato,
    Vehiculo,
)


@pytest.fixture(scope="session")
def engine():
    engine = create_engine("sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


@pytest.fixture(scope="function")
def db_session(engine):
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db: Session = TestingSessionLocal()

    # Clean tables
    for tbl in reversed(Base.metadata.sorted_tables):
        db.execute(tbl.delete())
    db.commit()

    # Seed
    sindicato = Sindicato(id=1, nombre="Sindicato Demo", direccion="La Paz", telefono="70000000")
    db.add(sindicato)

    rol_conductor = Rol(id=1, rol="CONDUCTOR", descripcion="Rol de conductor", estado="ACTIVO")
    rol_admin = Rol(id=2, rol="ADMIN_SINDICATO", descripcion="Admin del sindicato", estado="ACTIVO")
    db.add_all([rol_conductor, rol_admin])

    persona1 = Persona(id=1, ci="9999999", nombre="Con", apellido="Ductor", estado="ACTIVO")
    persona2 = Persona(id=2, ci="8888888", nombre="Ad", apellido="Min", estado="ACTIVO")
    db.add_all([persona1, persona2])

    user1 = Usuario(id=10, username="conductor", email="c@demo.com", password_hash="x", estado="ACTIVO", persona_id=1)
    user2 = Usuario(id=11, username="admin", email="a@demo.com", password_hash="x", estado="ACTIVO", persona_id=2)
    db.add_all([user1, user2])

    us_con = UsuarioSindicato(id=100, tipo="CONDUCTOR", rol_id=1, sindicato_id=1, usuario_id=10)
    us_adm = UsuarioSindicato(id=101, tipo="ADMIN", rol_id=2, sindicato_id=1, usuario_id=11)
    db.add_all([us_con, us_adm])

    esp = Especificaciones(id=1, marca="Toyota", modelo="Hiace", tipo_combustible="Gasolina", anio="2016", estado="ACTIVO")
    db.add(esp)

    veh = Vehiculo(
        id=1,
        matricula="ABC-123",
        departamento="La Paz",
        kilometraje=12345,
        estado="ACTIVO",
        especificaciones_id=1,
        usuario_sindicato_id=100,
        fecha=datetime.utcnow(),
    )
    db.add(veh)

    db.commit()

    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="function")
def client(db_session):
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def make_token(sub: int, rid: int, sid: int, usid: int, secret: str = "test-secret") -> str:
    payload = {
        "sub": str(sub),
        "rid": rid,
        "sid": sid,
        "usid": usid,
        "typ": "ANY",
        "jti": "test",
        "kind": "access",
        "exp": datetime.utcnow() + timedelta(minutes=60),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


@pytest.fixture()
def token_conductor():
    return make_token(sub=10, rid=1, sid=1, usid=100)


@pytest.fixture()
def token_admin():
    return make_token(sub=11, rid=2, sid=1, usid=101)
