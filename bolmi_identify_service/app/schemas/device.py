from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class DeviceRegisterRequest(BaseModel):
    installation_id: str = Field(..., max_length=150)
    device_name: str | None = Field(None, max_length=100)
    platform: str = Field(..., max_length=50)
    app_version: str | None = Field(None, max_length=20)
    nivel_confianza: str = Field("ALTA", max_length=20)
    app_identifier: str = Field("app.bolmi.conductor", max_length=50)
    
    # Datos de credencial (si el cliente quiere registrar en el mismo paso)
    public_key_fingerprint: str | None = Field(None, max_length=150)
    algoritmo: str | None = Field(None, max_length=20)

class EnrollmentStartRequest(BaseModel):
    public_key_fingerprint: str = Field(..., max_length=150)

class EnrollmentAuthorizeRequest(BaseModel):
    public_key_fingerprint: str = Field(..., max_length=150)

class EnrollmentCompleteRequest(BaseModel):
    serial_number: str = Field(..., max_length=100)
    thumbprint: str = Field(..., max_length=150)
    public_key_fingerprint: str = Field(..., max_length=150)
    subject_dn: str = Field(..., max_length=255)
    issuer_dn: str = Field(..., max_length=255)
    signature_algorithm: str = Field(..., max_length=50)
    not_before: datetime
    not_after: datetime
    certificate_pem: str

class DeviceOut(BaseModel):
    id: UUID
    installation_id: str
    device_name: str | None
    platform: str
    nivel_confianza: str
    estado: str
    last_seen_at: datetime
    
    class Config:
        from_attributes = True

class EnrollmentTokenOut(BaseModel):
    enrollment_token: str
    expires_in: int

class CertificateRecoveryOut(BaseModel):
    certificate_pem: str
    serial_number: str
    not_after: datetime
