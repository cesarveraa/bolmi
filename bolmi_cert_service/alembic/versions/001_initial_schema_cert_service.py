"""001 initial schema cert_service

Revision ID: 001_initial
Revises:
Create Date: 2026-03-18 00:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '001_cert'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    existing = bind.dialect.get_table_names(bind)

    if 'issued_certificates' not in existing:
        op.create_table(
            'issued_certificates',
            sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column('serial_number', sa.String(100), unique=True, nullable=False, index=True),
            sa.Column('device_id', postgresql.UUID(as_uuid=True), nullable=False, index=True),
            sa.Column('enrollment_jti', sa.String(255), unique=True, nullable=False, index=True),
            sa.Column('subject_dn', sa.String(255), nullable=False),
            sa.Column('issuer_dn', sa.String(255), nullable=False),
            sa.Column('thumbprint', sa.String(150), nullable=False),
            sa.Column('public_key_fingerprint', sa.String(150), nullable=False),
            sa.Column('signature_algorithm', sa.String(50), nullable=False),
            sa.Column('not_before', sa.DateTime(), nullable=False),
            sa.Column('not_after', sa.DateTime(), nullable=False),
            sa.Column('certificate_pem', sa.Text(), nullable=False),
            sa.Column('status', sa.String(20), nullable=False, server_default='ACTIVE'),
            sa.Column('revoked_at', sa.DateTime(), nullable=True),
            sa.Column('revocation_reason', sa.String(200), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint(
                "status IN ('ACTIVE', 'REVOKED', 'EXPIRED', 'ORPHANED_FAIL')",
                name='ck_cert_status'
            ),
        )

    if 'cert_challenges' not in existing:
        op.create_table(
            'cert_challenges',
            sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column('device_id', postgresql.UUID(as_uuid=True), nullable=False, index=True),
            sa.Column('nonce', sa.String(150), unique=True, nullable=False),
            sa.Column('status', sa.String(20), nullable=False, server_default='PENDING'),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.Column('consumed_at', sa.DateTime(), nullable=True),
            sa.CheckConstraint(
                "status IN ('PENDING', 'CONSUMED', 'EXPIRED')",
                name='ck_challenge_status'
            ),
        )

        # Partial unique index: solo puede haber un PENDING por device_id
        op.execute(
            "CREATE UNIQUE INDEX idx_single_active_challenge "
            "ON cert_challenges (device_id) "
            "WHERE status = 'PENDING'"
        )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_single_active_challenge")
    op.drop_table('cert_challenges')
    op.drop_table('issued_certificates')
