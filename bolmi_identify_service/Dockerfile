# syntax=docker/dockerfile:1
# ─────────────────────────────────────────────────────────────────────────────
# bolmi_identify_service — multi-stage, non-root
# Build context: workspace root   (docker build -f bolmi_identify_service/Dockerfile .)
# ─────────────────────────────────────────────────────────────────────────────

# ── Stage 1: builder ─────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /build

# Build-time system deps (compiler + libpq headers for psycopg2 / cryptography)
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# 1. Install bolmi-commons (workspace shared package)
COPY packages/bolmi_commons /build/bolmi_commons
RUN pip install --no-cache-dir /build/bolmi_commons

# 2. Install service dependencies
#    requirements.txt intentionally omits bolmi-commons (workspace-only dep).
COPY bolmi_identify_service/requirements.txt /build/requirements.txt
RUN pip install --no-cache-dir -r /build/requirements.txt

# ── Stage 2: runtime ─────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

# Non-root user for security
RUN addgroup --system bolmi \
    && adduser --system --ingroup bolmi --no-create-home bolmi

WORKDIR /app

# Copy installed Python packages and console scripts from builder
COPY --from=builder /usr/local/lib/python3.11/site-packages \
                    /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Copy application source
COPY bolmi_identify_service/app /app/app
COPY bolmi_identify_service/alembic /app/alembic
COPY bolmi_identify_service/alembic.ini /app/alembic.ini

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

USER bolmi
EXPOSE 8080

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
