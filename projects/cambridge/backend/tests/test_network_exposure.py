"""Network exposure: bind defaults, LAN CORS and the startup warning.

The app is meant to be usable from a phone on the same network, so the bind
address and the CORS policy are part of the contract. These tests pin both,
including the fact that a public origin is still refused.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.155"])
def test_non_loopback_hosts_are_flagged_as_exposed(host):
    assert Settings(host=host).is_network_exposed is True


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1"])
def test_loopback_hosts_are_not_exposed(host):
    assert Settings(host=host).is_network_exposed is False


def test_default_host_exposes_the_app_on_the_lan():
    """The documented default is 0.0.0.0, so `make backend` is reachable."""

    settings = Settings()
    assert settings.host == "0.0.0.0"
    assert settings.is_network_exposed is True


def test_health_reports_the_bind_address(client):
    body = client.get("/api/health").json()

    assert body["host"] == get_settings().host
    assert body["port"] == get_settings().port
    assert body["network_exposed"] is True


@pytest.mark.parametrize(
    "origin",
    [
        "http://192.168.1.155:5173",
        "http://10.0.0.5:5173",
        "http://172.16.4.20:5173",
        "http://100.69.255.38:5173",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
)
def test_private_origins_are_allowed(origin):
    with TestClient(app) as isolated:
        response = isolated.options(
            "/api/profiles",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


@pytest.mark.parametrize(
    "origin",
    [
        "https://evil.example.com",
        "http://8.8.8.8:5173",
        "http://172.32.0.1:5173",
        "http://192.169.1.1:5173",
    ],
)
def test_public_or_non_private_origins_are_refused(origin):
    with TestClient(app) as isolated:
        response = isolated.options(
            "/api/profiles",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
            },
        )
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_credentials_are_allowed_so_the_profile_cookie_is_sent():
    """The app relies on a HttpOnly cookie, so credentials must be allowed."""

    with TestClient(app) as isolated:
        response = isolated.options(
            "/api/profiles",
            headers={
                "Origin": "http://192.168.1.155:5173",
                "Access-Control-Request-Method": "POST",
            },
        )
    assert response.headers["access-control-allow-credentials"] == "true"


def test_cors_settings_can_be_pinned_to_one_origin():
    """An operator can still lock it down if they do not want LAN access."""

    settings = Settings(
        cors_origins="http://localhost:5173",
        cors_origin_regex=r"^http://localhost:5173$",
    )
    assert settings.cors_origin_list == ["http://localhost:5173"]
    assert settings.cors_origin_regex == r"^http://localhost:5173$"
