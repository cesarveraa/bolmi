import concurrent.futures
import os
import uuid
from datetime import datetime, timedelta

import pytest
from jose import jwt

# Setup Env antes de importar app
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.models.models import (
    Base,
    CertificadoDispositivo,
    CredencialDispositivo,
    Dispositivo,
    EnrollmentRequest,
    Persona,
    Usuario,
)
from app.routes.auth import get_db, router

# Detección automática del dialecto usado
DB_URL = os.environ.get("DATABASE_URL", "sqlite:///:memory:").lower()
IS_SQLITE = "sqlite" in DB_URL
IS_POSTGRES = "postgres" in DB_URL

# Generar un par RSA real al aire para testing asimétrico (RS256)
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

mock_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
mock_public_key = mock_private_key.public_key()

settings.jwt_private_key_pem = mock_private_key.private_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PrivateFormat.PKCS8,
    encryption_algorithm=serialization.NoEncryption()
).decode("utf-8")

settings.jwt_public_key_pem = mock_public_key.public_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PublicFormat.SubjectPublicKeyInfo
).decode("utf-8")

settings.jwt_algorithm = "RS256"
settings.internal_api_key = "test_s2s_secret"

app = FastAPI()
app.include_router(router)

if IS_POSTGRES:
    # Dialecto postgres: sin StaticPool ni hacks de single-thread
    engine = create_engine(DB_URL)
else:
    # Dialecto sqlite fallback
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

Base.metadata.create_all(engine)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)

@pytest.fixture(autouse=True)
def clean_db():
    # Limpia la base de datos in-memory antes de cada test
    db = TestingSessionLocal()
    db.query(CertificadoDispositivo).delete()
    db.query(EnrollmentRequest).delete()
    db.query(CredencialDispositivo).delete()
    db.query(Dispositivo).delete()
    from app.models.models import Rol, Sindicato, UsuarioSindicato
    db.query(UsuarioSindicato).delete()
    db.query(Sindicato).delete()
    db.query(Rol).delete()
    db.query(Usuario).delete()
    db.query(Persona).delete()
    db.commit()
    db.close()

def seed_data():
    db = TestingSessionLocal()
    import datetime as dt
    persona = Persona(
        id=1, ci="999", nombre="A", apellido="B", zona="C", 
        telefono="77", direccion="D", sexo="M", departamento="LP", 
        nacionalidad="BO", fecha_nacimiento=dt.date(1990, 1, 1), estado="ACTIVO"
    )
    from app.models.models import Rol, Sindicato, UsuarioSindicato
    rol = Rol(id=1, rol="CONDUCTOR", descripcion="D", estado="ACTIVO")
    sindicato = Sindicato(id=1, nombre="S", fecha_creacion=dt.date(1990,1,1), presidente="P", vicepresidente="V", direccion="D", telefono="1", telefono2="2", afiliacion="A")
    user = Usuario(id=1, username="test", email="test@b.com", password_hash="hash", estado="ACTIVO", persona_id=1)
    us = UsuarioSindicato(id=1, tipo="CONDUCTOR", rol_id=1, sindicato_id=1, usuario_id=1)
    disp = Dispositivo(id=uuid.uuid4(), usuario_id=1, installation_id="inst-1", platform="android", estado="ACTIVO")
    cred = CredencialDispositivo(id=uuid.uuid4(), dispositivo_id=disp.id, public_key_fingerprint="fp-1", algoritmo="RSA", estado="ACTIVA")
    
    req_uuid = uuid.uuid4()
    req = EnrollmentRequest(
        id=req_uuid, 
        token_jti="jti-test", 
        nonce="nonce-1", 
        usuario_id=1, 
        dispositivo_id=disp.id, 
        credencial_dispositivo_id=cred.id,
        public_key_fingerprint_expected="fp-expected",
        estado="PENDIENTE",
        expires_at=datetime.utcnow() + timedelta(hours=1)
    )
    
    db.add_all([persona, rol, sindicato, user, us, disp, cred])
    db.commit()
    db.add(req)
    db.commit()
    
    db.refresh(disp)
    db.refresh(req)
    db.close()
    return disp.id, req.token_jti, req.id

def generate_jwt(jti: str, device_id: str):
    payload = {
        "kind": "enrollment",
        "jti": jti,
        "device_id": str(device_id),
        "public_key_fingerprint": "fp-expected",
        "exp": datetime.utcnow() + timedelta(hours=1)
    }
    return jwt.encode(payload, settings.jwt_private_key_pem, algorithm=settings.jwt_algorithm)

def generate_access_jwt(device_id: str):
    payload = {
        "sub": "1",
        "device_id": str(device_id),
        "exp": datetime.utcnow() + timedelta(hours=1)
    }
    return jwt.encode(payload, settings.jwt_private_key_pem, algorithm=settings.jwt_algorithm)


