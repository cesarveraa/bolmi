#!/bin/sh
set -e

echo "Esperando a postgres..."

echo "Ejecutando migraciones de base de datos..."
if command -v alembic > /dev/null 2>&1; then
    alembic upgrade head
else
    echo "Alembic no encontrado, usando create_all..."
    python -c "from app.core.config import settings; from sqlalchemy import create_engine; from app.models import Base; engine = create_engine(str(settings.database_url)); Base.metadata.create_all(bind=engine)" 2>/dev/null || echo "create_all skipped"
fi

echo "Arrancando cert_service..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8080
