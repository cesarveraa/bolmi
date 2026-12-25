from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy.orm import Session
from datetime import datetime

from app.core.db import get_db
from app.schemas.cert import RecoveryResponse
from app.models.models import IssuedCertificate
from app.services.renew_service import RenewService 

router = APIRouter()

@router.get("/current", response_model=RecoveryResponse, summary="Recuperar de forma segura el Certificado Activo")
def get_current_certificate(
    authorization: str = Header(..., description="Bearer <Access_Token> de la API Rest base"),
    db: Session = Depends(get_db)
):
    """
    Soluciona el fallo "Emitido pero no Entregado / Fallo de Wifi".
    Permite descargar en caliente la llave pública enrolada actualmente sin orquestar identity.
    """
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Header Authorization inválido")
    
    token = authorization.split(" ")[1]
    
    # Valida el Access Token usando JWKS sin preguntar S2S
    try:
        device_id = RenewService._validate_access_token(token)
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
        
    # Extraer el unico que este activo. 
    cert = db.query(IssuedCertificate).filter(
        IssuedCertificate.device_id == device_id,
        IssuedCertificate.status == 'ACTIVE'
    ).first()
    
    # Comprobacion organica
    if not cert or cert.not_after < datetime.utcnow():
        raise HTTPException(status_code=404, detail="Dispositivo no posee certificado activo o expiró.")
        
    return RecoveryResponse(
        certificate_pem=cert.certificate_pem,
        serial_number=cert.serial_number,
        thumbprint=cert.thumbprint,
        not_before=cert.not_before,
        not_after=cert.not_after
    )
