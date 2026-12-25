from __future__ import annotations

import logging
import sys
from pathlib import Path

from sqlalchemy import text

from app.core.db import engine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("bolmi_pagos_migrations")


def main() -> None:
    migrations_dir = Path(__file__).resolve().parent / "db" / "migrations"
    sql_paths = sorted(migrations_dir.glob("*.sql"))

    if not sql_paths:
        logger.info("No migration files found, skipping.")
        return

    had_errors = False

    for sql_path in sql_paths:
        sql_text = sql_path.read_text(encoding="utf-8")
        # Split into individual statements to avoid psycopg2 multi-statement errors
        statements = [s.strip() for s in sql_text.split(";") if s.strip()]

        for i, stmt in enumerate(statements, 1):
            try:
                with engine.begin() as conn:
                    conn.execute(text(stmt))
            except Exception as e:
                # Log the error with context but don't crash —
                # most statements use IF NOT EXISTS / IF NOT EXISTS patterns
                # so partial failures are expected on repeated runs.
                had_errors = True
                short_stmt = stmt[:120].replace("\n", " ")
                logger.warning(
                    "[%s] stmt %d/%d FAILED (non-fatal): %s — SQL: %s",
                    sql_path.name, i, len(statements), str(e)[:200], short_stmt,
                )
                continue

        logger.info("[bolmi_pagos_service] migration processed: %s", sql_path.name)

    if had_errors:
        logger.warning(
            "Some migration statements had errors (see above). "
            "This is expected if tables/indexes already exist or if "
            "CREATE EXTENSION requires elevated privileges. Proceeding with startup."
        )
    else:
        logger.info("All migrations applied cleanly.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Even if the entire migration runner crashes (e.g. DB unreachable),
        # we log it but exit 0 so the Dockerfile && chain continues to uvicorn.
        # Uvicorn will fail on its own if the DB is truly unreachable.
        logger.error("Migration runner failed critically: %s", exc)
    sys.exit(0)
