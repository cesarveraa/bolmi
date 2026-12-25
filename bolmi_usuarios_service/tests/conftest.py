from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import get_db
from app.core.security import Principal, get_current_principal
from app.main import create_app
from app.models.models import Base, Persona, Rol, Sindicato, Usuario, UsuarioSindicato
from app.core.passwords import get_password_hash


@pytest.fixture(scope="session")
def engine():
    # In tests use SQLite
    url = os.getenv("TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
    eng = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {})
    Base.metadata.create_all(bind=eng)
    return eng


@pytest.fixture(scope="function")
def db_session(engine):
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()

    # Clean tables
    for tbl in reversed(Base.metadata.sorted_tables):
        db.execute(tbl.delete())
    db.commit()

    # Seed minimal data
    s = Sindicato(id=1, nombre="Sindicato Demo", direccion="La Paz")
    db.add(s)

    r_conductor = Rol(rol="CONDUCTOR", descripcion="Rol de conductor", estado="ACTIVO")
    r_admin = Rol(rol="ADMIN_SINDICATO", descripcion="Admin", estado="ACTIVO")
    r_pres = Rol(rol="PRESIDENTE", descripcion="Presidente", estado="ACTIVO")
    db.add_all([r_conductor, r_admin, r_pres])
    db.flush()

    p = Persona(ci="9999999", nombre="Admin", apellido="Demo", estado="ACTIVO")
    db.add(p)
    db.flush()

    u = Usuario(username="admin1", email="admin@demo.com", password_hash=get_password_hash("adminpass"), estado="ACTIVO", persona_id=p.id)
    db.add(u)
    db.flush()

    us = UsuarioSindicato(tipo="ADMIN", rol_id=r_pres.id, sindicato_id=s.id, usuario_id=u.id)
    db.add(us)
    db.commit()

    yield db

    db.close()


@pytest.fixture(scope="function")
def client(db_session):
    app = create_app()

    def _override_db():
        try:
            yield db_session
        finally:
            pass

    # Default principal is PRESIDENTE of sindicato 1
    principal = db_session.query(UsuarioSindicato).first()
    rol = db_session.query(Rol).filter(Rol.id == principal.rol_id).first()
    user = db_session.query(Usuario).filter(Usuario.id == principal.usuario_id).first()

    def _override_principal():
        return Principal(
            user_id=user.id,
            username=user.username,
            email=user.email,
            role_id=principal.rol_id,
            sindicato_id=principal.sindicato_id,
            usuario_sindicato_id=principal.id,
            role=rol.rol,
        )

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_principal] = _override_principal

    with TestClient(app) as c:
        yield c
