from pathlib import Path
import time

import pytest
from fastapi import HTTPException
from jose import jwt

from bolmi_commons.security import decode_jwt_token
import app.core.security as security


REPO_ROOT = Path(__file__).resolve().parents[2]
JWT_PRIVATE_KEY = (REPO_ROOT / "jwt_private.pem").read_text(encoding="utf-8")
JWT_PUBLIC_KEY = (REPO_ROOT / "jwt_public.pem").read_text(encoding="utf-8").strip()
JWT_PUBLIC_KEY_ESCAPED = JWT_PUBLIC_KEY.replace("\n", "\\n")
JWT_PUBLIC_KEY_INLINE = JWT_PUBLIC_KEY.replace("\n", "")


def _make_rs256_token() -> str:
    now = int(time.time())
    payload = {
        "sub": "1",
        "username": "admin1",
        "email": "admin@demo.com",
        "current_role_id": 2,
        "current_sindicato_id": 1,
        "usuario_sindicato_id": 1,
        "typ": "CONDUCTOR",
        "iat": now,
        "exp": now + 3600,
    }
    return jwt.encode(payload, JWT_PRIVATE_KEY, algorithm="RS256")


@pytest.mark.parametrize(
    "raw_public_key",
    [
        JWT_PUBLIC_KEY,
        JWT_PUBLIC_KEY_ESCAPED,
        JWT_PUBLIC_KEY_INLINE,
        f"\"{JWT_PUBLIC_KEY_ESCAPED}\"",
    ],
)
def test_normalize_public_key_pem_supports_real_multiline_escaped_and_inline_variants(raw_public_key):
    token = _make_rs256_token()
    normalized = security.normalize_public_key_pem(raw_public_key)

    decoded = jwt.decode(token, normalized, algorithms=["RS256"])

    assert decoded["sub"] == "1"
    assert decoded["email"] == "admin@demo.com"


def test_decode_token_returns_controlled_500_for_malformed_public_key():
    token = _make_rs256_token()
    with pytest.raises(HTTPException) as exc_info:
        decode_jwt_token(token, jwt_public_key_pem="not-a-valid-pem", jwt_secret_key=None, allow_legacy_hs256=False)
    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == "JWT verifier invalid/malformed"
