
def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_admin_can_create_and_link_permiso(client, token_admin):
    body = {"nombre": "SOAT", "descripcion": "Seguro", "estado": "ACTIVO"}
    r = client.post("/api/v1/permisos", json=body, headers=auth_header(token_admin))
    assert r.status_code == 201
    perm = r.json()

    r2 = client.post(f"/api/v1/vehiculos/1/permisos/{perm['id']}", headers=auth_header(token_admin))
    assert r2.status_code == 204

    r3 = client.get("/api/v1/vehiculos/1/permisos", headers=auth_header(token_admin))
    assert r3.status_code == 200
    items = r3.json()
    assert any(p["nombre"] == "SOAT" for p in items)


def test_conductor_cannot_write_permiso(client, token_conductor):
    body = {"nombre": "INSPECCION"}
    r = client.post("/api/v1/permisos", json=body, headers=auth_header(token_conductor))
    assert r.status_code == 403
