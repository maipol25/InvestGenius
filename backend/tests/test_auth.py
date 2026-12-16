from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.db.database import dispose_db, init_db
from app.main import create_app


@pytest_asyncio.fixture
async def auth_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_auth.db"
    monkeypatch.setenv("AUTH_USERNAME", "super_owner")
    monkeypatch.setenv("AUTH_PASSWORD", "SuperSecret!2026")
    monkeypatch.setenv("AUTH_SECRET_KEY", "unit-test-signing-key-1234567890")
    get_settings.cache_clear()

    await init_db(f"sqlite+aiosqlite:///{db_file}")
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    await dispose_db()
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_auth_gate_blocks_unauthenticated_and_allows_super_login(auth_client: AsyncClient) -> None:
    # Public health & auth status remain accessible
    health = await auth_client.get("/api/health")
    assert health.status_code == 200

    status_before = await auth_client.get("/api/auth/status")
    assert status_before.status_code == 200
    assert status_before.json()["auth_required"] is True
    assert status_before.json()["authenticated"] is False

    # Protected routes return 401 before login
    blocked = await auth_client.get("/api/strategies")
    assert blocked.status_code == 401

    blocked_portfolio = await auth_client.get("/api/portfolio/private")
    assert blocked_portfolio.status_code == 401

    # Wrong password rejected
    bad_login = await auth_client.post(
        "/api/auth/login",
        json={"username": "super_owner", "password": "wrong-password"},
    )
    assert bad_login.status_code == 401

    # Correct super account succeeds & sets HttpOnly session cookie
    ok_login = await auth_client.post(
        "/api/auth/login",
        json={"username": "super_owner", "password": "SuperSecret!2026"},
    )
    assert ok_login.status_code == 200
    assert ok_login.json()["authenticated"] is True
    assert ok_login.json()["role"] == "superuser"

    # Now protected routes succeed
    status_after = await auth_client.get("/api/auth/status")
    assert status_after.status_code == 200
    assert status_after.json()["authenticated"] is True
    assert status_after.json()["username"] == "super_owner"

    strategies = await auth_client.get("/api/strategies")
    assert strategies.status_code == 200
    assert len(strategies.json()) >= 1

    # Logout clears session
    logout_res = await auth_client.post("/api/auth/logout")
    assert logout_res.status_code == 200
    blocked_again = await auth_client.get("/api/strategies")
    assert blocked_again.status_code == 401
