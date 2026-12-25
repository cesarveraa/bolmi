from __future__ import annotations

from sqlalchemy import insert

from app.core.db import Base


def test_internal_commerce_and_parking_catalog_crud(client, db_session, admin_terminal_token):
    headers = {"Authorization": f"Bearer {admin_terminal_token}"}
    db_session.execute(
        insert(Base.metadata.tables["terminal"]).values(
            id=10,
            nombre="Terminal Alcance Token",
            codigo="TERM-SCOPE-10",
            ciudad="Santa Cruz",
            direccion="Av. Scope 10",
            telefono="3330000",
            estado="ACTIVO",
        ),
    )
    db_session.commit()

    comercio_res = client.post(
        "/api/v1/comercios",
        headers=headers,
        json={
            "terminal_id": 10,
            "codigo": "KIOSK-LAB-01",
            "nombre": "Kiosco Laboratorio 01",
            "categoria": "KIOSCO",
            "settlement_mode": "SHARED",
            "cuenta_recaudacion_ref": "MERCHANT-ACC-01",
            "ble_node_code": "BLE-KIOSK-01",
            "estado": "ACTIVO",
            "metadata_json": '{"terminal_share_pct":0.25}',
        },
    )
    assert comercio_res.status_code == 201, comercio_res.text
    comercio = comercio_res.json()
    assert comercio["codigo"] == "KIOSK-LAB-01"

    catalog_res = client.post(
        f"/api/v1/comercios/{comercio['id']}/catalogo",
        headers=headers,
        json={
            "comercio_interno_id": comercio["id"],
            "codigo": "SNACK-LAB-01",
            "nombre": "Combo Laboratorio",
            "tipo_servicio": "PRODUCTO",
            "precio_bs": 12.5,
            "currency": "BOB",
            "estado": "ACTIVO",
            "metadata_json": '{"sku":"LAB-COMBO-01"}',
        },
    )
    assert catalog_res.status_code == 201, catalog_res.text
    catalog_item = catalog_res.json()
    assert catalog_item["codigo"] == "SNACK-LAB-01"

    tarifa_res = client.post(
        "/api/v1/parqueo/tarifas",
        headers=headers,
        json={
            "terminal_id": 10,
            "code": "PARK-LAB-01",
            "name": "Parqueo laboratorio",
            "tolerance_minutes": 10,
            "fraction_minutes": 30,
            "base_amount_bs": 5,
            "fraction_amount_bs": 2,
            "max_amount_bs": 18,
            "lost_ticket_amount_bs": 25,
            "currency": "BOB",
            "estado": "ACTIVO",
            "metadata_json": '{"vehicle_category":"AUTO"}',
        },
    )
    assert tarifa_res.status_code == 201, tarifa_res.text
    tarifa = tarifa_res.json()
    assert tarifa["code"] == "PARK-LAB-01"

    lane_res = client.post(
        "/api/v1/parqueo/carriles",
        headers=headers,
        json={
            "terminal_id": 10,
            "codigo": "LANE-LAB-OUT",
            "nombre": "Carril salida laboratorio",
            "lane_type": "EXIT",
            "camera_code": "CAM-OUT-01",
            "barrier_code": "BAR-OUT-01",
            "estado": "ACTIVO",
            "metadata_json": '{"camera_vendor":"lab"}',
        },
    )
    assert lane_res.status_code == 201, lane_res.text
    lane = lane_res.json()
    assert lane["codigo"] == "LANE-LAB-OUT"

    catalog_list_res = client.get(
        f"/api/v1/comercios/{comercio['id']}/catalogo",
        headers=headers,
    )
    assert catalog_list_res.status_code == 200, catalog_list_res.text
    assert catalog_list_res.json()["meta"]["total"] == 1

    parking_tarifa_list_res = client.get(
        "/api/v1/parqueo/tarifas?terminal_id=10",
        headers=headers,
    )
    assert parking_tarifa_list_res.status_code == 200, parking_tarifa_list_res.text
    assert parking_tarifa_list_res.json()["meta"]["total"] == 1

    update_comercio_res = client.patch(
        f"/api/v1/comercios/{comercio['id']}",
        headers=headers,
        json={
            "nombre": "Kiosco Laboratorio Principal",
            "settlement_mode": "DIRECT_MERCHANT",
        },
    )
    assert update_comercio_res.status_code == 200, update_comercio_res.text
    assert update_comercio_res.json()["settlement_mode"] == "DIRECT_MERCHANT"

    update_lane_res = client.patch(
        f"/api/v1/parqueo/carriles/{lane['id']}",
        headers=headers,
        json={
            "nombre": "Carril salida principal",
            "lane_type": "EXIT",
        },
    )
    assert update_lane_res.status_code == 200, update_lane_res.text
    assert update_lane_res.json()["nombre"] == "Carril salida principal"

    delete_catalog_res = client.delete(
        f"/api/v1/comercios/catalogo/{catalog_item['id']}",
        headers=headers,
    )
    assert delete_catalog_res.status_code == 200, delete_catalog_res.text
    assert delete_catalog_res.json()["estado"] == "INACTIVO"

    delete_tarifa_res = client.delete(
        f"/api/v1/parqueo/tarifas/{tarifa['id']}",
        headers=headers,
    )
    assert delete_tarifa_res.status_code == 200, delete_tarifa_res.text
    assert delete_tarifa_res.json()["estado"] == "INACTIVO"
