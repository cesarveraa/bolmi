from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy.orm import Session
from typing import Optional

from app.core.db import get_db
from app.schemas.cert import EnrollRequest, EnrollResponse
from app.services.enroll_service import EnrollService

router = APIRouter()

@router.post("/enroll", response_model=EnrollResponse, summary="Enrolar y expedir certificado inicial del Dispositivo")
def enroll_device(
    payload: EnrollRequest,
    enrollment_token: Optional[str] = Header(None, description="JWT de pre-autorización emitido por Identity Service"),
    db: Session = Depends(get_db)
):
    if enrollment_token is None:
        raise HTTPException(status_code=401, detail="Missing enrollment-token header")

    success, return_status, result_dict = EnrollService.execute_enrollment(
        db=db,
        enrollment_token=enrollment_token,
        csr_pem=payload.csr_pem
    )
    
    if not success:
        raise HTTPException(status_code=return_status, detail=result_dict.get("detail", "Error interno"))
        
    return EnrollResponse(
        certificate_pem=result_dict["certificate_pem"],
        serial_number=result_dict["serial_number"],
        thumbprint=result_dict["thumbprint"],
        not_before=result_dict["not_before"],
        not_after=result_dict["not_after"]
    )
