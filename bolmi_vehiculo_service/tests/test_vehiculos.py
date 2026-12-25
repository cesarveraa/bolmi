
def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_requires_token(client):
    r = client.get("/api/v1/vehiculos")
    assert r.status_code == 401


def test_conductor_can_list_own(client, token_conductor):
    r = client.get("/api/v1/vehiculos/me", headers=auth_header(token_conductor))
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list)
    assert len(data) == 1
    assert data[0]["matricula"] == "ABC-123"


def test_conductor_cannot_list_all(client, token_conductor):
    r = client.get("/api/v1/vehiculos", headers=auth_header(token_conductor))
    assert r.status_code == 403


def test_admin_can_list_all(client, token_admin):
    r = client.get("/api/v1/vehiculos", headers=auth_header(token_admin))
    assert r.status_code == 200
    assert len(r.json()) == 1


def test_admin_can_create_vehicle(client, token_admin):
    body = {
        "matricula": "XYZ-999",
        "departamento": "La Paz",
        "kilometraje": 500,
        "usuario_sindicato_id": 100,
        "especificaciones": {"marca": "Nissan", "modelo": "Urvan", "anio": "2018", "tipo_combustible": "Gas"},
    }
    r = client.post("/api/v1/vehiculos", json=body, headers=auth_header(token_admin))
    assert r.status_code == 201
    out = r.json()
    assert out["matricula"] == "XYZ-999"


def test_admin_can_soft_delete(client, token_admin):
    r = client.delete("/api/v1/vehiculos/1", headers=auth_header(token_admin))
    assert r.status_code == 204
    r2 = client.get("/api/v1/vehiculos/1", headers=auth_header(token_admin))
    assert r2.status_code == 200
    assert r2.json()["estado"] == "INACTIVO"
