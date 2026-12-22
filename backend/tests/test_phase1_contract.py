import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.core.config import get_settings
from app.db.seed import seed_admin, seed_demo_match
from app.db.session import dispose_engine, get_session_factory
from app.main import app
from app.models.user import User


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    factory = get_session_factory()
    async with factory() as session, session.begin():
        await seed_admin(session)
        await seed_demo_match(session)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    await dispose_engine()


async def _cleanup_user(email: str) -> None:
    factory = get_session_factory()
    async with factory() as session, session.begin():
        await session.execute(delete(User).where(User.email == email.lower()))


async def test_signup_forces_fan_role_and_blocks_duplicate(client: AsyncClient) -> None:
    email = f"fan-{uuid.uuid4().hex[:8]}@example.com"
    try:
        resp = await client.post(
            "/api/auth/signup",
            json={
                "email": email.upper(),
                "password": "strongpassword123",
                "name": "Test Fan",
                "role": "admin",  # must be ignored
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert isinstance(data["token"], str) and len(data["token"]) > 20
        assert data["user"]["email"] == email
        assert data["user"]["name"] == "Test Fan"
        assert data["user"]["role"] == "fan"

        dup = await client.post(
            "/api/auth/signup",
            json={"email": email, "password": "strongpassword123", "name": "Dup Fan"},
        )
        assert dup.status_code == 409
        assert "detail" in dup.json()
    finally:
        await _cleanup_user(email)


async def test_login_success_and_invalid_credentials(client: AsyncClient) -> None:
    email = f"login-{uuid.uuid4().hex[:8]}@example.com"
    try:
        signup = await client.post(
            "/api/auth/signup",
            json={"email": email, "password": "correcthorsebattery", "name": "Login Fan"},
        )
        assert signup.status_code == 201

        ok = await client.post(
            "/api/auth/login",
            json={"email": email, "password": "correcthorsebattery"},
        )
        assert ok.status_code == 200
        assert ok.json()["user"]["email"] == email
        assert ok.json()["user"]["role"] == "fan"

        bad = await client.post(
            "/api/auth/login",
            json={"email": email, "password": "wrongpassword"},
        )
        assert bad.status_code == 401
        assert "detail" in bad.json()

        missing = await client.post(
            "/api/auth/login",
            json={"email": f"missing-{uuid.uuid4().hex[:8]}@example.com", "password": "x"},
        )
        assert missing.status_code == 401
    finally:
        await _cleanup_user(email)


async def test_matches_list_and_snapshot(client: AsyncClient) -> None:
    list_resp = await client.get("/api/matches")
    assert list_resp.status_code == 200
    matches = list_resp.json()["matches"]
    assert any(m["id"] == "demo" for m in matches)

    detail_resp = await client.get("/api/matches/demo")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["id"] == "demo"
    assert {"runs", "wickets", "overs", "runRate"} <= detail["score"].keys()
    assert detail["score"]["runs"] >= 0
    assert detail["score"]["wickets"] >= 0
    assert isinstance(detail["score"]["overs"], str)
    assert isinstance(detail["score"]["runRate"], int | float)
    assert detail["striker"] is not None
    assert detail["nonStriker"] is not None
    assert detail["bowler"] is not None

    missing_resp = await client.get("/api/matches/does-not-exist")
    assert missing_resp.status_code == 404


async def test_simulate_requires_admin_role(client: AsyncClient) -> None:
    # No token -> 401
    unauth = await client.post("/api/matches/demo/simulate", json={"action": "step"})
    assert unauth.status_code == 401

    # Fan token -> 403
    email = f"simfan-{uuid.uuid4().hex[:8]}@example.com"
    try:
        fan_signup = await client.post(
            "/api/auth/signup",
            json={"email": email, "password": "strongpassword123", "name": "Sim Fan"},
        )
        fan_token = fan_signup.json()["token"]
        forbidden = await client.post(
            "/api/matches/demo/simulate",
            json={"action": "pause"},
            headers={"Authorization": f"Bearer {fan_token}"},
        )
        assert forbidden.status_code == 403
        assert "detail" in forbidden.json()
    finally:
        await _cleanup_user(email)

    # Admin token -> 200
    settings = get_settings()
    admin_login = await client.post(
        "/api/auth/login",
        json={"email": settings.admin_email, "password": settings.admin_password},
    )
    assert admin_login.status_code == 200
    assert admin_login.json()["user"]["role"] == "admin"
    admin_token = admin_login.json()["token"]

    pause_resp = await client.post(
        "/api/matches/demo/simulate",
        json={"action": "pause"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert pause_resp.status_code == 200
    assert pause_resp.json()["paused"] is True

    start_resp = await client.post(
        "/api/matches/demo/simulate",
        json={"action": "start"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert start_resp.status_code == 200
    assert start_resp.json()["paused"] is False
