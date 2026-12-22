import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.ai.moderation import check_blocklist, moderate_chat_message
from app.db.seed import TEAM_A, TEAM_B
from app.db.session import dispose_engine, get_session_factory
from app.main import app
from app.models.chat_message import ChatMessage
from app.models.match import Match
from app.models.user import User
from app.realtime.redis_client import close_redis_client, get_redis_client


class _RejectingLLM:
    name = "reject-fake"

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        _ = (system_prompt, user_prompt, timeout_seconds)
        return {"allowed": False, "reason": "harassment detected"}

    async def complete_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
    ) -> str:
        _ = (system_prompt, user_prompt, timeout_seconds)
        return ""


class _DownLLM:
    name = "down-fake"

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        _ = (system_prompt, user_prompt, timeout_seconds)
        raise TimeoutError("LLM unreachable")

    async def complete_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        timeout_seconds: float,
    ) -> str:
        _ = (system_prompt, user_prompt, timeout_seconds)
        raise TimeoutError("LLM unreachable")


def test_blocklist_catches_en_hinglish_leetspeak_and_repeats() -> None:
    assert check_blocklist("What a massive sixer!")[0] is True
    assert check_blocklist("Great bowling spell, tight line")[0] is True

    # English, Hinglish, Hindi, leetspeak, repeated characters
    assert check_blocklist("you are such an idioooot")[0] is False
    assert check_blocklist("f4ck this umpire")[0] is False
    assert check_blocklist("total chut1ya move")[0] is False
    assert check_blocklist("bheeenchod")[0] is False
    assert check_blocklist("चूतिया खेल")[0] is False


async def test_moderation_llm_reject_and_llm_down_fallback() -> None:
    # Subtle message passes blocklist, rejected by LLM
    allowed, reason = await moderate_chat_message(
        "you are hopeless and should quit forever",
        _RejectingLLM(),
        timeout_seconds=1.0,
    )
    assert allowed is False
    assert "harassment" in reason

    # LLM down: clean message allowed (documented D4 fallback)
    ok_allowed, ok_reason = await moderate_chat_message(
        "Go Mariners! Need 12 off 6!",
        _DownLLM(),
        timeout_seconds=0.5,
    )
    assert ok_allowed is True
    assert ok_reason == "llm_fallback_allowed"

    # LLM down: abusive message still blocked by local blocklist
    bad_allowed, _bad_reason = await moderate_chat_message(
        "fuuuuck this",
        _DownLLM(),
        timeout_seconds=0.5,
    )
    assert bad_allowed is False


@pytest.fixture
async def chat_env() -> AsyncIterator[tuple[AsyncClient, str, str, str]]:
    match_id = f"test-p5-{uuid.uuid4().hex[:8]}"
    email = f"chatfan-{uuid.uuid4().hex[:8]}@example.com"
    factory = get_session_factory()
    await close_redis_client()

    async with factory() as session, session.begin():
        session.add(
            Match(
                id=match_id,
                title="Phase 5 Chat Match",
                team_a=TEAM_A,
                team_b=TEAM_B,
                status="live",
            )
        )

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            signup = await ac.post(
                "/api/auth/signup",
                json={"email": email, "password": "strongpassword123", "name": "Chat Fan"},
            )
            assert signup.status_code == 201
            yield ac, match_id, signup.json()["token"], signup.json()["user"]["id"]
    finally:
        redis = get_redis_client()
        await redis.delete(f"rl:chat:{match_id}:{signup.json()['user']['id']}")
        async with factory() as session, session.begin():
            await session.execute(delete(Match).where(Match.id == match_id))
            await session.execute(delete(User).where(User.email == email))
        await close_redis_client()
        await dispose_engine()


async def test_chat_rate_limit_6th_returns_429_and_abuse_422(
    chat_env: tuple[AsyncClient, str, str, str],
) -> None:
    client, match_id, token, _uid = chat_env
    headers = {"Authorization": f"Bearer {token}"}

    # Unauthenticated -> 401
    unauth = await client.post(f"/api/matches/{match_id}/chat", json={"text": "hello"})
    assert unauth.status_code == 401

    # First 4 valid messages -> 201
    for i in range(4):
        resp = await client.post(
            f"/api/matches/{match_id}/chat",
            json={"text": f"Shot {i}!"},
            headers=headers,
        )
        assert resp.status_code == 201
        assert resp.json()["type"] == "chat"

    # 5th attempt is abusive -> 422 (must NOT be stored in DB!)
    abuse = await client.post(
        f"/api/matches/{match_id}/chat",
        json={"text": "total b1tch shot"},
        headers=headers,
    )
    assert abuse.status_code == 422

    # 6th attempt within 10s -> 429 rate limit!
    sixth = await client.post(
        f"/api/matches/{match_id}/chat",
        json={"text": "One more message"},
        headers=headers,
    )
    assert sixth.status_code == 429

    # Verify history only contains the 4 valid messages (never the rejected abusive text)
    hist = await client.get(f"/api/matches/{match_id}/chat")
    assert hist.status_code == 200
    messages = hist.json()["messages"]
    assert len(messages) == 4
    assert [m["text"] for m in messages] == ["Shot 0!", "Shot 1!", "Shot 2!", "Shot 3!"]

    factory = get_session_factory()
    async with factory() as session:
        rows = (
            await session.execute(select(ChatMessage).where(ChatMessage.match_id == match_id))
        ).scalars().all()
        assert len(rows) == 4
