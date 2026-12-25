import logging
from datetime import datetime, timedelta
import uuid

from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, ec
from app.core.config import settings

logger = logging.getLogger("ca_service")

class CAService:
    _ca_key = None
    _ca_cert = None

    @classmethod
    def load_ca(cls):
        """Carga la CA intermedia desde las variables de entorno de forma segura."""
        if cls._ca_key and cls._ca_cert:
            return

        key_pem = settings.intermediate_ca_key_pem.strip()
        cert_pem = settings.intermediate_ca_cert_pem.strip()

        if not key_pem or not cert_pem:
            logger.error("No se pudo cargar la Intermediate CA desde las variables de entorno.")
            raise ValueError("Configuración de CA faltante o inválida.")

        try:
            cls._ca_key = serialization.load_pem_private_key(
                key_pem.encode('utf-8'),
                password=None
            )
            cls._ca_cert = x509.load_pem_x509_certificate(
                cert_pem.encode('utf-8')
            )
        except Exception as e:
            logger.critical(f"FATAL: Error criptográfico parseando CA intermedia. La llave no tiene formato PEM válido: {e}")
            cls._ca_key = None
            cls._ca_cert = None
            raise RuntimeError(f"Falla crítica parsing CA: {e}")

        # Validación estricta: la private key DEBE corresponder al cert público
        cert_pub_der = cls._ca_cert.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo
        )
        key_pub_der = cls._ca_key.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo
        )
        if cert_pub_der != key_pub_der:
            cls._ca_key = None
            cls._ca_cert = None
            logger.critical("FATAL: La private key NO corresponde al certificado de la CA intermedia.")
            raise RuntimeError("Intermediate CA key/cert mismatch. El servicio NO puede arrancar.")

    @staticmethod
    def _get_public_key_fingerprint(public_key) -> str:
        """Deriva el fingerprint Base64 URL Safe estricto a partir de la Public Key codificada en DER"""
        import base64
        der_bytes = public_key.public_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PublicFormat.SubjectPublicKeyInfo
        )
        digest = hashes.Hash(hashes.SHA256())
        digest.update(der_bytes)
        fp_bytes = digest.finalize()
        return base64.urlsafe_b64encode(fp_bytes).decode('utf-8').rstrip('=')

    @classmethod
    def validate_and_sign_csr(cls, csr_pem: str, expected_fingerprint: str, device_id: uuid.UUID) -> dict:
        """
        1. Recibe el CSR Crudo.
        2. Verifica el CSR matemáticamente y su firma.
        3. Valida llaves (ECDSA P-256 preferido, RSA 2048 minimo).
        4. Deriva la huella pública y verifica la igualdad de byte-a-byte con la recibida del Identity.
        5. Sobreescribe por completo el Subject.
        6. Emite el X.509 por 14 días.
        """
        cls.load_ca()

        try:
            csr = x509.load_pem_x509_csr(csr_pem.encode('utf-8'))
        except ValueError:
            raise ValueError("El CSR_PEM proporcionado no tiene un formato válido.")

        if not csr.is_signature_valid:
            raise ValueError("La firma del CSR es inválida.")

        public_key = csr.public_key()
        
        signature_algorithm_str = "sha256WithRSAEncryption"
        if isinstance(public_key, rsa.RSAPublicKey):
            if public_key.key_size < 2048:
                raise ValueError("Se exige RSA igual o superior a 2048 bits.")
        elif isinstance(public_key, ec.EllipticCurvePublicKey):
            if not isinstance(public_key.curve, ec.SECP256R1):
                raise ValueError("La curva ECDSA permitida es exclusivamente SECP256R1 (P-256).")
            signature_algorithm_str = "ecdsa-with-SHA256"
        else:
            raise ValueError("Algoritmo de llave pública no soportado.")

        # Aserción Estricta de Fingerprint (Evita man-in-the-middle y desvío Identity)
        actual_fingerprint = cls._get_public_key_fingerprint(public_key)
        if actual_fingerprint != expected_fingerprint:
            logger.warning(f"Fingerprint CSR: {actual_fingerprint} vs JWT FP: {expected_fingerprint}")
            raise ValueError("El fingerprint del CSR no concuerda con la pre-autorización.")

        # Vaciado radical del Subject
        subject = x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, str(device_id)),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Bolmi"),
            x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, "Identity")
        ])

        # Builder
        builder = x509.CertificateBuilder()
        builder = builder.subject_name(subject)
        builder = builder.issuer_name(cls._ca_cert.subject)
        builder = builder.public_key(public_key)
        
        serial_number = x509.random_serial_number()
        builder = builder.serial_number(serial_number)
        
        # Vigencia rigida
        not_before = datetime.utcnow()
        not_after = not_before + timedelta(days=14)
        
        builder = builder.not_valid_before(not_before)
        builder = builder.not_valid_after(not_after)
        
        # Eliminar cualquier extensión maliciosa. Formato vírgen standard
        builder = builder.add_extension(
            x509.BasicConstraints(ca=False, path_length=None), critical=True,
        )
        
        builder = builder.add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_encipherment=True if isinstance(public_key, rsa.RSAPublicKey) else False,
                content_commitment=False,
                data_encipherment=False,
                key_agreement=True if isinstance(public_key, ec.EllipticCurvePublicKey) else False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False
            ),
            critical=True
        )

        certificate = builder.sign(
            private_key=cls._ca_key,
            algorithm=hashes.SHA256()
        )
        
        cert_pem = certificate.public_bytes(serialization.Encoding.PEM).decode('utf-8')
        
        # Computar Thumbprint del Cert (Audit)
        der_cert = certificate.public_bytes(serialization.Encoding.DER)
        cert_digest = hashes.Hash(hashes.SHA256())
        cert_digest.update(der_cert)
        thumbprint = cert_digest.finalize().hex()
        
        # Generar Subject_DN string y Issuer_DN string para base de datos
        subject_dn_str = ", ".join([f"{a.oid._name}={a.value}" for a in subject])
        issuer_dn_str = ", ".join([f"{a.oid._name}={a.value}" for a in cls._ca_cert.subject])

        return {
            "serial_number": str(serial_number),
            "thumbprint": thumbprint,
            "public_key_fingerprint": expected_fingerprint,
            "subject_dn": subject_dn_str,
            "issuer_dn": issuer_dn_str,
            "signature_algorithm": signature_algorithm_str,
            "not_before": not_before,
            "not_after": not_after,
            "certificate_pem": cert_pem
        }
