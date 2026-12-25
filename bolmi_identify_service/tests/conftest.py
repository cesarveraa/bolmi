# tests/conftest.py
import os
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# ---------------------------
# IMPORTANT:
# Settings se instancian al importar app.core.config,
# así que seteamos ENV antes de importar el "app".
# ---------------------------
os.environ["ENV_FILE"] = os.path.join(os.path.dirname(__file__), ".env.test")

from app.core.db import Base, get_db
from app.core.security import get_password_hash
from app.main import create_app
from app.models.models import Persona, Rol, Sindicato, Usuario, UsuarioSindicato


@pytest.fixture(scope="function")
def engine():
    """
    SQLite in-memory compartido para toda la duración del test (mismo proceso).
    StaticPool + check_same_thread=False permite usar la misma DB en múltiples sesiones.
    """
    eng = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(eng)
    return eng


@pytest.fixture(scope="function")
def db_session(engine):
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="function")
def seed_basic(db_session):
    """
    Seed mínimo para que auth funcione:
    - Roles: CONDUCTOR, ADMIN_SINDICATO, PRESIDENTE
    - Sindicato id=1
    - Admin (staff) con rol ADMIN_SINDICATO
    - Conductor con rol CONDUCTOR
    """
    # Roles
    r_conductor = Rol(rol="CONDUCTOR", descripcion="Rol de conductor", estado="ACTIVO")
    r_admin = Rol(rol="ADMIN_SINDICATO", descripcion="Admin del sindicato", estado="ACTIVO")
    r_pres = Rol(rol="PRESIDENTE", descripcion="Presidente del sindicato", estado="ACTIVO")
    db_session.add_all([r_conductor, r_admin, r_pres])

    # Sindicato
    sindicato = Sindicato(
        id=1,
        nombre="Sindicato Demo",
        fecha_creacion=date.today(),
        presidente="Presidente Demo",
        vicepresidente="Vice Demo",
        direccion="La Paz",
        telefono="70000000",
        telefono2="70000001",
        afiliacion="Afiliación Demo",
    )
    db_session.add(sindicato)
    db_session.flush()

    # Persona + Usuario Admin
    p_admin = Persona(
        ci="9999999",
        nombre="Admin",
        apellido="Demo",
        zona="Centro",
        telefono="70000000",
        direccion="La Paz",
        sexo="M",
        departamento="La Paz",
        nacionalidad="Boliviana",
        fecha_nacimiento=date(1990, 1, 1),
        estado="ACTIVO",
    )
    db_session.add(p_admin)
    db_session.flush()

    u_admin = Usuario(
        username="admin1",
        email="admin@demo.com",
        password_hash=get_password_hash("AdminSeguro123"),
        estado="ACTIVO",
        persona_id=p_admin.id,
    )
    db_session.add(u_admin)
    db_session.flush()

    us_admin = UsuarioSindicato(
        tipo="ADMIN",
        rol_id=r_admin.id,
        sindicato_id=sindicato.id,
        usuario_id=u_admin.id,
    )
    db_session.add(us_admin)

    # Persona + Usuario Conductor
    p_cond = Persona(
        ci="1234567",
        nombre="Juan",
        apellido="Choque",
        zona="Miraflores",
        telefono="70111111",
        direccion="La Paz",
        sexo="M",
        departamento="La Paz",
        nacionalidad="Boliviana",
        fecha_nacimiento=date(1995, 5, 5),
        estado="ACTIVO",
    )
    db_session.add(p_cond)
    db_session.flush()

    u_cond = Usuario(
        username="cond1",
        email="cond1@demo.com",
        password_hash=get_password_hash("Conductor123"),
        estado="ACTIVO",
        persona_id=p_cond.id,
    )
    db_session.add(u_cond)
    db_session.flush()

    us_cond = UsuarioSindicato(
        tipo="CONDUCTOR",
        rol_id=r_conductor.id,
        sindicato_id=sindicato.id,
        usuario_id=u_cond.id,
    )
    db_session.add(us_cond)

    db_session.commit()

    return {
        "roles": {"CONDUCTOR": r_conductor, "ADMIN_SINDICATO": r_admin, "PRESIDENTE": r_pres},
        "sindicato": sindicato,
        "admin": {"persona": p_admin, "user": u_admin, "us": us_admin},
        "conductor": {"persona": p_cond, "user": u_cond, "us": us_cond},
    }


@pytest.fixture(scope="function")
def client(db_session):
    """
    FastAPI TestClient con override de get_db para usar la session del test.
    """
    app = create_app()

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as c:
        yield c
