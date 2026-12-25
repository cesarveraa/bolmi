"""001 initial schema sindicato_service

Revision ID: 001_initial
Revises:
Create Date: 2026-05-28 00:00:00.000000

sindicato_service owns no tables. All models are read-only stubs from
bolmi_identify_service. This migration is intentionally a no-op so the
standard `alembic upgrade head` call in the Dockerfile succeeds.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "001_sindicato"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
