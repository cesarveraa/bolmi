from fastapi import APIRouter, Depends, HTTPException, Header, Request
from typing import Optional
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.schemas.cert import ChallengeResponse, RenewRequest, EnrollResponse
from app.services.renew_service import RenewService
import time

router = APIRouter()

# Simple in-memory rate limiter limitando a 5 peticiones cada 10 mins (600s) por IP/Token origin.
# Idealmente usaría Redis, pero se mantiene en RAM para el piloto.
rate_limit_store = {}

def apply_rate_limit(request: Request, access_token: str):
    now = time.time()
    # Usar los primeros 30 caracteres del token como fingerprint para bucket (sin decodificar asimetrico todavia)
    # y atenuar flood
    client_key = f"{request.client.host}:{access_token[:30] if access_token else 'no_token'}"
    
    if client_key not in rate_limit_store:
        rate_limit_store[client_key] = []
        
    requests = rate_limit_store.get(client_key, [])
    requests = [req_time for req_time in requests if now - req_time < 600]
    
    if len(requests) >= 5:
        raise HTTPException(status_code=429, detail="Too Many Requests. Maximum 5 challenges per 10 minutes.")
        
    requests.append(now)
    rate_limit_store[client_key] = requests


@router.post("/renew/challenge", response_model=ChallengeResponse, summary="Iniciar Renovación", status_code=201)
def generate_challenge(
    request: Request,
    authorization: Optional[str] = Header(None, description="Bearer <Access_Token>"),
    db: Session = Depends(get_db)
):
    """
    Invalida el challenge previo de este device, crea uno nuevo, impone Rate Limiting y devuelve el nonce.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    
    token = authorization.split(" ")[1]
    
    # Anti-Abuso O(1) Pre-Criptográfico
    apply_rate_limit(request, token)
    
    success, return_status, result_dict = RenewService.create_challenge(db, token)
    
    if not success:
        raise HTTPException(status_code=return_status, detail=result_dict.get("detail"))
        
    return ChallengeResponse(nonce=result_dict["nonce"], expires_at=result_dict["expires_at"])


@router.post("/renew", response_model=EnrollResponse, summary="Consumir Challenge y Firmar Nuevo CSR")
def execute_renewal(
    payload: RenewRequest,
    authorization: Optional[str] = Header(None, description="Bearer <Access_Token>"),
    x_device_signature: Optional[str] = Header(None, alias="X-Device-Signature", description="Base64 de la firma RSA-PSS o ECDSA del JSON Canonico"),
    db: Session = Depends(get_db)
):
    """
    Ejecuta la verificación criptográfica de posesión, invalida el cert antiguo e inyecta el nuevo.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    
    if x_device_signature is None:
        raise HTTPException(status_code=401, detail="Missing X-Device-Signature header")
    
    token = authorization.split(" ")[1]
    
    success, return_status, result_dict = RenewService.verify_and_renew(
        db=db,
        access_token=token,
        new_csr_pem=payload.new_csr_pem,
        signature_b64=x_device_signature
    )
    
    if not success:
        raise HTTPException(status_code=return_status, detail=result_dict.get("detail"))
        
    return EnrollResponse(
        certificate_pem=result_dict["certificate_pem"],
        serial_number=result_dict["serial_number"],
        thumbprint=result_dict["thumbprint"],
        not_before=result_dict["not_before"],
        not_after=result_dict["not_after"]
    )
