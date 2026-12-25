from datetime import datetime, timedelta
from unittest.mock import MagicMock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.models.models import CredencialDispositivo, Dispositivo, EnrollmentRequest

# Dependiendo de tu estructurador, asume app.main existe.
# Fallback a importar el router
from app.routes.auth import get_db, router

app = FastAPI()
app.include_router(router)

# === MOCK SETUP === #
mock_db = MagicMock()
def override_get_db():
    try:
        yield mock_db
    finally:
        pass

app.dependency_overrides[get_db] = override_get_db

_generated_private_key = Ed25519PrivateKey.generate()
DUMMY_PRIVATE_KEY = _generated_private_key.private_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PrivateFormat.PKCS8,
    encryption_algorithm=serialization.NoEncryption(),
).decode("utf-8")
DUMMY_PUBLIC_KEY = _generated_private_key.public_key().public_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PublicFormat.SubjectPublicKeyInfo,
).decode("utf-8")

settings.jwt_private_key_pem = DUMMY_PRIVATE_KEY
settings.jwt_public_key_pem = DUMMY_PUBLIC_KEY
settings.jwt_algorithm = "EdDSA"
settings.internal_api_key = "super_secreto_local"

client = TestClient(app)

def make_dummy_enroll_token(estado="PENDIENTE", jti="dummy-jti"):
    payload = {
        "kind": "enrollment",
        "jti": jti,
        "device_id": "dummy-uuid",
        "public_key_fingerprint": "abc-123",
        "exp": datetime.utcnow() + timedelta(hours=1)
    }
    return jwt.encode(payload, settings.jwt_private_key_pem, algorithm=settings.jwt_algorithm, headers={"kid": "mock-kit"})


def test_internal_verify_key_rejected():
    token = make_dummy_enroll_token()
    # Peticion SIN Header de Internal API
    response = client.post("/auth/internal/auth/enrollment/authorize", headers={"enrollment-token": token}, json={"public_key_fingerprint": "abc-123"})
    assert response.status_code == 403 or response.status_code == 422 # Depende de la validacion pydantic header
    
    # Peticion CON Clave erronea
    response = client.post(
        "/auth/internal/auth/enrollment/authorize", 
        headers={"enrollment-token": token, "x-bolmi-internal-key": "fake_key"}, 
        json={"public_key_fingerprint": "abc-123"}
    )
    assert response.status_code == 403

def test_authorize_enrollment_idempotency():
    token = make_dummy_enroll_token(jti="jti-idemp-1")
    
    # Configurar Mocks de DB encadenados
    mock_req = MagicMock(spec=EnrollmentRequest)
    mock_req.estado = "PENDIENTE"
    mock_req.expires_at = datetime.utcnow() + timedelta(hours=1)
    mock_req.dispositivo_id = "device-1"
    mock_req.credencial_dispositivo_id = "cred-1"
    
    mock_disp = MagicMock(spec=Dispositivo)
    mock_disp.estado = "ACTIVO"
    mock_cred = MagicMock(spec=CredencialDispositivo)
    mock_cred.estado = "ACTIVA"

    mock_query = mock_db.query.return_value
    mock_query.filter.return_value.with_for_update.return_value.first.return_value = mock_req
    mock_query.filter.return_value.first.side_effect = [mock_disp, mock_cred] # Para device y cred queries

    # Primera Llamada
    res1 = client.post(
        "/auth/internal/auth/enrollment/authorize",
        headers={"enrollment-token": token, "x-bolmi-internal-key": settings.internal_api_key},
        json={"public_key_fingerprint": "abc-123"}
    )
    assert res1.status_code == 200
    assert res1.json()["status"] == "authorized"

    # Emulamos Idempotencia: DB ya fue salvada a AUTORIZADO
    mock_req.estado = "AUTORIZADO"
    mock_query.filter.return_value.with_for_update.return_value.first.return_value = mock_req

    # Segunda llamada idempotente
    res2 = client.post(
        "/auth/internal/auth/enrollment/authorize",
        headers={"enrollment-token": token, "x-bolmi-internal-key": settings.internal_api_key},
        json={"public_key_fingerprint": "abc-123"}
    )
    assert res2.status_code == 200
    assert res2.json()["status"] == "already_authorized"

