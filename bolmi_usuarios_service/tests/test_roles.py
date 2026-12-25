from __future__ import annotations


def test_list_roles(client):
    r = client.get("/api/v1/roles")
    assert r.status_code == 200
    roles = r.json()
    assert any(x["rol"] == "CONDUCTOR" for x in roles)


def test_create_update_delete_role(client):
    r = client.post("/api/v1/roles", json={"rol": "AUX", "descripcion": "Auxiliar"})
    assert r.status_code == 201, r.text
    role_id = r.json()["id"]

    r2 = client.put(f"/api/v1/roles/{role_id}", json={"descripcion": "Aux updated"})
    assert r2.status_code == 200
    assert r2.json()["descripcion"] == "Aux updated"

    r3 = client.delete(f"/api/v1/roles/{role_id}")
    assert r3.status_code == 204
