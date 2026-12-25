import uuid

from sqlalchemy import Column, String, DateTime, Index, CheckConstraint, Text, text, func
from sqlalchemy.dialects.postgresql import UUID

from app.core.db import Base


class IssuedCertificate(Base):
    __tablename__ = "issued_certificates"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    serial_number = Column(String(100), unique=True, nullable=False, index=True)
    device_id = Column(UUID(as_uuid=True), index=True, nullable=False)
    enrollment_jti = Column(String(255), unique=True, index=True, nullable=False)

    subject_dn = Column(String(255), nullable=False)
    issuer_dn = Column(String(255), nullable=False)

    thumbprint = Column(String(150), nullable=False)
    public_key_fingerprint = Column(String(150), nullable=False)
    signature_algorithm = Column(String(50), nullable=False)

    not_before = Column(DateTime, nullable=False)
    not_after = Column(DateTime, nullable=False)
    certificate_pem = Column(Text, nullable=False)

    status = Column(String(20), nullable=False, server_default="ACTIVE")
    revoked_at = Column(DateTime, nullable=True)
    revocation_reason = Column(String(200), nullable=True)

    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("status IN ('ACTIVE', 'REVOKED', 'EXPIRED', 'ORPHANED_FAIL')", name="ck_cert_status"),
    )


class CertChallenge(Base):
    __tablename__ = "cert_challenges"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    device_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    nonce = Column(String(150), unique=True, nullable=False)
    status = Column(String(20), nullable=False, server_default="PENDING")

    created_at = Column(DateTime, nullable=False, server_default=func.now())
    expires_at = Column(DateTime, nullable=False)
    consumed_at = Column(DateTime, nullable=True)

    __table_args__ = (
        CheckConstraint("status IN ('PENDING', 'CONSUMED', 'EXPIRED')", name="ck_challenge_status"),
        Index("idx_single_active_challenge", "device_id", unique=True, postgresql_where=text("status = 'PENDING'")),
    )
