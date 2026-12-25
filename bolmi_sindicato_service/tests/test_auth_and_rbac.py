def _auth(token: str):
    return {"Authorization": f"Bearer {token}"}


def test_requires_token(client):
    r = client.get("/api/v1/sindicatos")
    assert r.status_code == 401


def test_list_my_sindicato_ok(client, token_conductor):
    r = client.get("/api/v1/sindicatos/me", headers=_auth(token_conductor))
    assert r.status_code == 200
    assert r.json()["id"] == 1


def test_non_superadmin_only_sees_own(client, token_conductor):
    r = client.get("/api/v1/sindicatos", headers=_auth(token_conductor))
    assert r.status_code == 200
    data = r.json()
    assert data["meta"]["total"] == 1
    assert data["items"][0]["id"] == 1


def test_superadmin_can_list_all(client, token_superadmin):
    r = client.get("/api/v1/sindicatos", headers=_auth(token_superadmin))
    assert r.status_code == 200
    data = r.json()
    assert data["meta"]["total"] == 2


def test_conductor_cannot_create(client, token_conductor):
    payload = {"nombre": "Nuevo", "telefono": "123"}
    r = client.post("/api/v1/sindicatos", json=payload, headers=_auth(token_conductor))
    assert r.status_code == 403


def test_admin_can_crud(client, token_admin):
    # create
    payload = {"nombre": "Nuevo Sindicato", "telefono": "123"}
    r = client.post("/api/v1/sindicatos", json=payload, headers=_auth(token_admin))
    assert r.status_code == 201
    sid = r.json()["id"]

    # get (admin scope enforces same sindicato unless superadmin; admin has sid=1, so new sindicato id != 1 => forbidden)
    r2 = client.get(f"/api/v1/sindicatos/{sid}", headers=_auth(token_admin))
    assert r2.status_code == 403

    # but can update own sindicato id=1
    r3 = client.patch("/api/v1/sindicatos/1", json={"telefono": "999"}, headers=_auth(token_admin))
    assert r3.status_code == 200
    assert r3.json()["telefono"] == "999"


def test_superadmin_can_manage_any(client, token_superadmin):
    payload = {"nombre": "Otro Sindicato"}
    r = client.post("/api/v1/sindicatos", json=payload, headers=_auth(token_superadmin))
    assert r.status_code == 201
    sid = r.json()["id"]

    r2 = client.get(f"/api/v1/sindicatos/{sid}", headers=_auth(token_superadmin))
    assert r2.status_code == 200

    r3 = client.delete(f"/api/v1/sindicatos/{sid}", headers=_auth(token_superadmin))
    assert r3.status_code == 204
