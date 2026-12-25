from pydantic import BaseModel, Field
from datetime import datetime

class EnrollRequest(BaseModel):
    csr_pem: str = Field(..., description="El archivo PEM generado por el dispositivo con el CSR a firmar.")

class EnrollResponse(BaseModel):
    certificate_pem: str
    serial_number: str
    thumbprint: str
    not_before: datetime
    not_after: datetime

class ChallengeResponse(BaseModel):
    nonce: str
    expires_at: datetime

class RenewChallengeRequest(BaseModel):
    # Ya no se ocupa porque pasamos a extraerlo del AccessToken vía Headers, pero si en futuro requiere body...
    pass

class RenewRequest(BaseModel):
    new_csr_pem: str = Field(..., description="Nuevo CSR PEM validado para la renovación")

class RecoveryResponse(BaseModel):
    certificate_pem: str
    serial_number: str
    thumbprint: str
    not_before: datetime
    not_after: datetime
