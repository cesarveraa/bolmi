import os

TEST_SECRET = "test-secret"
os.environ.setdefault("JWT_SECRET_KEY", TEST_SECRET)
os.environ.setdefault("JWT_ALGORITHM", "HS256")
os.environ.setdefault("ALLOW_LEGACY_HS256", "true")
os.environ.setdefault("AUTH_STRICT_DB_CHECK", "true")

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import create_app
from app.core.db import Base, get_db
from app.models.models import Rol, Usuario, UsuarioSindicato, Vehiculo, Ruta


@pytest.fixture(scope="session", autouse=True)
def _set_env():
    os.environ.setdefault("JWT_SECRET_KEY", TEST_SECRET)
    os.environ.setdefault("JWT_ALGORITHM", "HS256")
    os.environ.setdefault("ALLOW_LEGACY_HS256", "true")
    os.environ.setdefault("AUTH_STRICT_DB_CHECK", "true")


@pytest.fixture(scope="function")
def db_session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()

    # Seed roles
    r_conductor = Rol(id=1, rol="CONDUCTOR", estado="ACTIVO")
    r_admin = Rol(id=2, rol="ADMIN_SINDICATO", estado="ACTIVO")
    r_pres = Rol(id=3, rol="PRESIDENTE", estado="ACTIVO")
    db.add_all([r_conductor, r_admin, r_pres])

    # Users
    u1 = Usuario(id=1, username="driver1", email="driver1@demo.com", estado="ACTIVO")
    u2 = Usuario(id=2, username="admin1", email="admin1@demo.com", estado="ACTIVO")
    u3 = Usuario(id=3, username="driver2", email="driver2@demo.com", estado="ACTIVO")
    db.add_all([u1, u2, u3])

    # Links
    us1 = UsuarioSindicato(id=1, tipo="CONDUCTOR", rol_id=1, sindicato_id=1, usuario_id=1)
    us2 = UsuarioSindicato(id=2, tipo="ADMIN", rol_id=2, sindicato_id=1, usuario_id=2)
    us3 = UsuarioSindicato(id=3, tipo="CONDUCTOR", rol_id=1, sindicato_id=2, usuario_id=3)
    db.add_all([us1, us2, us3])

    # Vehiculos
    v1 = Vehiculo(id=1, matricula="ABC-123", estado="ACTIVO", usuario_sindicato_id=1)
    v2 = Vehiculo(id=2, matricula="XYZ-999", estado="ACTIVO", usuario_sindicato_id=3)
    db.add_all([v1, v2])

    # Rutas
    ruta1 = Ruta(id=1, nombre="Ruta 1", estado="ACTIVO")
    ruta2 = Ruta(id=2, nombre="Ruta 2", estado="ACTIVO")
    db.add_all([ruta1, ruta2])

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


def _make_token(sub: int, sindicato_id: int, role_id: int, username: str, email: str, usuario_sindicato_id: int | None = None):
    payload = {
        "sub": str(sub),
        "username": username,
        "email": email,
        "current_sindicato_id": sindicato_id,
        "current_role_id": role_id,
    }
    if usuario_sindicato_id is not None:
        payload["current_usuario_sindicato_id"] = usuario_sindicato_id
    return jwt.encode(payload, TEST_SECRET, algorithm="HS256")


@pytest.fixture(scope="function")
def tokens():
    return {
        "driver1": _make_token(1, 1, 1, "driver1", "driver1@demo.com", 1),
        "admin1": _make_token(2, 1, 2, "admin1", "admin1@demo.com", 2),
        "driver2": _make_token(3, 2, 1, "driver2", "driver2@demo.com", 3),
    }
