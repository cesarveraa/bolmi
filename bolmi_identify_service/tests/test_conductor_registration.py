def test_register_conductor_account_creates_pending_login(client):
    payload = {
        "email": "nuevo.conductor@example.com",
        "password": "Conductor123",
        "persona": {
            "ci": "76543210",
            "nombre": "Luis",
            "apellido": "Mamani",
            "zona": "Villa Fatima",
            "telefono": "71234567",
            "direccion": "Av. Siempre Viva 123",
            "sexo": "MASCULINO",
            "departamento": "La Paz",
            "nacionalidad": "Boliviana",
        },
    }

    register_response = client.post("/auth/conductor/register", json=payload)

    assert register_response.status_code == 201
    registered = register_response.json()
    assert registered["email"] == payload["email"]
    assert registered["estado"] == "PENDIENTE"

    login_response = client.post(
        "/auth/conductor/login",
        json={"email": payload["email"], "password": payload["password"]},
    )

    assert login_response.status_code == 200
    token = login_response.json()["access_token"]

    me_response = client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert me_response.status_code == 200
    conductor_profile = me_response.json()["profiles"]["conductor"]
    assert conductor_profile["estado_habilitacion"] == "PENDIENTE"
    assert conductor_profile["operativo_habilitado"] is False
