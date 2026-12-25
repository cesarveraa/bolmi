from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

def test_health_check():
    """Valida la instanciación de FastAPI"""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["service"] == "cert_service"

def test_internal_revoke_requires_api_key():
    """Valida que el Endpoint protegido rechace si no tiene X-Bolmi-Internal-Key"""
    response = client.post(
        "/internal/cert/revoke", 
        json={"device_id": "123e4567-e89b-12d3-a456-426614174000", "reason": "test"}
    )
    assert response.status_code == 422 # 422 because missing Header
    
    response2 = client.post(
        "/internal/cert/revoke", 
        json={"device_id": "123e4567-e89b-12d3-a456-426614174000", "reason": "test"},
        headers={"X-Bolmi-Internal-Key": "wrong-key"}
    )
    assert response2.status_code == 403

def test_renew_challenge_requires_bearer():
    """Valida el rechazo de Renew si el bearer no es proporcionado"""
    response = client.post("/cert/renew/challenge")
    assert response.status_code == 422
    
    response2 = client.post(
        "/cert/renew/challenge",
        headers={"Authorization": "Bearer not-a-jwt"}
    )
    assert response2.status_code == 401

def test_recovery_requires_bearer():
    """Valida el rechazo en recovery GET"""
    response = client.get(
        "/cert/current",
        headers={"Authorization": "Bearer not-a-jwt"}
    )
    assert response.status_code == 401
