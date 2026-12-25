from tests.utils import make_token


def auth_header(token: str):
    return {"Authorization": f"Bearer {token}"}


def test_admin_esquinas_and_recorrido(client, settings):
    token_admin = make_token(settings, role_id=2)

    # Create esquina
    e = client.post(
        "/api/v1/esquinas",
        json={"direccion": "Calle 1", "nombre": "Esq 1", "latitud": -16.5, "longitud": -68.15},
        headers=auth_header(token_admin),
    )
    assert e.status_code == 201
    esquina_id = e.json()["id"]

    # Create ruta
    r = client.post(
        "/api/v1/rutas",
        json={"nombre": "Ruta 2", "inicio_direccion": "A", "final_direccion": "B"},
        headers=auth_header(token_admin),
    )
    assert r.status_code == 201
    ruta_id = r.json()["id"]

    # Add recorrido item
    rec = client.post(
        f"/api/v1/rutas/{ruta_id}/recorrido",
        json={"orden": 1, "direccion": "Paso 1", "esquinas_id": esquina_id},
        headers=auth_header(token_admin),
    )
    assert rec.status_code == 201

    # List recorrido
    rec_list = client.get(f"/api/v1/rutas/{ruta_id}/recorrido", headers=auth_header(token_admin))
    assert rec_list.status_code == 200
    assert len(rec_list.json()) == 1
