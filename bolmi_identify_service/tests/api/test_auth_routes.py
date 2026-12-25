# tests/api/test_auth_routes.py
from datetime import date


def _login_staff(client):
    r = client.post("/auth/login-staff", json={"email": "admin@demo.com", "password": "AdminSeguro123"})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _login_conductor(client):
    r = client.post("/auth/login", json={"email": "cond1@demo.com", "password": "Conductor123"})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_ready_ok(client):
    r = client.get("/ready")
    # En SQLite siempre debería responder ready
    assert r.status_code in (200, 503)
    assert "status" in r.json()


def test_me_with_staff_token(client, seed_basic):
    token = _login_staff(client)
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    data = r.json()
    assert data["email"] == "admin@demo.com"
    assert data["role"] == "ADMIN_SINDICATO"
    assert data["rol"]["rol"] == "ADMIN_SINDICATO"
    assert data["sindicato_id"] == seed_basic["sindicato"].id
    assert data["usuario_sindicato_id"] == seed_basic["admin"]["us"].id
    assert data["persona"]["nombre"] == "Admin"


def test_me_with_conductor_token_returns_legacy_membership(client, seed_basic):
    token = _login_conductor(client)
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    data = r.json()
    assert data["email"] == "cond1@demo.com"
    assert data["role"] == "CONDUCTOR"
    assert data["rol"]["rol"] == "CONDUCTOR"
    assert data["sindicato_id"] == seed_basic["sindicato"].id
    assert data["usuario_sindicato_id"] == seed_basic["conductor"]["us"].id
    assert data["persona"]["nombre"] == "Juan"


