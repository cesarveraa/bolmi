"""Tests for bolmi_commons.auth internal S2S authentication modules."""
from __future__ import annotations


# ─── internal_client ─────────────────────────────────────────────────────────

def test_client_import():
    from bolmi_commons.auth.internal_client import get_oidc_token, make_s2s_headers  # noqa: F401


def test_get_oidc_token_returns_none_off_gcp():
    """Off GCP the metadata server is unreachable; should return None gracefully."""
    from bolmi_commons.auth import internal_client

    # Clear cache so we actually hit the (unreachable) metadata server
    internal_client._token_cache.clear()
    result = internal_client.get_oidc_token("https://example.com", timeout=0.1)
    assert result is None


def test_make_s2s_headers_both_mode_no_oidc(monkeypatch):
    """In 'both' mode with no OIDC token, only API key header is sent."""
    from bolmi_commons.auth import internal_client

    internal_client._token_cache.clear()
    monkeypatch.setenv("INTERNAL_AUTH_MODE", "both")

    headers = make_s2s_headers_helper(
        audience="https://example.com",
        apikey="testkey",
        timeout=0.1,
    )
    assert headers["X-Bolmi-Internal-Key"] == "testkey"
    assert "Authorization" not in headers


def make_s2s_headers_helper(audience, apikey, timeout=0.1):
    """Wrapper that overrides token fetch timeout."""
    import bolmi_commons.auth.internal_client as mod

    orig = mod.get_oidc_token

    def patched(aud, tout=timeout):
        return orig(aud, timeout)

    mod.get_oidc_token = patched
    try:
        from bolmi_commons.auth.internal_client import make_s2s_headers
        return make_s2s_headers(audience=audience, apikey=apikey)
    finally:
        mod.get_oidc_token = orig


def test_make_s2s_headers_apikey_only(monkeypatch):
    """In 'apikey-only' mode no OIDC call is made."""
    monkeypatch.setenv("INTERNAL_AUTH_MODE", "apikey-only")
    from bolmi_commons.auth.internal_client import make_s2s_headers

    headers = make_s2s_headers(audience="https://example.com", apikey="k1")
    assert headers["X-Bolmi-Internal-Key"] == "k1"
    assert "Authorization" not in headers


def test_make_s2s_headers_extra(monkeypatch):
    """Extra headers are merged."""
    monkeypatch.setenv("INTERNAL_AUTH_MODE", "apikey-only")
    from bolmi_commons.auth.internal_client import make_s2s_headers

    headers = make_s2s_headers(
        audience="https://a.run.app",
        apikey="k",
        extra={"enrollment-token": "tok123"},
    )
    assert headers["enrollment-token"] == "tok123"


def test_make_s2s_headers_always_has_content_type(monkeypatch):
    monkeypatch.setenv("INTERNAL_AUTH_MODE", "apikey-only")
    from bolmi_commons.auth.internal_client import make_s2s_headers

    headers = make_s2s_headers(audience="https://a.run.app")
    assert headers["Content-Type"] == "application/json"


# ─── internal_server ─────────────────────────────────────────────────────────

def test_server_import():
    from bolmi_commons.auth.internal_server import make_internal_auth_dependency  # noqa: F401


import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.setenv("INTERNAL_AUTH_MODE", "apikey-only")
    monkeypatch.setenv("BOLMI_INTERNAL_API_KEY", "correctkey")
    monkeypatch.delenv("INTERNAL_ALLOWED_SERVICE_ACCOUNTS", raising=False)
    monkeypatch.delenv("SERVICE_URL", raising=False)
    yield


def _make_app() -> TestClient:
    """Build a minimal FastAPI app with the internal auth dependency.

    Auth config (mode, expected key) is read from env vars at call time,
    so monkeypatch.setenv() in each test controls the behaviour.
    """
    from bolmi_commons.auth.internal_server import make_internal_auth_dependency
    from fastapi import Depends

    app = FastAPI()
    # No expected_apikey arg — dependency reads BOLMI_INTERNAL_API_KEY from env.
    verify = make_internal_auth_dependency()

    @app.get("/protected")
    async def protected(ok: bool = Depends(verify)):
        return {"ok": ok}

    return TestClient(app, raise_server_exceptions=True)


def test_apikey_only_correct_key():
    # _clean_env sets INTERNAL_AUTH_MODE=apikey-only and BOLMI_INTERNAL_API_KEY=correctkey
    client = _make_app()
    resp = client.get("/protected", headers={"X-Bolmi-Internal-Key": "correctkey"})
    assert resp.status_code == 200


def test_apikey_only_wrong_key():
    # Wrong key is a credential attempt → 403 Forbidden (not 401)
    client = _make_app()
    resp = client.get("/protected", headers={"X-Bolmi-Internal-Key": "wrongkey"})
    assert resp.status_code == 403


def test_apikey_only_no_key():
    # No credentials at all → 401 Unauthorized
    client = _make_app()
    resp = client.get("/protected")
    assert resp.status_code == 401


def test_both_mode_apikey_accepted(monkeypatch):
    monkeypatch.setenv("INTERNAL_AUTH_MODE", "both")
    client = _make_app()
    resp = client.get("/protected", headers={"X-Bolmi-Internal-Key": "correctkey"})
    assert resp.status_code == 200


def test_both_mode_no_creds_rejected(monkeypatch):
    monkeypatch.setenv("INTERNAL_AUTH_MODE", "both")
    client = _make_app()
    resp = client.get("/protected")
    assert resp.status_code == 401


def test_oidc_only_no_bearer_rejected(monkeypatch):
    monkeypatch.setenv("INTERNAL_AUTH_MODE", "oidc-only")
    client = _make_app()
    # Sending an API key in oidc-only mode is a credential attempt → 403
    resp = client.get("/protected", headers={"X-Bolmi-Internal-Key": "k"})
    assert resp.status_code == 403


def test_oidc_only_no_credentials(monkeypatch):
    monkeypatch.setenv("INTERNAL_AUTH_MODE", "oidc-only")
    client = _make_app()
    # No credentials at all → 401
    resp = client.get("/protected")
    assert resp.status_code == 401