def test_complete_enrollment_fingerprint_mismatch():
    token = make_dummy_enroll_token()
    
    # Setup req "AUTORIZADA" esperando "abc-123"
    mock_req = MagicMock(spec=EnrollmentRequest)
    mock_req.estado = "AUTORIZADO"
    mock_req.public_key_fingerprint_expected = "abc-123"
    
    mock_query = mock_db.query.return_value
    mock_query.filter.return_value.with_for_update.return_value.first.return_value = mock_req
    
    # Mandar S2S Complete falso (con otra llave, como interceptor maliocioso)
    bad_payload = {
        "serial_number": "sr-11",
        "thumbprint": "xx",
        "public_key_fingerprint": "llave_intrusa_rota_999",
        "subject_dn": "CN=fake",
        "issuer_dn": "CN=bolpki",
        "signature_algorithm": "sha256",
        "not_before": "2026-01-01T00:00:00Z",
        "not_after": "2027-01-01T00:00:00Z",
        "certificate_pem": "MOCKPEM"
    }

    res = client.post(
        "/auth/internal/auth/enrollment/complete",
        headers={"enrollment-token": token, "x-bolmi-internal-key": settings.internal_api_key},
        json=bad_payload
    )
    
    # Assert Validacion prometida Fase 3
    assert res.status_code == 400
    assert "no coincide con el pre-autorizado" in res.json()["detail"]

def test_complete_enrollment_idempotency_duplicate():
    token = make_dummy_enroll_token()
    
    mock_req = MagicMock(spec=EnrollmentRequest)
    # Su estado ya es consumido por transaccion previa:
    mock_req.estado = "CONSUMIDO"
    mock_req.certificado_dispositivo_id = "uuid-cert-existente"
    
    mock_query = mock_db.query.return_value
    mock_query.filter.return_value.with_for_update.return_value.first.return_value = mock_req
    
    payload = {
        "serial_number": "sr-11", "thumbprint": "xx", "public_key_fingerprint": "abc-123",
        "subject_dn": "CN=fake", "issuer_dn": "CN=CA", "signature_algorithm": "sha",
        "not_before": "2026-01-01T00:00:00Z", "not_after": "2027-01-01T00:00:00Z", "certificate_pem": "MOCKPEM"
    }

    res = client.post(
        "/auth/internal/auth/enrollment/complete",
        headers={"enrollment-token": token, "x-bolmi-internal-key": settings.internal_api_key},
        json=payload
    )
    
    assert res.status_code == 200
    assert res.json()["status"] == "already_completed"
    assert res.json()["certificado_id"] == "uuid-cert-existente"

def test_complete_enrollment_integrity_error_catch():
    """Valida que una condición de carrera que evada la memoria reviente forzosamente controlada por try/except"""
    token = make_dummy_enroll_token()
    
    mock_req = MagicMock(spec=EnrollmentRequest)
    mock_req.estado = "AUTORIZADO"
    mock_req.public_key_fingerprint_expected = "abc-123"
    
    mock_query = mock_db.query.return_value
    mock_query.filter.return_value.with_for_update.return_value.first.return_value = mock_req
    
    # Forzar el throw del motor SQLALchemy a IntegrityError en el .commit()
    mock_db.commit.side_effect = IntegrityError(None, None, Exception("mock partial index crash"))
    
    payload = {
        "serial_number": "sr-11", "thumbprint": "xx", "public_key_fingerprint": "abc-123",
        "subject_dn": "CN=fake", "issuer_dn": "CN=CA", "signature_algorithm": "sha",
        "not_before": "2026-01-01T00:00:00Z", "not_after": "2027-01-01T00:00:00Z", "certificate_pem": "PEM"
    }
    
    res = client.post(
        "/auth/internal/auth/enrollment/complete",
        headers={"enrollment-token": token, "x-bolmi-internal-key": settings.internal_api_key},
        json=payload
    )
    
    assert res.status_code == 409
    assert "Conflicto de integridad" in res.json()["detail"]