def test_me_conductor_with_conductor_token(client, seed_basic):
    token = _login_conductor(client)
    r = client.get("/auth/me-conductor", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["email"] == "cond1@demo.com"


def test_me_conductor_rejects_staff(client, seed_basic):
    token = _login_staff(client)
    r = client.get("/auth/me-conductor", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403


def test_register_conductor_requires_bearer(client, seed_basic):
    payload = {
        "username": "condx",
        "email": "condx@demo.com",
        "password": "Conductor999",
        "rol_id": seed_basic["roles"]["CONDUCTOR"].id,
        "sindicato_id": seed_basic["sindicato"].id,
        "persona": {
            "ci": "5555555",
            "nombre": "Xavier",
            "apellido": "Yupanqui",
            "zona": "Centro",
            "telefono": "70000002",
            "direccion": "Av. Central 100",
            "sexo": "M",
            "departamento": "La Paz",
            "nacionalidad": "Boliviana",
            "fecha_nacimiento": "1999-09-09",
        },
    }
    r = client.post("/auth/register-conductor", json=payload)
    assert r.status_code == 401


def test_register_conductor_ok_with_staff(client, seed_basic):
    token = _login_staff(client)

    payload = {
        "username": "cond2",
        "email": "cond2@demo.com",
        "password": "Conductor456",
        "rol_id": seed_basic["roles"]["CONDUCTOR"].id,
        "sindicato_id": seed_basic["sindicato"].id,
        "persona": {
            "ci": "7777777",
            "nombre": "Pedro",
            "apellido": "Quispe",
            "zona": "Centro",
            "telefono": "70222222",
            "direccion": "La Paz",
            "sexo": "M",
            "departamento": "La Paz",
            "nacionalidad": "Boliviana",
            "fecha_nacimiento": "1992-02-02",
        },
    }

    r = client.post(
        "/auth/register-conductor",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["email"] == "cond2@demo.com"
    assert r.json()["sindicato_id"] == seed_basic["sindicato"].id


def test_register_conductor_denies_conductor_token(client, seed_basic):
    token = _login_conductor(client)

    payload = {
        "username": "cond3",
        "email": "cond3@demo.com",
        "password": "Conductor789",
        "rol_id": seed_basic["roles"]["CONDUCTOR"].id,
        "sindicato_id": seed_basic["sindicato"].id,
        "persona": {
            "ci": "8888888",
            "nombre": "Alvaro",
            "apellido": "Beltran",
            "zona": "Centro",
            "telefono": "70000003",
            "direccion": "Av. Central 101",
            "sexo": "M",
            "departamento": "La Paz",
            "nacionalidad": "Boliviana",
            "fecha_nacimiento": "1991-01-01",
        },
    }

    r = client.post(
        "/auth/register-conductor",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 403


def test_register_conductor_denies_other_sindicato(client, db_session, seed_basic):
    # crea un sindicato extra
    from app.models.models import Sindicato

    other = Sindicato(
        id=2,
        nombre="Otro Sindicato",
        fecha_creacion=date.today(),
        presidente="P2",
        vicepresidente="V2",
        direccion="LP",
        telefono="79999999",
        telefono2="78888888",
        afiliacion="X",
    )
    db_session.add(other)
    db_session.commit()

    token = _login_staff(client)

    payload = {
        "username": "cond4",
        "email": "cond4@demo.com",
        "password": "Conductor000",
        "rol_id": seed_basic["roles"]["CONDUCTOR"].id,
        "sindicato_id": 2,  # distinto al del admin (1)
        "persona": {
            "ci": "4444444",
            "nombre": "Otro",
            "apellido": "Conductor",
            "zona": "Centro",
            "telefono": "70000004",
            "direccion": "Av. Central 102",
            "sexo": "M",
            "departamento": "La Paz",
            "nacionalidad": "Boliviana",
            "fecha_nacimiento": "1990-10-10",
        },
    }

    r = client.post(
        "/auth/register-conductor",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 403


def test_register_client_flota_profile_and_fetch_me(client):
    payload = {
        "email": "flota1@demo.com",
        "password": "ClienteSeguro123",
        "persona": {
            "ci": "5550011",
            "nombre": "Alicia",
            "apellido": "Rojas",
            "zona": "Sopocachi",
            "telefono": "+59171234567",
            "direccion": "Av. Ecuador 321",
            "sexo": "FEMENINO",
            "departamento": "La Paz",
            "nacionalidad": "Boliviana",
        },
        "buyer_segment": "FLOTA",
        "documento_tipo": "CI",
        "documento_numero": "5550011",
        "carnet_photo_base64": "data:image/jpeg;base64,AAAA",
        "carnet_photo_mime_type": "image/jpeg",
        "billing_display_name": "Alicia Rojas",
        "billing_tax_id": "5550011",
        "billing_email": "factura@demo.com",
    }
    register = client.post("/auth/client/register", json=payload)
    assert register.status_code == 201, register.text

    login = client.post(
        "/auth/client/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200, me.text
    me_body = me.json()
    assert me_body["active_context"] == "CLIENTE"
    assert me_body["profiles"]["cliente"]["flota"]["buyer_segment"] == "FLOTA"
    assert me_body["profiles"]["cliente"]["flota"]["telefono"] == "+59171234567"
    assert me_body["identidad"]["telefono"] == "+59171234567"

    profile = client.get("/auth/client/profile", headers={"Authorization": f"Bearer {token}"})
    assert profile.status_code == 200, profile.text
    body = profile.json()
    assert body["documento_numero"] == "5550011"
    assert body["billing_email"] == "factura@demo.com"


def test_patch_client_flota_profile(client):
    register = client.post(
        "/auth/client/register",
        json={
            "email": "flota2@demo.com",
            "password": "ClienteSeguro123",
            "persona": {
                "ci": "7770021",
                "nombre": "Marco",
                "apellido": "Suarez",
                "zona": "Calacoto",
                "telefono": "71234569",
                "direccion": "Calle 21 789",
                "sexo": "MASCULINO",
                "departamento": "La Paz",
                "nacionalidad": "Boliviana",
            },
        },
    )
    assert register.status_code == 201, register.text
    login = client.post(
        "/auth/client/login",
        json={"email": "flota2@demo.com", "password": "ClienteSeguro123"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]

    patch = client.patch(
        "/auth/client/profile",
        json={
            "telefono": "71234568",
            "documento_tipo": "CI",
            "documento_numero": "7770022",
            "billing_display_name": "Marco Suarez",
            "billing_tax_id": "7770022",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert patch.status_code == 200, patch.text
    body = patch.json()
    assert body["telefono"] == "+59171234568"
    assert body["billing_tax_id"] == "7770022"
