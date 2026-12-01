from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from app.core.auth import SESSION_COOKIE, issue_token, token_valid
from app.core.config import Settings, get_settings


def _settings(password: str | None = "s3cret") -> Settings:
    return Settings(app_password=SecretStr(password) if password is not None else None, environment="test")


def test_token_roundtrip_and_tampering() -> None:
    s = _settings()
    token, max_age = issue_token(s, now=1_000)
    assert max_age == 30 * 24 * 3600
    assert token_valid(s, token, now=1_001)
    assert not token_valid(s, token, now=1_000 + max_age + 1)  # expired
    exp, sig = token.split(".")
    assert not token_valid(s, f"{int(exp) + 1}.{sig}", now=1_001)  # forged expiry
    assert not token_valid(s, "garbage", now=1_001)
    assert not token_valid(_settings("other"), token, now=1_001)  # password rotated


def test_auth_disabled_without_password() -> None:
    assert not _settings(None).auth_enabled
    assert not _settings("").auth_enabled
    assert _settings().auth_enabled


@pytest.fixture
async def client(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AsyncClient]:
    monkeypatch.setenv("APP_PASSWORD", "s3cret")
    get_settings.cache_clear()
    from app.main import create_app

    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as c:
        yield c
    get_settings.cache_clear()


async def test_protected_routes_require_login(client: AsyncClient) -> None:
    assert (await client.get("/health")).status_code == 200
    r = await client.get("/openapi.json")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"
    assert (await client.get("/api/v1/auth/status")).json() == {"auth_required": True, "authenticated": False}

    bad = await client.post("/api/v1/auth/login", json={"password": "nope"})
    assert bad.status_code == 401
    assert SESSION_COOKIE not in client.cookies

    ok = await client.post("/api/v1/auth/login", json={"password": "s3cret"})
    assert ok.status_code == 200
    assert "httponly" in ok.headers["set-cookie"].lower()
    assert (await client.get("/openapi.json")).status_code == 200
    assert (await client.get("/api/v1/auth/status")).json()["authenticated"] is True

    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    client.cookies.clear()
    assert (await client.get("/openapi.json")).status_code == 401


async def test_preflight_is_not_blocked(client: AsyncClient) -> None:
    r = await client.options(
        "/api/v1/system/info",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"},
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-credentials"] == "true"
