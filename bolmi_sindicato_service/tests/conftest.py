import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from jose import jwt

os.environ.setdefault("JWT_SECRET_KEY", "test-secret")
os.environ.setdefault("JWT_ALGORITHM", "HS256")
os.environ.setdefault("ALLOW_LEGACY_HS256", "true")
os.environ.setdefault("ENVIRONMENT", "test")

from app.core.config import get_settings
from app.core.db import Base
from app.core.db import get_db as real_get_db
from app.models.models import Rol, Sindicato, Persona, Usuario, UsuarioSindicato

settings = get_settings()


@pytest.fixture(scope="session")
def engine():
    # in-memory sqlite
    from sqlalchemy.pool import StaticPool
    engine = create_engine("sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool, future=True)
    Base.metadata.create_all(bind=engine)
    return engine


@pytest.fixture(scope="function")
def db_session(engine):
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    db = Session()

    # Clean tables
    db.query(UsuarioSindicato).delete()
    db.query(Usuario).delete()
    db.query(Persona).delete()
    db.query(Sindicato).delete()
    db.query(Rol).delete()
    db.commit()

    # Seed roles
    roles = [
        Rol(id=1, rol="CONDUCTOR", descripcion="Conductor", estado="ACTIVO"),
        Rol(id=2, rol="ADMIN_SINDICATO", descripcion="Admin Sindicato", estado="ACTIVO"),
        Rol(id=3, rol="PRESIDENTE", descripcion="Presidente", estado="ACTIVO"),
        Rol(id=99, rol="SUPER_ADMIN", descripcion="Super Admin", estado="ACTIVO"),
    ]
    db.add_all(roles)

    # Seed sindicato
    s1 = Sindicato(id=1, nombre="Sindicato 1")
    s2 = Sindicato(id=2, nombre="Sindicato 2")
    db.add_all([s1, s2])

    # Seed user + link (optional for strict check)
    p = Persona(id=1, ci="1", nombre="Test", apellido="User", estado="ACTIVO")
    u = Usuario(id=1, username="test", email="test@example.com", password_hash="x", estado="ACTIVO", persona_id=1)
    db.add_all([p, u])

    link = UsuarioSindicato(id=1, tipo="CONDUCTOR", rol_id=1, sindicato_id=1, usuario_id=1)
    db.add(link)

    db.commit()
    yield db
    db.close()


def _make_token(payload: dict) -> str:
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


@pytest.fixture()
def token_conductor():
    # identity-style claims
    return _make_token({"sub": "1", "rid": 1, "sid": 1, "usid": 1})


@pytest.fixture()
def token_admin():
    return _make_token({"sub": "1", "rid": 2, "sid": 1, "usid": 1})


@pytest.fixture()
def token_presidente():
    return _make_token({"sub": "1", "rid": 3, "sid": 1, "usid": 1})


@pytest.fixture()
def token_superadmin():
    return _make_token({"sub": "1", "rid": 99, "sid": 999, "usid": 1})


@pytest.fixture(scope="function")
def client(db_session):
    from app.main import app

    # Disable rate limiter in tests (settings is cached singleton)
    settings.RATE_LIMIT_ENABLED = False

    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[real_get_db] = override_get_db

    with TestClient(app) as c:
        yield c

    app.dependency_overrides.clear()
