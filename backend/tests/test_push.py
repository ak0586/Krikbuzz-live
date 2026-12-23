import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.db.session import dispose_engine, get_session_factory
from app.main import app
from app.models.push_subscription import PushSubscription
from app.models.user import User


@pytest.fixture
async def push_client() -> AsyncIterator[tuple[AsyncClient, str]]:
    email = f"push-{uuid.uuid4().hex[:8]}@example.com"
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            signup = await ac.post(
                "/api/auth/signup",
                json={"email": email, "password": "strongpassword123", "name": "Push Fan"},
            )
            assert signup.status_code == 201
            yield ac, signup.json()["token"]
    finally:
        factory = get_session_factory()
        async with factory() as session, session.begin():
            await session.execute(delete(User).where(User.email == email))
        await dispose_engine()


async def test_push_public_key_and_subscribe_lifecycle(
    push_client: tuple[AsyncClient, str],
) -> None:
    client, token = push_client
    headers = {"Authorization": f"Bearer {token}"}
    endpoint = f"https://push.example.com/sub/{uuid.uuid4().hex}"

    # Public key endpoint is public
    pk = await client.get("/api/push/public-key")
    assert pk.status_code == 200
    assert "publicKey" in pk.json() and "enabled" in pk.json()

    # Subscribe requires auth
    unauth = await client.post("/api/push/subscribe", json={"endpoint": endpoint, "keys": {}})
    assert unauth.status_code == 401

    # Subscribe -> 201
    sub = await client.post(
        "/api/push/subscribe",
        json={"endpoint": endpoint, "keys": {"p256dh": "abc", "auth": "def"}},
        headers=headers,
    )
    assert sub.status_code == 201

    # Unsubscribe -> 200 and cleans DB row
    unsub = await client.request(
        "DELETE",
        "/api/push/subscribe",
        json={"endpoint": endpoint, "keys": {}},
        headers=headers,
    )
    assert unsub.status_code == 200

    factory = get_session_factory()
    async with factory() as session:
        await session.execute(
            delete(PushSubscription).where(PushSubscription.endpoint == endpoint)
        )
        await session.commit()
