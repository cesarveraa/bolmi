"""001 initial schema incidencias_service

Revision ID: 001_initial
Revises:
Create Date: 2026-05-27 00:00:00.000000

This service reads viaje_incidencia but does not own any tables.
viaje_incidencia is owned and migrated by bolmi_viajes_service.
This migration is intentionally a no-op; it exists only to establish
the alembic_version head so future revisions can be added.

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "001_incidencias"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
