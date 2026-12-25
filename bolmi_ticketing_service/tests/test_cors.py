from __future__ import annotations


def test_cors_preflight_allows_terminal_web_origin(client):
    response = client.options(
        "/api/v1/history/orders",
        headers={
            "Origin": "https://terminal.example.com",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )

    assert response.status_code == 200, response.text
    assert response.headers["access-control-allow-origin"] == "https://terminal.example.com"
    allow_headers = response.headers.get("access-control-allow-headers", "").lower()
    assert "authorization" in allow_headers
    assert "content-type" in allow_headers


def test_cors_headers_are_present_on_unauthorized_response(client):
    response = client.get(
        "/api/v1/history/orders",
        headers={
            "Origin": "https://terminal.example.com",
        },
    )

    assert response.status_code == 401, response.text
    assert response.headers["access-control-allow-origin"] == "https://terminal.example.com"
