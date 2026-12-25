from __future__ import annotations


def test_create_conductor_and_list(client):
    payload = {
        "username": "driver1",
        "email": "driver1@demo.com",
        "password": "Secret123",
        "persona": {
            "ci": "1234567",
            "nombre": "Juan",
            "apellido": "Perez",
            "telefono": "77777777",
            "direccion": "Av. Central 123",
            "zona": "Centro",
            "sexo": "MASCULINO",
            "departamento": "La Paz",
            "nacionalidad": "Boliviana",
        },
    }

    r = client.post("/api/v1/users/conductores", json=payload)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["username"] == "driver1"
    assert body["persona"]["ci"] == "1234567"

    r2 = client.get("/api/v1/users")
    assert r2.status_code == 200
    lst = r2.json()
    assert any(u["email"] == "driver1@demo.com" for u in lst)


def test_me_profile(client):
    r = client.get("/api/v1/users/me")
    assert r.status_code == 200
    body = r.json()
    assert body["email"] == "admin@demo.com"
    assert len(body.get("memberships", [])) >= 1
