import logging
import uuid
import secrets
import base64
from datetime import datetime, timedelta
from typing import Tuple, Dict

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa, ec, padding
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from jose import jwt, JWTError

from app.core.config import settings
from app.models.models import IssuedCertificate, CertChallenge
from app.services.ca_service import CAService
from app.services.identity_service_client import IdentityServiceClient

logger = logging.getLogger("renew_service")

class RenewService:
    
    @staticmethod
    def _validate_access_token(access_token: str) -> uuid.UUID:
        """Verifica el Access Token biológico usando la llave pública de Identity."""
        if not settings.jwt_public_key_pem:
            raise ValueError("Configuración del servidor PKI incompleta.")

        try:
            data = jwt.decode(
                access_token, 
                settings.jwt_public_key_pem, 
                algorithms=[settings.jwt_algorithm]
            )
        except JWTError as e:
            logger.warning(f"Error parseando Access Token: {e}")
            raise ValueError("Access Token inválido o expirado.")
            
        if data.get("kind") != "access":
            raise ValueError("El JWT provisto no es de tipo 'access'.")
            
        if not data.get("device_id"):
            raise ValueError("El token carece de device_id.")
            
        try:
            return uuid.UUID(data["device_id"])
        except ValueError:
            raise ValueError("device_id en token no es un UUID válido.")

    @classmethod
    def create_challenge(cls, db: Session, access_token: str) -> Tuple[bool, int, Dict]:
        try:
            device_id = cls._validate_access_token(access_token)
        except ValueError as e:
            return False, 401, {"detail": str(e)}

        # Transaccional: expirar challenges PENDING viejos 
        db.query(CertChallenge).filter(
            CertChallenge.device_id == device_id,
            CertChallenge.status == 'PENDING'
        ).update({"status": "EXPIRED"}, synchronize_session=False)
        
        # Generar nuevo
        nonce = secrets.token_hex(32)
        
        challenge = CertChallenge(
            device_id=device_id,
            nonce=nonce,
            status='PENDING',
            expires_at=datetime.utcnow() + timedelta(minutes=2)
        )
        db.add(challenge)
        
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            logger.warning(f"UniqueViolation en challenge para device {device_id}. Colisión concurrente detectada.")
            return False, 409, {"detail": "Challenge concurrente detectado para este dispositivo. Reintente."}
        except Exception as e:
            db.rollback()
            logger.error(f"Error insertando challenge: {str(e)}")
            return False, 500, {"detail": "Error de base de datos creando challenge."}
            
        return True, 201, {"nonce": nonce, "expires_at": challenge.expires_at.isoformat()}

    @classmethod
    def verify_and_renew(
        cls, db: Session, access_token: str, new_csr_pem: str, signature_b64: str
    ) -> Tuple[bool, int, Dict]:
        
        try:
            device_id = cls._validate_access_token(access_token)
        except ValueError as e:
            return False, 401, {"detail": str(e)}
            
        # Buscar Challenge PENDING
        challenge = db.query(CertChallenge).filter(
            CertChallenge.device_id == device_id,
            CertChallenge.status == 'PENDING'
        ).first()
        
        if not challenge or challenge.expires_at < datetime.utcnow():
            return False, 403, {"detail": "Challenge inexistente o expirado. Pida uno nuevo."}
            
        nonce_hex = challenge.nonce
        
        # Inactivar el Challenge para que no sea reutilizado
        challenge.status = 'CONSUMED'
        challenge.consumed_at = datetime.utcnow()
        db.flush() 

        # Lookup: Certificado Anterior Activo
        old_cert = db.query(IssuedCertificate).filter(
            IssuedCertificate.device_id == device_id,
            IssuedCertificate.status == 'ACTIVE'
        ).first()
        
        if not old_cert:
            db.rollback()
            return False, 403, {"detail": "No existe un certificado previo activo para renovar. Debe hacer enrollment."}
            
        # Parse old X509 to extract exact Public Key
        old_x509 = x509.load_pem_x509_certificate(old_cert.certificate_pem.encode('utf-8'))
        public_key = old_x509.public_key()
        
        # Computar Canonical String: device_uuid|sha256_hex_csr_pem|nonce
        # IMPORTANTE: Se hashea el PEM tal cual (no DER) porque el cliente
        # solo tiene acceso al PEM string y hashea eso directamente.
        try:
            csr_obj = x509.load_pem_x509_csr(new_csr_pem.encode('utf-8'))
        except Exception:
            db.rollback()
            return False, 400, {"detail": "El nuevo CSR proporcionado es inválido."}
            
        digest = hashes.Hash(hashes.SHA256())
        digest.update(new_csr_pem.encode('utf-8'))
        new_csr_sha256_hex = digest.finalize().hex()
        
        canonical_string = f"{str(device_id)}|{new_csr_sha256_hex}|{nonce_hex}"
        canonical_bytes = canonical_string.encode('utf-8')
        
        try:
            signature_bytes = base64.b64decode(signature_b64)
        except Exception:
            db.rollback()
            return False, 400, {"detail": "La firma no está en Base64 válido."}

        # Verificación Criptográfica — SIN Prehash.
        # Android usa Signature.getInstance("SHA256withECDSA") que hashea internamente.
        # El servidor debe pasar los bytes crudos + hashes.SHA256() para que la library
        # haga el hash una sola vez (idéntico a lo que Android hizo).
        try:
            if isinstance(public_key, rsa.RSAPublicKey):
                public_key.verify(
                    signature_bytes,
                    canonical_bytes,
                    padding.PSS(
                        mgf=padding.MGF1(hashes.SHA256()),
                        salt_length=32
                    ),
                    hashes.SHA256()
                )
            elif isinstance(public_key, ec.EllipticCurvePublicKey):
                public_key.verify(
                    signature_bytes,
                    canonical_bytes,
                    ec.ECDSA(hashes.SHA256())
                )
            else:
                raise InvalidSignature()
        except InvalidSignature:
            db.rollback()
            return False, 403, {"detail": "Firma matemática del Canonical String inválida. No es poseedor de la llave."}

        # Prueba Current Possession Superada
        # Obtener el fingerprint publico esperado para poder firmar
        expected_fp = CAService._get_public_key_fingerprint(csr_obj.public_key())
        
        try:
            new_cert_dict = CAService.validate_and_sign_csr(new_csr_pem, expected_fp, device_id)
        except Exception as e:
            db.rollback()
            logger.error(f"Error criptográfico en renovación: {str(e)}")
            return False, 500, {"detail": "Fallo firmando el nuevo CSR."}
            
        # Revocación lógica antigua, creación del nuevo, en misma Transacción
        old_cert.status = 'REVOKED'
        old_cert.revocation_reason = "Superseded"
        old_cert.revoked_at = datetime.utcnow()
        
        # S2S: Notificar a Identity de la renovación (best-effort, no bloqueante)
        notify_resp = IdentityServiceClient.notify_renewal(
            device_id=str(device_id),
            new_cert_dict=new_cert_dict,
            old_serial_number=old_cert.serial_number
        )
        
        if notify_resp.get("success") and notify_resp.get("correlation_id"):
            renewal_jti = notify_resp["correlation_id"]
        else:
            # Best-effort falló. Marcamos con prefijo auditable para reconciliación futura.
            renewal_jti = f"renew-unnotified-{uuid.uuid4()}"
            logger.warning(f"Identity no fue notificado de renovación para device {device_id}. JTI local: {renewal_jti}")
        
        new_cert_row = IssuedCertificate(
            serial_number=new_cert_dict["serial_number"],
            device_id=device_id,
            enrollment_jti=renewal_jti,
            subject_dn=new_cert_dict["subject_dn"],
            issuer_dn=new_cert_dict["issuer_dn"],
            thumbprint=new_cert_dict["thumbprint"],
            public_key_fingerprint=new_cert_dict["public_key_fingerprint"],
            signature_algorithm=new_cert_dict["signature_algorithm"],
            not_before=new_cert_dict["not_before"],
            not_after=new_cert_dict["not_after"],
            certificate_pem=new_cert_dict["certificate_pem"],
            status='ACTIVE'
        )
        
        db.add(new_cert_row)
        
        try:
            db.commit()
            return True, 200, {
                "certificate_pem": new_cert_row.certificate_pem,
                "serial_number": new_cert_row.serial_number,
                "thumbprint": new_cert_row.thumbprint,
                "not_before": new_cert_row.not_before.isoformat(),
                "not_after": new_cert_row.not_after.isoformat()
            }
        except IntegrityError:
            db.rollback()
            return False, 409, {"detail": "Conflicto interno de base de datos en Commit de renovación."}
