# tests/unit/test_auth_service.py
import pytest
from fastapi import HTTPException

from app.core.security import decode_token, verify_password
from app.schemas.auth import (
    ClientFleetProfilePatchRequest,
    LoginRequest,
    PersonaCreate,
    RegisterClientRequest,
    RegisterConductorRequest,
)
from app.services.auth_service import AuthService


def test_register_conductor_ok(db_session, seed_basic):
    rol_conductor = seed_basic["roles"]["CONDUCTOR"]
    sindicato = seed_basic["sindicato"]

    req = RegisterConductorRequest(
        username="cond2",
        email="cond2@demo.com",
        password="Conductor456",
        rol_id=rol_conductor.id,
        sindicato_id=sindicato.id,
        persona=PersonaCreate(
            ci="7777777",
            nombre="Pedro",
            apellido="Quispe",
            zona="Centro",
            telefono="70222222",
            direccion="La Paz",
            sexo="M",
            departamento="La Paz",
            nacionalidad="Boliviana",
            fecha_nacimiento="1992-02-02",
        ),
    )

    user, us = AuthService.register_conductor(db_session, req)

    assert user.id is not None
    assert user.email == "cond2@demo.com"
    assert us.tipo == "CONDUCTOR"
    assert us.rol_id == rol_conductor.id
    assert us.sindicato_id == sindicato.id
    assert verify_password("Conductor456", user.password_hash)


def test_register_conductor_fails_duplicate_email(db_session, seed_basic):
    rol_conductor = seed_basic["roles"]["CONDUCTOR"]
    sindicato = seed_basic["sindicato"]

    req = RegisterConductorRequest(
        username="newuser",
        email="cond1@demo.com",  # ya existe
        password="Test1234",
        rol_id=rol_conductor.id,
        sindicato_id=sindicato.id,
        persona=PersonaCreate(
            ci="8888888",
            nombre="Alvaro",
            apellido="Beltran",
            zona="Zona Sur",
            telefono="70000005",
            direccion="Av. Principal 123",
            sexo="M",
            departamento="La Paz",
            nacionalidad="Boliviana",
            fecha_nacimiento="2000-01-01",
        ),
    )

    with pytest.raises(HTTPException) as e:
        AuthService.register_conductor(db_session, req)
    assert e.value.status_code == 400
    assert "email" in e.value.detail.lower()


def test_authenticate_conductor_ok(db_session, seed_basic):
    creds = LoginRequest(email="cond1@demo.com", password="Conductor123")
    user, us = AuthService.authenticate_conductor(db_session, creds)

    assert user.email == "cond1@demo.com"
    assert us.tipo == "CONDUCTOR"


def test_authenticate_conductor_wrong_password(db_session, seed_basic):
    creds = LoginRequest(email="cond1@demo.com", password="WrongPass1")  # >=8
    with pytest.raises(HTTPException) as e:
        AuthService.authenticate_conductor(db_session, creds)
    assert e.value.status_code == 401


def test_authenticate_staff_ok(db_session, seed_basic):
    creds = LoginRequest(email="admin@demo.com", password="AdminSeguro123")
    user, us = AuthService.authenticate_staff(db_session, creds, allowed_roles=["ADMIN_SINDICATO", "PRESIDENTE"])

    assert user.email == "admin@demo.com"
    assert us.tipo == "ADMIN"


def test_authenticate_staff_rejects_conductor(db_session, seed_basic):
    creds = LoginRequest(email="cond1@demo.com", password="Conductor123")
    with pytest.raises(HTTPException) as e:
        AuthService.authenticate_staff(db_session, creds, allowed_roles=["ADMIN_SINDICATO", "PRESIDENTE"])
    assert e.value.status_code in (403, 401)  # según data/rol


def test_create_token_for_user_contains_claims(db_session, seed_basic):
    admin_user = seed_basic["admin"]["user"]
    admin_us = seed_basic["admin"]["us"]

    token = AuthService.create_token_for_user(admin_user, admin_us)
    assert token.access_token

    payload = decode_token(token.access_token)
    assert payload["sub"] == str(admin_user.id)
    assert payload["typ"] == admin_us.tipo
    assert payload["rid"] == int(admin_us.rol_id)
    assert payload["sid"] == int(admin_us.sindicato_id)
    assert payload["usid"] == int(admin_us.id)
    assert "jti" in payload


def test_register_client_creates_flota_profile(db_session):
    req = RegisterClientRequest(
        email="cliente.flota@demo.com",
        password="ClienteSeguro123",
        persona={
            "ci": "9898989",
            "nombre": "Nadia",
            "apellido": "Mamani",
            "zona": "Sopocachi",
            "telefono": "+59179999999",
            "direccion": "Av. Ecuador 123",
            "sexo": "FEMENINO",
            "departamento": "La Paz",
            "nacionalidad": "Boliviana",
        },
        buyer_segment="FLOTA",
        documento_tipo="CI",
        documento_numero="9898989",
        carnet_photo_base64="data:image/jpeg;base64,AAAA",
        carnet_photo_mime_type="image/jpeg",
        billing_display_name="Nadia Mamani",
        billing_tax_id="9898989",
        billing_email="factura@demo.com",
    )

    user = AuthService.register_client(db_session, req)
    assert user.email == "cliente.flota@demo.com"
    assert user.perfil_pasajero.telefono_normalizado == "+59179999999"
    assert user.perfil_pasajero_flota is not None
    assert user.perfil_pasajero_flota.documento_numero == "9898989"
    assert user.perfil_pasajero_flota.carnet_photo_mime_type == "image/jpeg"


def test_update_client_flota_profile(db_session):
    user = AuthService.register_client(
        db_session,
        RegisterClientRequest(
            email="cliente.patch@demo.com",
            password="ClienteSeguro123",
            persona={
                "ci": "9191919",
                "nombre": "Julia",
                "apellido": "Perez",
                "zona": "Miraflores",
                "telefono": "70112234",
                "direccion": "Calle Comercio 456",
                "sexo": "FEMENINO",
                "departamento": "La Paz",
                "nacionalidad": "Boliviana",
            },
        ),
    )

    updated = AuthService.update_client_fleet_profile(
        db_session,
        user,
        ClientFleetProfilePatchRequest(
            telefono="70112233",
            documento_tipo="CI",
            documento_numero="123123",
            billing_tax_id="123123",
        ),
    )
    assert updated.telefono_contacto == "+59170112233"
    assert updated.documento_numero == "123123"
