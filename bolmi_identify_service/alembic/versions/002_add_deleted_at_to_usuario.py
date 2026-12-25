"""002 add deleted_at to usuario

Revision ID: 002_deleted_at
Revises: 001_initial
Create Date: 2026-05-30 00:00:00.000000

Agrega la columna deleted_at (timestamp nullable) a la tabla usuario.
Es el marcador de soft-delete para el flujo de eliminación de cuenta
(Apple App Store compliance + GDPR-style right-to-erasure del banco partner).

La columna es nullable: NULL = cuenta activa, NOT NULL = cuenta eliminada.
La lógica de anonimización (email, PII de persona) se ejecuta en el endpoint
DELETE /auth/me dentro de una transacción atómica — esta migración sólo
agrega el campo de metadata temporal.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "002_deleted_at"
down_revision: Union[str, None] = "001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("usuario")}

    if "deleted_at" not in cols:
        op.add_column(
            "usuario",
            sa.Column("deleted_at", sa.DateTime(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("usuario")}

    if "deleted_at" in cols:
        op.drop_column("usuario", "deleted_at")
