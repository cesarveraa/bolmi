"""
Suite funcional para cert_service.
Usa SQLite in-memory. Mockea Identity S2S. CA real de test.
Parchea settings directamente en cada módulo consumidor.
"""
import os
import pytest
import uuid
import base64
from datetime import datetime, timedelta
from unittest.mock import patch

from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa as rsa_mod
from jose import jwt as jose_jwt

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

# --- Step 1: Generate test crypto material BEFORE importing app ---
# CA Intermediate de test (ECDSA P-256)
_ca_key = ec.generate_private_key(ec.SECP256R1())
_ca_builder = x509.CertificateBuilder()
_ca_builder = _ca_builder.subject_name(x509.Name([
    x509.NameAttribute(NameOID.COMMON_NAME, "Test Intermediate CA"),
    x509.NameAttribute(NameOID.ORGANIZATION_NAME, "BolmiTest"),
]))
_ca_builder = _ca_builder.issuer_name(x509.Name([
    x509.NameAttribute(NameOID.COMMON_NAME, "Test Root CA"),
]))
_ca_builder = _ca_builder.public_key(_ca_key.public_key())
_ca_builder = _ca_builder.serial_number(x509.random_serial_number())
_ca_builder = _ca_builder.not_valid_before(datetime.utcnow())
_ca_builder = _ca_builder.not_valid_after(datetime.utcnow() + timedelta(days=365))
_ca_builder = _ca_builder.add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
_test_ca_cert = _ca_builder.sign(_ca_key, hashes.SHA256())

TEST_CA_KEY_PEM = _ca_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
TEST_CA_CERT_PEM = _test_ca_cert.public_bytes(serialization.Encoding.PEM).decode()

# JWT RSA key pair (simula Identity)
_jwt_key = rsa_mod.generate_private_key(public_exponent=65537, key_size=2048)
JWT_PUBLIC_PEM = _jwt_key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
JWT_PRIVATE_PEM = _jwt_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()

# --- Step 2: Set env vars BEFORE importing app modules ---
os.environ["INTERMEDIATE_CA_KEY_PEM"] = TEST_CA_KEY_PEM
os.environ["INTERMEDIATE_CA_CERT_PEM"] = TEST_CA_CERT_PEM
os.environ["JWT_PUBLIC_KEY_PEM"] = JWT_PUBLIC_PEM
os.environ["JWT_ALGORITHM"] = "RS256"
os.environ["INTERNAL_API_KEY"] = "test-s2s-key"
os.environ["DATABASE_URL"] = "sqlite:///./test_cert.db"
os.environ["IDENTITY_SERVICE_URL"] = "http://test-identity-service"  # mocked in tests

# NOW import app
from app.core.db import Base, get_db
from app.main import app
from app.models.models import IssuedCertificate, CertChallenge
from app.services.ca_service import CAService

from fastapi.testclient import TestClient

# --- DB Setup ---
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_cert.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})

@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db
Base.metadata.create_all(bind=engine)

# Force CA reload with test keys
CAService._ca_key = None
CAService._ca_cert = None
CAService.load_ca()

client = TestClient(app)

# --- Constants ---
TEST_DEVICE_ID = str(uuid.uuid4())

# --- Helpers ---
def generate_device_csr_p256():
    """Genera un CSR válido con P-256"""
    device_key = ec.generate_private_key(ec.SECP256R1())
    csr = x509.CertificateSigningRequestBuilder().subject_name(
        x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "device-test")])
    ).sign(device_key, hashes.SHA256())
    csr_pem = csr.public_bytes(serialization.Encoding.PEM).decode()
    
    der_bytes = device_key.public_key().public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    )
    digest = hashes.Hash(hashes.SHA256())
    digest.update(der_bytes)
    fp = base64.urlsafe_b64encode(digest.finalize()).decode('utf-8').rstrip('=')
    return csr_pem, device_key, fp

def make_enrollment_token(fingerprint, device_id=TEST_DEVICE_ID):
    payload = {
        "kind": "enrollment", "jti": str(uuid.uuid4()),
        "device_id": device_id, "public_key_fingerprint": fingerprint,
        "exp": datetime.utcnow() + timedelta(hours=1), "iat": datetime.utcnow()
    }
    return jose_jwt.encode(payload, JWT_PRIVATE_PEM, algorithm="RS256")

def make_access_token(device_id=TEST_DEVICE_ID):
    payload = {
        "kind": "access", "device_id": device_id, "sub": "test-user",
        "exp": datetime.utcnow() + timedelta(hours=1), "iat": datetime.utcnow()
    }
    return jose_jwt.encode(payload, JWT_PRIVATE_PEM, algorithm="RS256")


