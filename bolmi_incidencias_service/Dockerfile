# syntax=docker/dockerfile:1
# ─────────────────────────────────────────────────────────────────────────────
# bolmi_incidencias_service — multi-stage, non-root
# Build context: workspace root   (docker build -f bolmi_incidencias_service/Dockerfile .)
# ─────────────────────────────────────────────────────────────────────────────

# ── Stage 1: builder ─────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /build

RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY packages/bolmi_commons /build/bolmi_commons
RUN pip install --no-cache-dir /build/bolmi_commons

COPY bolmi_incidencias_service/requirements.txt /build/requirements.txt
RUN pip install --no-cache-dir -r /build/requirements.txt

# ── Stage 2: runtime ─────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

RUN addgroup --system bolmi \
    && adduser --system --ingroup bolmi --no-create-home bolmi

WORKDIR /app

COPY --from=builder /usr/local/lib/python3.11/site-packages \
                    /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

COPY bolmi_incidencias_service/app /app/app
COPY bolmi_incidencias_service/alembic /app/alembic
COPY bolmi_incidencias_service/alembic.ini /app/alembic.ini

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

USER bolmi
EXPOSE 8080

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
