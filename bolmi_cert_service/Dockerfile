# syntax=docker/dockerfile:1
# ─────────────────────────────────────────────────────────────────────────────
# bolmi_cert_service — multi-stage, non-root
# Build context: workspace root   (docker build -f bolmi_cert_service/Dockerfile .)
#
# Special: runs Alembic migrations (alembic upgrade head) before starting uvicorn.
#          Upgraded to Python 3.11 (was 3.10 — pyproject.toml requires >=3.11).
# ─────────────────────────────────────────────────────────────────────────────

# ── Stage 1: builder ─────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /build

RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY packages/bolmi_commons /build/bolmi_commons
RUN pip install --no-cache-dir /build/bolmi_commons

COPY bolmi_cert_service/requirements.txt /build/requirements.txt
RUN pip install --no-cache-dir -r /build/requirements.txt

# ── Stage 2: runtime ─────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

RUN addgroup --system bolmi \
    && adduser --system --ingroup bolmi --no-create-home bolmi

WORKDIR /app

COPY --from=builder /usr/local/lib/python3.11/site-packages \
                    /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Application source
COPY bolmi_cert_service/app /app/app

# Alembic migration config (run at container startup, not at build time)
COPY bolmi_cert_service/alembic /app/alembic
COPY bolmi_cert_service/alembic.ini /app/alembic.ini

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

USER bolmi
EXPOSE 8080

# Runs Alembic migrations then starts the server.
# alembic upgrade head is idempotent — safe to run on every restart.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