@pytest.fixture(autouse=True)
def clean_tables():
    yield
    db = TestingSessionLocal()
    db.query(IssuedCertificate).delete()
    db.query(CertChallenge).delete()
    db.commit()
    db.close()


# =====================
# A. ENROLL TESTS  
# =====================
class TestEnrollEndpoint:
    
    @patch("app.services.enroll_service.IdentityServiceClient")
    def test_enroll_happy_path(self, mock_identity):
        csr_pem, _, fp = generate_device_csr_p256()
        token = make_enrollment_token(fp)
        mock_identity.authorize.return_value = {"success": True, "status": "authorized", "dispositivo_id": TEST_DEVICE_ID, "usuario_id": 1}
        mock_identity.complete.return_value = {"success": True, "status": "completed", "certificado_id": str(uuid.uuid4())}
        
        resp = client.post("/cert/enroll", json={"csr_pem": csr_pem}, headers={"enrollment-token": token})
        assert resp.status_code == 200, resp.json()
        data = resp.json()
        assert data["certificate_pem"].startswith("-----BEGIN CERTIFICATE-----")
        assert "serial_number" in data
        assert "not_after" in data
    
    def test_enroll_missing_token(self):
        resp = client.post("/cert/enroll", json={"csr_pem": "fake"})
        assert resp.status_code == 401

    def test_enroll_invalid_jwt(self):
        resp = client.post("/cert/enroll", json={"csr_pem": "fake"}, headers={"enrollment-token": "eyJ.invalid.sig"})
        assert resp.status_code == 401

    @patch("app.services.enroll_service.IdentityServiceClient")
    def test_enroll_fingerprint_mismatch(self, mock_identity):
        csr_pem, _, fp = generate_device_csr_p256()
        token = make_enrollment_token("wrong-fingerprint-ZZZ")
        mock_identity.authorize.return_value = {"success": True, "status": "authorized", "dispositivo_id": TEST_DEVICE_ID, "usuario_id": 1}
        
        resp = client.post("/cert/enroll", json={"csr_pem": csr_pem}, headers={"enrollment-token": token})
        assert resp.status_code == 400
        assert "fingerprint" in resp.json()["detail"].lower() or "concuerda" in resp.json()["detail"].lower()

    @patch("app.services.enroll_service.IdentityServiceClient")
    def test_enroll_identity_rejects(self, mock_identity):
        csr_pem, _, fp = generate_device_csr_p256()
        token = make_enrollment_token(fp)
        mock_identity.authorize.return_value = {"success": False, "status_code": 403, "detail": "Dispositivo revocado"}
        
        resp = client.post("/cert/enroll", json={"csr_pem": csr_pem}, headers={"enrollment-token": token})
        assert resp.status_code == 403

    @patch("app.services.enroll_service.IdentityServiceClient")
    def test_enroll_orphaned_fail(self, mock_identity):
        csr_pem, _, fp = generate_device_csr_p256()
        token = make_enrollment_token(fp)
        mock_identity.authorize.return_value = {"success": True, "status": "authorized", "dispositivo_id": TEST_DEVICE_ID, "usuario_id": 1}
        mock_identity.complete.return_value = {"success": False, "status_code": 500, "detail": "Timeout"}
        
        resp = client.post("/cert/enroll", json={"csr_pem": csr_pem}, headers={"enrollment-token": token})
        assert resp.status_code == 500
        
        db = TestingSessionLocal()
        orphan = db.query(IssuedCertificate).filter(IssuedCertificate.status == 'ORPHANED_FAIL').first()
        assert orphan is not None
        assert orphan.certificate_pem.startswith("-----BEGIN CERTIFICATE-----")
        db.close()

    @patch("app.services.enroll_service.IdentityServiceClient")
    def test_enroll_invalid_csr_format(self, mock_identity):
        token = make_enrollment_token("some-fp")
        mock_identity.authorize.return_value = {"success": True, "status": "authorized", "dispositivo_id": TEST_DEVICE_ID, "usuario_id": 1}
        
        resp = client.post("/cert/enroll", json={"csr_pem": "not-a-valid-csr"}, headers={"enrollment-token": token})
        assert resp.status_code == 400