def test_internal_authorize_success_and_idempotency():
    """Prueba que el S2S Authorize muta la BD a AUTORIZADO y un reintento da 200 properly"""
    disp_id, jti, req_id = seed_data()
    token = generate_jwt(jti, str(disp_id))
    
    # Intento 1 (Éxito)
    res = client.post(
        "/auth/internal/auth/enrollment/authorize",
        headers={"enrollment-token": token, "x-bolmi-internal-key": settings.internal_api_key},
        json={"public_key_fingerprint": "fp-expected"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "authorized"
    
    # Intento 2 (Idempotencia en memoria SQLite real)
    res2 = client.post(
        "/auth/internal/auth/enrollment/authorize",
        headers={"enrollment-token": token, "x-bolmi-internal-key": settings.internal_api_key},
        json={"public_key_fingerprint": "fp-expected"}
    )
    assert res2.status_code == 200
    assert res2.json()["status"] == "already_authorized"

@pytest.mark.skipif(IS_SQLITE, reason="Emulación de hilo concurrente bloqueado por SQLite in-memory StaticPool. Requiere PostgreSQL real.")
def test_concurrent_authorize_handles_race_condition():
    """Simula condiciones de carrera directas en Phase 2 - Authorize"""
    disp_id, jti, req_id = seed_data()
    token = generate_jwt(jti, str(disp_id))
    
    def fire_req():
        return client.post(
            "/auth/internal/auth/enrollment/authorize",
            headers={"enrollment-token": token, "x-bolmi-internal-key": settings.internal_api_key},
            json={"public_key_fingerprint": "fp-expected"}
        )

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(fire_req) for _ in range(2)]
        for future in concurrent.futures.as_completed(futures):
            results.append(future.result())
            
    status_codes = [r.status_code for r in results]
    json_responses = [r.json() for r in results]
    
    success_count = sum(1 for j in json_responses if j.get("status") == "authorized")
    already_count = sum(1 for j in json_responses if j.get("status") == "already_authorized")
    
    assert success_count == 1, "Solo uno debió hacer commit de autorización"
    assert already_count == 1, "El concurrente debió ser rebotado/reconocido limpiamente"

def test_internal_complete_creates_cert_and_safeguards_retry():
    """Prueba que Complete genera el Certificado, anula la request a CONSUMIDO y resiste duplicados"""
    disp_id, jti, req_id = seed_data()
    # Cambiamos estado manual a AUTORIZADO para emular Fase 2 superada
    db = TestingSessionLocal()
    req = db.query(EnrollmentRequest).filter_by(id=req_id).first()
    req.estado = "AUTORIZADO"
    db.commit()
    db.close()

    token = generate_jwt(jti, str(disp_id))
    payload = {
        "serial_number": "sr-123",
        "thumbprint": "thumb-1",
        "public_key_fingerprint": "fp-expected",
        "subject_dn": "CN=Test",
        "issuer_dn": "CN=CA",
        "signature_algorithm": "SHA256",
        "not_before": "2026-01-01T00:00:00",
        "not_after": "2027-01-01T00:00:00",
        "certificate_pem": "CERT_PEM_DATA"
    }
    
    # Llama Phase 3
    res = client.post(
        "/auth/internal/auth/enrollment/complete",
        headers={"enrollment-token": token, "x-bolmi-internal-key": settings.internal_api_key},
        json=payload
    )
    assert res.status_code == 200
    assert res.json()["status"] == "completed"
    cert_id = res.json()["certificado_id"]
    
    # Prueba Idempotencia - Reintento
    res2 = client.post(
        "/auth/internal/auth/enrollment/complete",
        headers={"enrollment-token": token, "x-bolmi-internal-key": settings.internal_api_key},
        json=payload
    )
    assert res2.status_code == 200
    assert res2.json()["status"] == "already_completed"
    assert res2.json()["certificado_id"] == cert_id

def test_complete_blocks_claims_mismatch():
    """Asegura que un JWT con device_id trucado rebote contra la fila real"""
    disp_id, jti, req_id = seed_data()
    # Genera token con un device distinto al guardado
    token = generate_jwt(jti, str(uuid.uuid4())) 
    
    res = client.post(
        "/auth/internal/auth/enrollment/authorize",
        headers={"enrollment-token": token, "x-bolmi-internal-key": settings.internal_api_key},
        json={"public_key_fingerprint": "fp-expected"}
    )
    assert res.status_code == 400
    assert "device_id no concuerda" in res.json()["detail"]

def test_recovery_endpoint():
    """Verifica que el endpoint entregue el PEM validando Dispositivo ACTIVO"""
    disp_id, jti, req_id = seed_data()
    db = TestingSessionLocal()
    req = db.query(EnrollmentRequest).first()
    
    # Inyectamos Cert Activo
    cert = CertificadoDispositivo(
        id=uuid.uuid4(),
        dispositivo_id=disp_id,
        credencial_dispositivo_id=req.credencial_dispositivo_id,
        serial_number="213", thumbprint="x", public_key_fingerprint="fp",
        subject_dn="dn", issuer_dn="dn2", signature_algorithm="sa",
        not_before=datetime.utcnow(), not_after=datetime.utcnow() + timedelta(days=365),
        estado="ACTIVO", certificate_pem="RECOVERY_PEM"
    )
    db.add(cert)
    db.commit()
    db.close()
    
    # Simulamos el token ACCESS de la Sesion Activa regular del Device
    token = generate_access_jwt(str(disp_id))
    
    res = client.get(
        "/auth/device/certificate/current",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 200
    assert res.json()["certificate_pem"] == "RECOVERY_PEM"

def test_recovery_endpoint_rejects_enrollment_token():
    disp_id, jti, req_id = seed_data()
    # Usamos helper que devuelve explícitamente kind=enrollment
    token = generate_jwt("sess-jti", str(disp_id))
    
    res = client.get(
        "/auth/device/certificate/current",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 403
    assert "Un token de enrollment no puede usarse" in res.json()["detail"]


@pytest.mark.skipif(IS_SQLITE, reason="SQLite In-Memory arroja sqlite3.InterfaceError bajo concurrencia ThreadPool con TestClient. Se requiere PostgreSQL.")
def test_concurrent_complete_handles_race_condition():
    """
    Simula una condición de carrera real enviando 3 repeticiones del misno request 
    'complete' S2S concurrentemente en un ThreadPoolExecutor.
    En PostgreSQL con `with_for_update()`, uno ganará y los otros devolverán 
    200 'already_completed' o 409 'Conflict' dependiendo de la ventana temporal.
    """
    disp_id, jti, req_id = seed_data()
    # Fase 2 superada
    db = TestingSessionLocal()
    req = db.query(EnrollmentRequest).filter_by(id=req_id).first()
    req.estado = "AUTORIZADO"
    db.commit()
    db.close()

    token = generate_jwt(jti, str(disp_id))
    payload = {
        "serial_number": "sr-concurrent",
        "thumbprint": "thumb-concurrent",
        "public_key_fingerprint": "fp-expected",
        "subject_dn": "CN=Test",
        "issuer_dn": "CN=CA",
        "signature_algorithm": "SHA256",
        "not_before": "2026-01-01T00:00:00",
        "not_after": "2027-01-01T00:00:00",
        "certificate_pem": "CERT_PEM_DATA"
    }

    def fire_request():
        return client.post(
            "/auth/internal/auth/enrollment/complete",
            headers={"enrollment-token": token, "x-bolmi-internal-key": settings.internal_api_key},
            json=payload
        )

    results = []
    # Ejecutamos con hilos verdaderos que sí bloquearían Postgres
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(fire_request) for _ in range(3)]
        for future in concurrent.futures.as_completed(futures):
            results.append(future.result())

    # Validamos comportamientos post-carrera
    status_codes = [r.status_code for r in results]
    json_responses = [r.json() for r in results]
    
    creation_success_count = sum(1 for j in json_responses if j.get("status") == "completed")
    already_completed_count = sum(1 for j in json_responses if j.get("status") == "already_completed")
    conflict_count = sum(1 for r in status_codes if r == 409)

    # Aserciones HTTP rigurosas
    assert creation_success_count == 1, f"Race condition explotó o falló silencioso: se esperaban exactamente 1 creación física, hubo {creation_success_count}."
    assert (creation_success_count + already_completed_count + conflict_count) == 3, f"Respuesta HTTP inesperada en el bombardeo de hilos: {status_codes}"

    # Verificación estricta del estado de la Base de Datos post-concurrencia
    db_verify = TestingSessionLocal()
    final_req = db_verify.query(EnrollmentRequest).filter_by(id=req_id).first()
    certificados = db_verify.query(CertificadoDispositivo).filter_by(dispositivo_id=disp_id).all()
    db_verify.close()

    assert final_req.estado == "CONSUMIDO", f"La Request de enrolamiento debió quedar CONSUMIDA, quedó: {final_req.estado}"
    assert final_req.certificado_dispositivo_id is not None, "La Request consumida no guardó el UUID del Certificado emitido."
    assert len(certificados) == 1, f"Debe existir estructuralmente 1 y sólo 1 fila en 'certificado_dispositivo' para este dispositivo. Encontramos {len(certificados)}."
    
    # Verificaciones extra de integridad sugeridas
    cert_creado = certificados[0]
    assert cert_creado.estado == "ACTIVO", f"El certificado creado debe estar ACTIVO. Estado actual: {cert_creado.estado}"
    assert final_req.certificado_dispositivo_id == cert_creado.id, "El EnrollmentRequest no apunta al Certificado correcto."

