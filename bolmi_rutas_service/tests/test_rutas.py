from tests.utils import make_token


def auth_header(token: str):
    return {"Authorization": f"Bearer {token}"}


def test_requires_token(client):
    r = client.get("/api/v1/rutas")
    assert r.status_code == 401


def test_list_rutas_ok(client, settings):
    token = make_token(settings, role_id=1)  # conductor can read
    r = client.get("/api/v1/rutas", headers=auth_header(token))
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_admin_can_crud_ruta(client, settings):
    token_admin = make_token(settings, role_id=2)

    # Create
    payload = {
        "nombre": "Ruta 1",
        "distancia": "10km",
        "macrodistrito": "Centro",
        "distrito": "1",
        "inicio_direccion": "A",
        "final_direccion": "B",
    }
    r = client.post("/api/v1/rutas", json=payload, headers=auth_header(token_admin))
    assert r.status_code == 201
    ruta_id = r.json()["id"]

    # Update
    r = client.put(f"/api/v1/rutas/{ruta_id}", json={"distancia": "11km"}, headers=auth_header(token_admin))
    assert r.status_code == 200
    assert r.json()["distancia"] == "11km"

    # Soft delete
    r = client.delete(f"/api/v1/rutas/{ruta_id}", headers=auth_header(token_admin))
    assert r.status_code == 204


def test_driver_cannot_write(client, settings):
    token_driver = make_token(settings, role_id=1)

    r = client.post("/api/v1/rutas", json={"nombre": "X"}, headers=auth_header(token_driver))
    assert r.status_code == 403
