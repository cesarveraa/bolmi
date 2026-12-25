from __future__ import annotations


def test_terminal_catalog_crud_bootstrap(client, admin_terminal_token):
    headers = {"Authorization": f"Bearer {admin_terminal_token}"}

    terminal_res = client.post(
        "/api/v1/terminales",
        headers=headers,
        json={
            "nombre": "Terminal Central La Paz",
            "codigo": "TLPZ",
            "ciudad": "La Paz",
            "direccion": "Av. Terminal 100",
            "telefono": "2200000",
            "estado": "ACTIVO",
        },
    )
    assert terminal_res.status_code == 201, terminal_res.text
    terminal = terminal_res.json()
    assert terminal["codigo"] == "TLPZ"

    empresa_res = client.post(
        "/api/v1/empresas",
        headers=headers,
        json={
            "nombre": "Trans Norte",
            "codigo": "TNORTE",
            "nit": "1234567011",
            "telefono": "77700001",
            "estado": "ACTIVO",
        },
    )
    assert empresa_res.status_code == 201, empresa_res.text
    empresa = empresa_res.json()
    assert empresa["codigo"] == "TNORTE"

    taquilla_res = client.post(
        "/api/v1/taquillas",
        headers=headers,
        json={
            "terminal_id": terminal["id"],
            "codigo": "TK-01",
            "nombre": "Taquilla 1",
            "tipo": "VENTA",
            "ble_node_code": "TM-10-01",
            "estado": "ACTIVO",
        },
    )
    assert taquilla_res.status_code == 201, taquilla_res.text
    taquilla = taquilla_res.json()
    assert taquilla["terminal_id"] == terminal["id"]

    terminal_list_res = client.get("/api/v1/terminales", headers=headers)
    assert terminal_list_res.status_code == 200, terminal_list_res.text
    assert terminal_list_res.json()["meta"]["total"] == 1

    empresa_list_res = client.get("/api/v1/empresas", headers=headers)
    assert empresa_list_res.status_code == 200, empresa_list_res.text
    assert empresa_list_res.json()["meta"]["total"] == 1

    taquilla_list_res = client.get(
        f"/api/v1/taquillas?terminal_id={terminal['id']}",
        headers=headers,
    )
    assert taquilla_list_res.status_code == 200, taquilla_list_res.text
    taquilla_list = taquilla_list_res.json()
    assert taquilla_list["meta"]["total"] == 1
    assert taquilla_list["items"][0]["id"] == taquilla["id"]

    terminal_detail_res = client.get(f"/api/v1/terminales/{terminal['id']}", headers=headers)
    assert terminal_detail_res.status_code == 200, terminal_detail_res.text
    assert terminal_detail_res.json()["nombre"] == "Terminal Central La Paz"

    taquilla_detail_res = client.get(f"/api/v1/taquillas/{taquilla['id']}", headers=headers)
    assert taquilla_detail_res.status_code == 200, taquilla_detail_res.text
    assert taquilla_detail_res.json()["codigo"] == "TK-01"
