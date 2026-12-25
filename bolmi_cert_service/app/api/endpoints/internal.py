import logging
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.models import IssuedCertificate
from bolmi_commons.auth.internal_server import make_internal_auth_dependency

logger = logging.getLogger("internal_router")
router = APIRouter()

# OIDC + API-key dual-mode auth; mode controlled by INTERNAL_AUTH_MODE env var.
verify_internal_api_key = make_internal_auth_dependency()

class RevokeRequest(BaseModel):
    device_id: str = Field(..., description="UUID del dispositivo biológico a revocar")
    reason: str = Field("Banned by Identity Service", description="Motivo de la revocación")

@router.post("/cert/revoke", summary="Revocar Múltiples Certificados Activos de un Dispositivo")
def revoke_active_certificates(
    payload: RevokeRequest,
    authorized: bool = Depends(verify_internal_api_key),
    db: Session = Depends(get_db)
):
    try:
        device_uuid = uuid.UUID(payload.device_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="El device_id provisto no es un UUID válido")
        
    activos = db.query(IssuedCertificate).filter(
        IssuedCertificate.device_id == device_uuid,
        IssuedCertificate.status == 'ACTIVE'
    ).all()
    
    if not activos:
        return {"status": "ok", "message": "Ningún certificado X.509 activo fue encontrado para revocar", "revoked_count": 0}
        
    for cert in activos:
        cert.status = 'REVOKED'
        cert.revocation_reason = payload.reason
        cert.revoked_at = datetime.utcnow()
        
    db.commit()
    
    return {
        "status": "ok", 
        "message": f"{len(activos)} certificados bloqueados con éxito", 
        "revoked_count": len(activos)
    }
