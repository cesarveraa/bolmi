def auth_header(token: str):
    return {"Authorization": f"Bearer {token}"}


def test_requires_token(client):
    r = client.get("/api/v1/viajes")
    assert r.status_code == 401


def test_conductor_can_start_and_list_own_viajes(client, tokens):
    payload = {"ruta_id": 1}
    r = client.post("/api/v1/viajes/start", json=payload, headers=auth_header(tokens["driver1"]))
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["usuario_sindicato_id"] == 1
    assert data["vehiculo_id"] == 1
    assert data["ruta_id"] == 1
    assert data["ruta_vivo_id"] is not None

    r2 = client.get("/api/v1/viajes/me", headers=auth_header(tokens["driver1"]))
    assert r2.status_code == 200
    assert len(r2.json()) >= 1


def test_admin_can_list_sindicato_viajes(client, tokens):
    r = client.post("/api/v1/viajes/start", json={"ruta_id": 1}, headers=auth_header(tokens["driver1"]))
    assert r.status_code == 201

    r2 = client.get("/api/v1/viajes", headers=auth_header(tokens["admin1"]))
    assert r2.status_code == 200
    assert any(v["usuario_sindicato_id"] == 1 for v in r2.json())


def test_admin_cannot_see_other_sindicato_viajes(client, tokens):
    r = client.post("/api/v1/viajes/start", json={"ruta_id": 2}, headers=auth_header(tokens["driver2"]))
    assert r.status_code == 201
    viaje_id = r.json()["id"]

    r2 = client.get(f"/api/v1/viajes/{viaje_id}", headers=auth_header(tokens["admin1"]))
    assert r2.status_code == 403


def test_finish_and_add_points(client, tokens):
    r = client.post("/api/v1/viajes/start", json={"ruta_id": 1}, headers=auth_header(tokens["driver1"]))
    assert r.status_code == 201
    viaje = r.json()

    puntos = {
        "puntos": [
            {"latitud": -16.5, "longitud": -68.1, "direccion": "A"},
            {"latitud": -16.51, "longitud": -68.11, "direccion": "B"},
        ]
    }
    rp = client.post(
        f"/api/v1/viajes/{viaje['id']}/puntos",
        json=puntos,
        headers=auth_header(tokens["driver1"]),
    )
    assert rp.status_code == 201, rp.text
    payload = rp.json()
    assert payload["insertados"] == 2
    assert payload["viaje_id"] == viaje["id"]

    rf = client.post(f"/api/v1/viajes/{viaje['id']}/finish", headers=auth_header(tokens["driver1"]))
    assert rf.status_code == 200, rf.text
    finished = rf.json()
    assert finished["hora_fin"] is not None


def test_driver_can_report_and_list_trip_incidents(client, tokens):
    r = client.post("/api/v1/viajes/start", json={"ruta_id": 1}, headers=auth_header(tokens["driver1"]))
    assert r.status_code == 201
    viaje = r.json()

    payload = {
        "tipo": "AVERIA_MECANICA",
        "subtipo": "GASOLINA_RECURRENTE",
        "detalle": "No hay gasolina y la falla es recurrente en la ruta.",
        "direccion": "Av. 6 de Marzo",
        "latitud": -16.52,
        "longitud": -68.16,
    }
    report = client.post(
        f"/api/v1/viajes/{viaje['id']}/incidencias",
        json=payload,
        headers=auth_header(tokens["driver1"]),
    )
    assert report.status_code == 201, report.text
    data = report.json()
    assert data["viaje_id"] == viaje["id"]
    assert data["tipo"] == "AVERIA_MECANICA"
    assert data["subtipo"] == "GASOLINA_RECURRENTE"
    assert data["estado"] == "REPORTADO"
    assert data["vehiculo_id"] == 1

    listed = client.get(
        f"/api/v1/viajes/{viaje['id']}/incidencias",
        headers=auth_header(tokens["driver1"]),
    )
    assert listed.status_code == 200, listed.text
    incidents = listed.json()
    assert len(incidents) == 1
    assert incidents[0]["id"] == data["id"]


def test_trip_incident_validates_averia_subtype(client, tokens):
    r = client.post("/api/v1/viajes/start", json={"ruta_id": 1}, headers=auth_header(tokens["driver1"]))
    assert r.status_code == 201
    viaje = r.json()

    invalid = client.post(
        f"/api/v1/viajes/{viaje['id']}/incidencias",
        json={"tipo": "AVERIA_MECANICA", "detalle": "Sin detalle de subtipo"},
        headers=auth_header(tokens["driver1"]),
    )
    assert invalid.status_code == 422


def test_soft_delete_by_admin(client, tokens):
    r = client.post("/api/v1/viajes/start", json={"ruta_id": 1}, headers=auth_header(tokens["driver1"]))
    assert r.status_code == 201
    viaje_id = r.json()["id"]

    d = client.delete(f"/api/v1/viajes/{viaje_id}", headers=auth_header(tokens["admin1"]))
    assert d.status_code == 204

    g = client.get(f"/api/v1/viajes/{viaje_id}", headers=auth_header(tokens["admin1"]))
    assert g.status_code == 200
    assert g.json()["estado"] == "INACTIVO"