# =====================
# B. CHALLENGE TESTS
# =====================
class TestChallengeEndpoint:
    
    def test_challenge_happy_path(self):
        token = make_access_token()
        resp = client.post("/cert/renew/challenge", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 201
        assert "nonce" in resp.json()

    @pytest.mark.xfail(reason="SQLite no soporta partial unique index (WHERE status='PENDING'). Requiere PostgreSQL real.", strict=False)
    def test_challenge_replaces_previous(self):
        token = make_access_token()
        resp1 = client.post("/cert/renew/challenge", headers={"Authorization": f"Bearer {token}"})
        assert resp1.status_code == 201
        nonce1 = resp1.json()["nonce"]
        
        resp2 = client.post("/cert/renew/challenge", headers={"Authorization": f"Bearer {token}"})
        assert resp2.status_code == 201
        nonce2 = resp2.json()["nonce"]
        
        assert nonce1 != nonce2
        
        db = TestingSessionLocal()
        expired = db.query(CertChallenge).filter(CertChallenge.nonce == nonce1).first()
        assert expired.status == "EXPIRED"
        pending = db.query(CertChallenge).filter(CertChallenge.nonce == nonce2).first()
        assert pending.status == "PENDING"
        db.close()

    def test_challenge_invalid_token(self):
        resp = client.post("/cert/renew/challenge", headers={"Authorization": "Bearer garbage"})
        assert resp.status_code == 401

    def test_challenge_wrong_kind(self):
        _, _, fp = generate_device_csr_p256()
        enrollment_tok = make_enrollment_token(fp)
        resp = client.post("/cert/renew/challenge", headers={"Authorization": f"Bearer {enrollment_tok}"})
        assert resp.status_code == 401


# =====================
# C. RECOVERY TESTS
# =====================
class TestRecoveryEndpoint:
    
    def test_recovery_no_cert(self):
        token = make_access_token()
        resp = client.get("/cert/current", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 404

    @patch("app.services.enroll_service.IdentityServiceClient")
    def test_recovery_after_enroll(self, mock_identity):
        csr_pem, _, fp = generate_device_csr_p256()
        enroll_token = make_enrollment_token(fp)
        mock_identity.authorize.return_value = {"success": True, "status": "authorized", "dispositivo_id": TEST_DEVICE_ID, "usuario_id": 1}
        mock_identity.complete.return_value = {"success": True, "status": "completed", "certificado_id": str(uuid.uuid4())}
        
        enroll_resp = client.post("/cert/enroll", json={"csr_pem": csr_pem}, headers={"enrollment-token": enroll_token})
        assert enroll_resp.status_code == 200
        
        access_token = make_access_token()
        recovery_resp = client.get("/cert/current", headers={"Authorization": f"Bearer {access_token}"})
        assert recovery_resp.status_code == 200
        assert recovery_resp.json()["certificate_pem"].startswith("-----BEGIN CERTIFICATE-----")


# =====================
# D. REVOKE TESTS
# =====================
class TestRevokeEndpoint:
    
    def test_revoke_no_api_key(self):
        resp = client.post("/internal/cert/revoke", json={"device_id": TEST_DEVICE_ID, "reason": "test"})
        assert resp.status_code == 401

    def test_revoke_wrong_api_key(self):
        resp = client.post("/internal/cert/revoke", json={"device_id": TEST_DEVICE_ID, "reason": "test"}, headers={"X-Bolmi-Internal-Key": "wrong"})
        assert resp.status_code == 403

    def test_revoke_no_active_certs(self):
        resp = client.post("/internal/cert/revoke", json={"device_id": TEST_DEVICE_ID, "reason": "test"}, headers={"X-Bolmi-Internal-Key": "test-s2s-key"})
        assert resp.status_code == 200
        assert resp.json()["revoked_count"] == 0

    @patch("app.services.enroll_service.IdentityServiceClient")
    def test_revoke_after_enroll(self, mock_identity):
        csr_pem, _, fp = generate_device_csr_p256()
        enroll_token = make_enrollment_token(fp)
        mock_identity.authorize.return_value = {"success": True, "status": "authorized", "dispositivo_id": TEST_DEVICE_ID, "usuario_id": 1}
        mock_identity.complete.return_value = {"success": True, "status": "completed", "certificado_id": str(uuid.uuid4())}
        
        client.post("/cert/enroll", json={"csr_pem": csr_pem}, headers={"enrollment-token": enroll_token})
        
        revoke_resp = client.post("/internal/cert/revoke", json={"device_id": TEST_DEVICE_ID, "reason": "Banned"}, headers={"X-Bolmi-Internal-Key": "test-s2s-key"})
        assert revoke_resp.status_code == 200
        assert revoke_resp.json()["revoked_count"] == 1
        
        access_token = make_access_token()
        recovery_resp = client.get("/cert/current", headers={"Authorization": f"Bearer {access_token}"})
        assert recovery_resp.status_code == 404


# =====================
# E. RENEWAL E2E TEST (Fix F)
# =====================
class TestRenewalE2E:
    """Test end-to-end del flujo completo: enroll → challenge → sign → renew.
    Usa firma criptográfica ECDSA P-256 real contra el canonical payload."""

    @patch("app.services.enroll_service.IdentityServiceClient")
    @patch("app.services.renew_service.IdentityServiceClient")
    def test_full_renewal_flow_p256(self, mock_renew_identity, mock_enroll_identity):
        # Step 1: Enroll con CSR P-256
        csr_pem_1, device_key_1, fp_1 = generate_device_csr_p256()
        enroll_token = make_enrollment_token(fp_1)

        mock_enroll_identity.authorize.return_value = {
            "success": True, "status": "authorized",
            "dispositivo_id": TEST_DEVICE_ID, "usuario_id": 1
        }
        mock_enroll_identity.complete.return_value = {
            "success": True, "status": "completed",
            "certificado_id": str(uuid.uuid4())
        }

        enroll_resp = client.post(
            "/cert/enroll", json={"csr_pem": csr_pem_1},
            headers={"enrollment-token": enroll_token}
        )
        assert enroll_resp.status_code == 200, f"Enroll failed: {enroll_resp.json()}"
        old_serial = enroll_resp.json()["serial_number"]

        # Step 2: Pedir challenge
        access_token = make_access_token()
        challenge_resp = client.post(
            "/cert/renew/challenge",
            headers={"Authorization": f"Bearer {access_token}"}
        )
        assert challenge_resp.status_code == 201
        nonce = challenge_resp.json()["nonce"]

        # Step 3: Generar NUEVO CSR con NUEVA key P-256
        new_device_key = ec.generate_private_key(ec.SECP256R1())
        new_csr = x509.CertificateSigningRequestBuilder().subject_name(
            x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "device-renewed")])
        ).sign(new_device_key, hashes.SHA256())
        new_csr_pem = new_csr.public_bytes(serialization.Encoding.PEM).decode()

        # Step 4: Construir canonical string y firmar con la KEY ANTERIOR (proof of possession)
        # El backend y el cliente real hashean el CSR en formato PEM, no DER.
        digest = hashes.Hash(hashes.SHA256())
        digest.update(new_csr_pem.encode('utf-8'))
        new_csr_sha256_hex = digest.finalize().hex()

        canonical_string = f"{TEST_DEVICE_ID}|{new_csr_sha256_hex}|{nonce}"
        canonical_bytes = canonical_string.encode('utf-8')

        # Prehash SHA-256 (mismo proceso que el servidor)
        digest_pre = hashes.Hash(hashes.SHA256())
        digest_pre.update(canonical_bytes)
        prehash_digest = digest_pre.finalize()

        # Firma ECDSA con Prehashed SHA-256 usando la key ANTERIOR del dispositivo
        from cryptography.hazmat.primitives.asymmetric import utils as crypto_utils
        signature = device_key_1.sign(
            prehash_digest,
            ec.ECDSA(crypto_utils.Prehashed(hashes.SHA256()))
        )
        signature_b64 = base64.b64encode(signature).decode()

        # Step 5: POST /cert/renew con la firma real
        mock_renew_identity.notify_renewal.return_value = {
            "success": True, "correlation_id": f"renew-corr-{uuid.uuid4()}"
        }

        renew_resp = client.post(
            "/cert/renew",
            json={"new_csr_pem": new_csr_pem},
            headers={
                "Authorization": f"Bearer {access_token}",
                "X-Device-Signature": signature_b64
            }
        )
        assert renew_resp.status_code == 200, f"Renew failed: {renew_resp.json()}"
        renew_data = renew_resp.json()
        assert renew_data["certificate_pem"].startswith("-----BEGIN CERTIFICATE-----")
        assert renew_data["serial_number"] != old_serial  # Nuevo cert != antiguo

        # Step 6: Verificar que el cert anterior fue REVOCADO como Superseded
        db = TestingSessionLocal()
        old_cert = db.query(IssuedCertificate).filter(
            IssuedCertificate.serial_number == old_serial
        ).first()
        assert old_cert.status == 'REVOKED'
        assert old_cert.revocation_reason == 'Superseded'

        # El nuevo cert es ACTIVE
        new_cert = db.query(IssuedCertificate).filter(
            IssuedCertificate.serial_number == renew_data["serial_number"]
        ).first()
        assert new_cert.status == 'ACTIVE'
        db.close()

        # Step 7: Recovery devuelve el NUEVO cert
        recovery_resp = client.get(
            "/cert/current",
            headers={"Authorization": f"Bearer {access_token}"}
        )
        assert recovery_resp.status_code == 200
        assert recovery_resp.json()["serial_number"] == renew_data["serial_number"]
