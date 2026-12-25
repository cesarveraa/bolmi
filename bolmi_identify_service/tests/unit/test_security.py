# tests/unit/test_security.py
import pytest
from fastapi import HTTPException

from app.core.security import (
    create_access_token,
    decode_token,
    get_current_user,
    get_password_hash,
    require_roles,
    verify_password,
)
from app.models.models import Rol


def test_password_hash_and_verify():
    h = get_password_hash("abc123")
    assert h != "abc123"
    assert verify_password("abc123", h) is True
    assert verify_password("wrong", h) is False


def test_jwt_encode_decode_roundtrip():
    token = create_access_token({"sub": "1", "foo": "bar"})
    payload = decode_token(token)
    assert payload["sub"] == "1"
    assert payload["foo"] == "bar"


def test_get_current_user_ok(db_session, seed_basic):
    from app.services.auth_service import AuthService

    u = seed_basic["admin"]["user"]
    us = seed_basic["admin"]["us"]
    token = AuthService.create_token_for_user(u, us).access_token

    user, link = get_current_user(db=db_session, token=token)
    assert user.id == u.id
    assert link.id == us.id


def test_get_current_user_invalid_token(db_session):
    with pytest.raises(HTTPException) as e:
        get_current_user(db=db_session, token="not-a-jwt")
    assert e.value.status_code == 401


def test_require_roles_allows_admin(db_session, seed_basic):
    user = seed_basic["admin"]["user"]
    us = seed_basic["admin"]["us"]

    dep = require_roles(["ADMIN_SINDICATO", "PRESIDENTE"])
    u2, us2 = dep(db=db_session, current=(user, us))
    assert u2.id == user.id
    assert us2.id == us.id


def test_require_roles_denies_conductor(db_session, seed_basic):
    user = seed_basic["conductor"]["user"]
    us = seed_basic["conductor"]["us"]

    dep = require_roles(["ADMIN_SINDICATO", "PRESIDENTE"])
    with pytest.raises(HTTPException) as e:
        dep(db=db_session, current=(user, us))
    assert e.value.status_code == 403


def test_require_roles_denies_inactive_role(db_session, seed_basic):
    # Apaga rol del admin y debe 403
    admin_us = seed_basic["admin"]["us"]
    rol = db_session.query(Rol).filter(Rol.id == admin_us.rol_id).first()
    rol.estado = "INACTIVO"
    db_session.commit()

    dep = require_roles(["ADMIN_SINDICATO"])
    with pytest.raises(HTTPException) as e:
        dep(db=db_session, current=(seed_basic["admin"]["user"], admin_us))
    assert e.value.status_code == 403
