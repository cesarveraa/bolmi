import logging
import uuid
from typing import Tuple, Dict

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from jose import jwt, JWTError

from app.core.config import settings
from app.models.models import IssuedCertificate
from app.services.ca_service import CAService
from app.services.identity_service_client import IdentityServiceClient

logger = logging.getLogger("enroll_service")

class EnrollService:
    
    @staticmethod
    def _decode_and_validate_jwt(enrollment_token: str) -> dict:
        """
        No confía en nada, valida matemáticamente la firma del JWKS expuesto localmente
        vía la llave pública RS256 persistida.
        """
        if not settings.jwt_public_key_pem:
            logger.error("jwt_public_key_pem no esta configurado en ENV")
            raise ValueError("Configuraci\u00f3n del servidor PKI incompleta.")

        try:
            data = jwt.decode(
                enrollment_token, 
                settings.jwt_public_key_pem, 
                algorithms=[settings.jwt_algorithm]
            )
        except JWTError as e:
            logger.warning(f"Error parseando o verificando JWT: {e}")
            raise ValueError("Token de enrollment inv\u00e1lido o expirado.")
            
        if data.get("kind") != "enrollment":
            raise ValueError("El JWT provisto no es de tipo 'enrollment'.")
            
        if not data.get("jti") or not data.get("device_id") or not data.get("public_key_fingerprint"):
            raise ValueError("El token carece de los reclamos mandatorios (jti, device_id, public_key_fingerprint).")
            
        return data

    @classmethod
    def execute_enrollment(cls, db: Session, enrollment_token: str, csr_pem: str) -> Tuple[bool, int, Dict]:
        """
        Orquesta:
        1. Decode JWT.
        2. S2S Authorize.
        3. CAService firma.
        4. S2S Complete.
        5. db.add() a IssuedCertificates
        """
        try:
            jwt_data = cls._decode_and_validate_jwt(enrollment_token)
        except ValueError as e:
            return False, 401, {"detail": str(e)}

        jti = jwt_data["jti"]
        device_id_str = jwt_data["device_id"]
        expected_fp = jwt_data["public_key_fingerprint"]
        
        logger.info("[BOLMI_CERT_CONFLICT] Entrada a execute_enrollment")
        logger.info(f"[BOLMI_CERT_CONFLICT] Enrollment JTI: {jti}")
        logger.info(f"[BOLMI_CERT_CONFLICT] Fingerprint Recibido JWT: {expected_fp}")
        
        try:
            device_id = uuid.UUID(device_id_str)
        except ValueError:
            return False, 400, {"detail": "device_id en token no es un UUID v\u00e1lido."}

        # --- S2S 1: Authorize ---
        authz_resp = IdentityServiceClient.authorize(enrollment_token, expected_fp)
        logger.info(f"[BOLMI_CERT_CONFLICT] S2S Authorize payload Result: {authz_resp}")
        
        if not authz_resp["success"]:
            # If identity blocks, we abort
            return False, authz_resp["status_code"], {"detail": authz_resp["detail"]}
            
        # --- PKI Local: Parseo, validación min 2048 y Firma X.509 Ram ---
        try:
            cert_dict = CAService.validate_and_sign_csr(csr_pem, expected_fp, device_id)
        except ValueError as e:
            return False, 400, {"detail": str(e)}
        except Exception as e:
            logger.error(f"Error criptografico: {str(e)}")
            return False, 500, {"detail": "Fallo forjando el certificado X.509 internamente."}
            
        # --- S2S 2: Complete ---
        comp_resp = IdentityServiceClient.complete(enrollment_token, cert_dict)
        logger.info(f"[BOLMI_CERT_CONFLICT] S2S Complete payload Result: {comp_resp}")
        
        if not comp_resp["success"]:
            # Red fatal en S2S o identity crasheó. El X.509 existe materialmente en RAM.
            # Según diseño (ORPHANED_FAIL) se debe persistir forzosamente para la CRL y matar la peticion.
            orphan_cert = IssuedCertificate(
                serial_number=cert_dict["serial_number"],
                device_id=device_id,
                enrollment_jti=jti,
                subject_dn=cert_dict["subject_dn"],
                issuer_dn=cert_dict["issuer_dn"],
                thumbprint=cert_dict["thumbprint"],
                public_key_fingerprint=cert_dict["public_key_fingerprint"],
                signature_algorithm=cert_dict["signature_algorithm"],
                not_before=cert_dict["not_before"],
                not_after=cert_dict["not_after"],
                certificate_pem=cert_dict["certificate_pem"],
                status='ORPHANED_FAIL'
            )
            db.add(orphan_cert)
            try:
                db.commit()
            except IntegrityError:
                db.rollback() # Si ya existia, fue reintento
            return False, comp_resp.get("status_code", 500), {"detail": comp_resp.get("detail", "Error en S2S Complete.")}
            
        # Caso especial: Multi-tap/reintento, red falló al medio, identity devolvio already_completed.
        if comp_resp.get("status") == "already_completed":
            # Rescatamos la fila de nuestra DB atada al exacto JTI original
            existing_cert = db.query(IssuedCertificate).filter(
                IssuedCertificate.enrollment_jti == jti,
                IssuedCertificate.status == 'ACTIVE'
            ).first()
            if existing_cert:
                return True, 200, {
                    "certificate_pem": existing_cert.certificate_pem,
                    "serial_number": existing_cert.serial_number,
                    "thumbprint": existing_cert.thumbprint,
                    "not_before": existing_cert.not_before.isoformat(),
                    "not_after": existing_cert.not_after.isoformat()
                }
            else:
                return False, 500, {"detail": "Inconsistencia transaccional: S2S reporta exito pero no hay rastro local valido."}

        # Camino Feliz
        final_cert = IssuedCertificate(
            serial_number=cert_dict["serial_number"],
            device_id=device_id,
            enrollment_jti=jti,
            subject_dn=cert_dict["subject_dn"],
            issuer_dn=cert_dict["issuer_dn"],
            thumbprint=cert_dict["thumbprint"],
            public_key_fingerprint=cert_dict["public_key_fingerprint"],
            signature_algorithm=cert_dict["signature_algorithm"],
            not_before=cert_dict["not_before"],
            not_after=cert_dict["not_after"],
            certificate_pem=cert_dict["certificate_pem"],
            status='ACTIVE'
        )
        
        db.add(final_cert)
        try:
            db.commit()
            db.refresh(final_cert)
            return True, 200, {
                "certificate_pem": final_cert.certificate_pem,
                "serial_number": final_cert.serial_number,
                "thumbprint": final_cert.thumbprint,
                "not_before": final_cert.not_before.isoformat(),
                "not_after": final_cert.not_after.isoformat()
            }
        except IntegrityError:
            db.rollback()
            return False, 409, {"detail": "Integrity Error en Base de Datos de Certificados"}
