"""001 initial schema identify_service

Revision ID: 001_initial
Revises:
Create Date: 2026-05-28 00:00:00.000000

NOTE: certificado_dispositivo ↔ enrollment_request have a circular FK.
      Resolution: create certificado_dispositivo first without the
      enrollment_request_id FK, create enrollment_request next, then
      add the FK back via create_foreign_key.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    # ── 1. persona ────────────────────────────────────────────────────────────
    if "persona" not in existing:
        op.create_table(
            "persona",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            # ci and telefono are encrypted at rest (FernetEncryptedType → VARCHAR(255))
            sa.Column("ci", sa.String(255), nullable=False, unique=True),
            sa.Column("nombre", sa.String(50), nullable=False),
            sa.Column("apellido", sa.String(50), nullable=False),
            sa.Column("zona", sa.String(50), nullable=False),
            sa.Column("telefono", sa.String(255), nullable=False),
            sa.Column("direccion", sa.String(150), nullable=False),
            sa.Column("sexo", sa.String(20), nullable=False),
            sa.Column("departamento", sa.String(50), nullable=False),
            sa.Column("nacionalidad", sa.String(50), nullable=False),
            sa.Column("fecha_nacimiento", sa.Date(), nullable=True),
            sa.Column("estado", sa.String(20), nullable=False, server_default="ACTIVO"),
        )

    # ── 2. rol ────────────────────────────────────────────────────────────────
    if "rol" not in existing:
        op.create_table(
            "rol",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("rol", sa.String(20), nullable=False, unique=True),
            sa.Column("descripcion", sa.String(500), nullable=False),
            sa.Column("estado", sa.String(20), nullable=False, server_default="ACTIVO"),
        )

    # ── 3. sindicato ──────────────────────────────────────────────────────────
    if "sindicato" not in existing:
        op.create_table(
            "sindicato",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("nombre", sa.String(50), nullable=False),
            sa.Column("fecha_creacion", sa.Date(), nullable=False),
            sa.Column("presidente", sa.String(50), nullable=False),
            sa.Column("vicepresidente", sa.String(50), nullable=False),
            sa.Column("direccion", sa.String(200), nullable=False),
            sa.Column("telefono", sa.String(20), nullable=False),
            sa.Column("telefono2", sa.String(20), nullable=False),
            sa.Column("afiliacion", sa.String(500), nullable=False),
        )

    # ── 4. usuario ────────────────────────────────────────────────────────────
    if "usuario" not in existing:
        op.create_table(
            "usuario",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("username", sa.String(30), nullable=True),
            sa.Column("email", sa.String(150), nullable=True),
            sa.Column("password_hash", sa.String(255), nullable=True),
            sa.Column("fecha_registro", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("estado", sa.String(20), nullable=False, server_default="ACTIVO"),
            sa.Column(
                "persona_id",
                sa.BigInteger(),
                sa.ForeignKey("persona.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
        )
        op.create_index(
            "idx_usuario_email_unique", "usuario", ["email"],
            unique=True,
            postgresql_where=sa.text("email IS NOT NULL"),
        )
        op.create_index(
            "idx_usuario_username_unique", "usuario", ["username"],
            unique=True,
            postgresql_where=sa.text("username IS NOT NULL"),
        )

    # ── 5. usuario_sindicato ──────────────────────────────────────────────────
    if "usuario_sindicato" not in existing:
        op.create_table(
            "usuario_sindicato",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("tipo", sa.String(20), nullable=True, server_default="CONDUCTOR"),
            sa.Column(
                "rol_id",
                sa.BigInteger(),
                sa.ForeignKey("rol.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
            sa.Column(
                "sindicato_id",
                sa.BigInteger(),
                sa.ForeignKey("sindicato.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
            sa.Column(
                "usuario_id",
                sa.BigInteger(),
                sa.ForeignKey("usuario.id", ondelete="RESTRICT"),
                nullable=False,
                index=True,
            ),
        )

    # ── 6. perfil_pasajero ────────────────────────────────────────────────────
    if "perfil_pasajero" not in existing:
        op.create_table(
            "perfil_pasajero",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column(
                "usuario_id",
                sa.BigInteger(),
                sa.ForeignKey("usuario.id", ondelete="CASCADE"),
                nullable=False,
                unique=True,
            ),
            sa.Column("telefono_normalizado", sa.String(20), nullable=False, unique=True),
            sa.Column("estado_verificacion", sa.String(50), nullable=True, server_default="COMPLETO"),
            sa.Column("preferencias_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("idx_perfil_pasajero_telefono", "perfil_pasajero", ["telefono_normalizado"])

    # ── 7. perfil_pasajero_flota ──────────────────────────────────────────────
    if "perfil_pasajero_flota" not in existing:
        op.create_table(
            "perfil_pasajero_flota",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column(
                "usuario_id",
                sa.BigInteger(),
                sa.ForeignKey("usuario.id", ondelete="CASCADE"),
                nullable=False,
                unique=True,
                index=True,
            ),
            sa.Column("buyer_segment", sa.String(30), nullable=False, server_default="FLOTA"),
            sa.Column("telefono_contacto", sa.String(20), nullable=True),
            sa.Column("documento_tipo", sa.String(20), nullable=True),
            sa.Column("documento_numero", sa.String(30), nullable=True),
            sa.Column("carnet_photo_base64", sa.Text(), nullable=True),
            sa.Column("carnet_photo_mime_type", sa.String(80), nullable=True),
            sa.Column("billing_display_name", sa.String(160), nullable=True),
            sa.Column("billing_tax_id", sa.String(50), nullable=True),
            sa.Column("billing_email", sa.String(150), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    # ── 8. otp_challenge ──────────────────────────────────────────────────────
    if "otp_challenge" not in existing:
        op.create_table(
            "otp_challenge",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("telefono", sa.String(30), nullable=False),
            sa.Column("codigo_hash", sa.String(255), nullable=False),
            sa.Column("intentos_fallidos", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("cooldown_until", sa.DateTime(), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("estado", sa.String(20), nullable=False, server_default="PENDIENTE"),
            sa.CheckConstraint(
                "estado IN ('PENDIENTE', 'USADO', 'EXPIRADO', 'BLOQUEADO')",
                name="chk_otp_estado",
            ),
        )
        op.create_index("idx_otp_challenge_telefono", "otp_challenge", ["telefono"])
        op.execute(
            "CREATE INDEX idx_otp_challenge_telefono_estado "
            "ON otp_challenge (telefono, estado) "
            "WHERE estado = 'PENDIENTE'"
        )

    # ── 9. dispositivo ────────────────────────────────────────────────────────
    if "dispositivo" not in existing:
        op.create_table(
            "dispositivo",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column(
                "usuario_id",
                sa.BigInteger(),
                sa.ForeignKey("usuario.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("installation_id", sa.String(150), unique=True, nullable=False),
            sa.Column("device_name", sa.String(100), nullable=True),
            sa.Column("platform", sa.String(50), nullable=False),
            sa.Column("app_version", sa.String(20), nullable=True),
            sa.Column("app_identifier", sa.String(50), nullable=False, server_default="app.bolmi.conductor"),
            sa.Column("nivel_confianza", sa.String(20), nullable=True, server_default="ALTA"),
            sa.Column("estado", sa.String(20), nullable=True, server_default="ACTIVO"),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("last_seen_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
            sa.Column("revocation_reason", sa.String(200), nullable=True),
            sa.CheckConstraint("nivel_confianza IN ('ALTA', 'BAJA')", name="chk_dispositivo_nivel"),
            sa.CheckConstraint("estado IN ('ACTIVO', 'REVOCADO', 'RETIRADO')", name="chk_dispositivo_estado"),
        )
        op.create_index("idx_dispositivo_usuario_id_estado", "dispositivo", ["usuario_id", "estado"])
        op.create_index("idx_dispositivo_installation_id", "dispositivo", ["installation_id"])
        op.create_index("idx_dispositivo_app_identifier", "dispositivo", ["app_identifier"])
        op.execute(
            "CREATE UNIQUE INDEX idx_dispositivo_installation_app "
            "ON dispositivo (installation_id, app_identifier)"
        )

    # ── 10. credencial_dispositivo ────────────────────────────────────────────
    if "credencial_dispositivo" not in existing:
        op.create_table(
            "credencial_dispositivo",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column(
                "dispositivo_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("dispositivo.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("public_key_fingerprint", sa.String(150), unique=True, nullable=False),
            sa.Column("algoritmo", sa.String(20), nullable=False),
            sa.Column("estado", sa.String(20), nullable=True, server_default="ACTIVA"),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
            sa.Column("revocation_reason", sa.String(200), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint("estado IN ('ACTIVA', 'REVOCADA')", name="chk_cred_estado"),
        )
        op.create_index("idx_credencial_dispositivo_id", "credencial_dispositivo", ["dispositivo_id"])
        op.execute(
            "CREATE UNIQUE INDEX idx_credencial_unica_activa "
            "ON credencial_dispositivo (dispositivo_id) "
            "WHERE estado = 'ACTIVA'"
        )

    # ── 11. sesion ────────────────────────────────────────────────────────────
    if "sesion" not in existing:
        op.create_table(
            "sesion",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column(
                "usuario_id",
                sa.BigInteger(),
                sa.ForeignKey("usuario.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "dispositivo_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("dispositivo.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("refresh_token_jti", sa.String(255), unique=True, nullable=False),
            sa.Column("token_version_snapshot", sa.Integer(), nullable=True, server_default="1"),
            sa.Column("ip_address", sa.String(50), nullable=True),
            sa.Column("user_agent", sa.String(255), nullable=True),
            sa.Column("estado", sa.String(20), nullable=True, server_default="ACTIVA"),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("last_refresh_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("access_token_last_issued_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
            sa.Column("revocation_reason", sa.String(200), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint("estado IN ('ACTIVA', 'CERRADA', 'REVOCADA')", name="chk_sesion_estado"),
        )
        op.create_index("idx_sesion_usuario_id_estado", "sesion", ["usuario_id", "estado"])
        op.create_index("idx_sesion_refresh_token_jti", "sesion", ["refresh_token_jti"])

    # ── 12. certificado_dispositivo (WITHOUT circular FK to enrollment_request)
    if "certificado_dispositivo" not in existing:
        op.create_table(
            "certificado_dispositivo",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column(
                "dispositivo_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("dispositivo.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column(
                "credencial_dispositivo_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("credencial_dispositivo.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            # enrollment_request_id column added here but FK added AFTER enrollment_request
            # exists (see step 14) to break the circular dependency.
            sa.Column("enrollment_request_id", postgresql.UUID(as_uuid=True), nullable=True),
            sa.Column("serial_number", sa.String(100), unique=True, nullable=False),
            sa.Column("thumbprint", sa.String(150), unique=True, nullable=False),
            sa.Column("public_key_fingerprint", sa.String(150), nullable=False),
            sa.Column("subject_dn", sa.String(255), nullable=False),
            sa.Column("issuer_dn", sa.String(255), nullable=False),
            sa.Column("signature_algorithm", sa.String(50), nullable=True),
            sa.Column("not_before", sa.DateTime(), nullable=False),
            sa.Column("not_after", sa.DateTime(), nullable=False),
            sa.Column("estado", sa.String(20), nullable=True, server_default="ACTIVO"),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
            sa.Column("revocation_reason", sa.String(200), nullable=True),
            sa.Column("certificate_pem", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint("estado IN ('ACTIVO', 'REVOCADO', 'EXPIRADO')", name="chk_cert_estado"),
        )
        op.create_index("idx_cert_serial_number", "certificado_dispositivo", ["serial_number"])
        op.create_index("idx_cert_thumbprint", "certificado_dispositivo", ["thumbprint"])
        op.create_index("idx_cert_cred_estado", "certificado_dispositivo", ["credencial_dispositivo_id", "estado"])
        op.execute(
            "CREATE UNIQUE INDEX idx_cert_unico_activo "
            "ON certificado_dispositivo (credencial_dispositivo_id) "
            "WHERE estado = 'ACTIVO'"
        )

    # ── 13. enrollment_request ────────────────────────────────────────────────
    if "enrollment_request" not in existing:
        op.create_table(
            "enrollment_request",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("token_jti", sa.String(255), unique=True, nullable=False),
            sa.Column("nonce", sa.String(255), unique=True, nullable=False),
            sa.Column(
                "usuario_id",
                sa.BigInteger(),
                sa.ForeignKey("usuario.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column(
                "dispositivo_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("dispositivo.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column(
                "credencial_dispositivo_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("credencial_dispositivo.id", ondelete="RESTRICT"),
                nullable=True,
            ),
            sa.Column("public_key_fingerprint_expected", sa.String(150), nullable=False),
            sa.Column("estado", sa.String(30), nullable=True, server_default="PENDIENTE"),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("requested_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("authorized_at", sa.DateTime(), nullable=True),
            sa.Column("consumed_at", sa.DateTime(), nullable=True),
            sa.Column("revocation_reason", sa.String(200), nullable=True),
            sa.Column(
                "certificado_dispositivo_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("certificado_dispositivo.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.CheckConstraint(
                "estado IN ('PENDIENTE', 'AUTORIZADO', 'CONSUMIDO', 'REVOCADO', 'EXPIRADO')",
                name="chk_enroll_estado",
            ),
        )
        op.create_index("idx_enrollment_token_jti", "enrollment_request", ["token_jti"])
        op.create_index("idx_enrollment_nonce", "enrollment_request", ["nonce"])
        op.create_index("idx_enroll_disp_estado", "enrollment_request", ["dispositivo_id", "estado"])

    # ── 14. Add the circular FK: certificado_dispositivo → enrollment_request ─
    # Use DO block so it's idempotent on re-run.
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM information_schema.table_constraints
                WHERE constraint_name = 'fk_cert_disp_enrollment_request'
                  AND table_name = 'certificado_dispositivo'
            ) THEN
                ALTER TABLE certificado_dispositivo
                    ADD CONSTRAINT fk_cert_disp_enrollment_request
                    FOREIGN KEY (enrollment_request_id)
                    REFERENCES enrollment_request(id)
                    ON DELETE RESTRICT;
            END IF;
        END
        $$;
    """)


def downgrade() -> None:
    op.execute(
        "ALTER TABLE certificado_dispositivo "
        "DROP CONSTRAINT IF EXISTS fk_cert_disp_enrollment_request"
    )
    op.drop_table("enrollment_request")
    op.drop_table("certificado_dispositivo")
    op.drop_table("sesion")
    op.drop_table("credencial_dispositivo")
    op.drop_table("dispositivo")
    op.drop_table("otp_challenge")
    op.drop_table("perfil_pasajero_flota")
    op.drop_table("perfil_pasajero")
    op.drop_table("usuario_sindicato")
    op.drop_table("usuario")
    op.drop_table("sindicato")
    op.drop_table("rol")
    op.drop_table("persona")
