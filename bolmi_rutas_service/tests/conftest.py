import os
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


@pytest.fixture(scope="session")
def settings():
    # Ensure test-friendly settings
    os.environ["ENVIRONMENT"] = "test"
    os.environ["DATABASE_URL"] = "sqlite+pysqlite:///./test.db"
    os.environ["DB_SSLMODE"] = "disable"
    os.environ["JWT_SECRET_KEY"] = "test-secret"
    os.environ["JWT_ALGORITHM"] = "HS256"
    os.environ["ALLOW_LEGACY_HS256"] = "true"
    os.environ["RATE_LIMIT_ENABLED"] = "false"
    os.environ["AUTH_STRICT_DB_CHECK"] = "false"

    from app.core.config import get_settings
    get_settings.cache_clear()
    return get_settings()


@pytest.fixture(scope="session")
def engine():
    engine = create_engine(
        "sqlite+pysqlite:///./test.db",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    # IMPORTANTE: importar modelos antes del create_all,
    # para que SQLAlchemy registre las tablas en metadata.
    from app.models import models  # noqa: F401 (solo para registrar)
    from app.models.models import Base  # <-- AJUSTA: donde esté tu Base

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    return engine


@pytest.fixture(scope="function")
def db_session(engine):
    from app.models.models import Rol, Usuario, UsuarioSindicato

    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = Session()
    try:
        # Seed minimal role/user
        session.query(UsuarioSindicato).delete()
        session.query(Usuario).delete()
        session.query(Rol).delete()
        session.commit()

        admin_role = Rol(id=2, rol="ADMIN_SINDICATO", descripcion="Admin", estado="ACTIVO")
        driver_role = Rol(id=1, rol="CONDUCTOR", descripcion="Conductor", estado="ACTIVO")
        session.add_all([admin_role, driver_role])
        session.commit()

        user = Usuario(id=1, username="admin1", email="admin@demo.com", estado="ACTIVO")
        session.add(user)
        session.commit()

        link = UsuarioSindicato(id=1, tipo="ADMIN", rol_id=2, sindicato_id=1, usuario_id=1)
        session.add(link)
        session.commit()

        yield session
    finally:
        session.close()


@pytest.fixture(scope="function")
def client(settings, engine, db_session):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker as _sessionmaker

    from app.core.db import get_db as _get_db
    from app.main import create_app

    app = create_app()
    TestingSessionLocal = _sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[_get_db] = override_get_db

    with TestClient(app) as c:
        yield c

    app.dependency_overrides.clear()

