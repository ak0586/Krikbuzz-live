import asyncio
import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.session import dispose_engine, get_session_factory
from app.models.match import Match, MatchState, Player
from app.models.user import User

logger = logging.getLogger(__name__)

DEMO_TITLE = "Mumbai Mariners vs Bengaluru Blazers (T20 Live)"
TEAM_A = "Mumbai Mariners"
TEAM_B = "Bengaluru Blazers"

TEAM_A_PLAYERS: list[tuple[str, bool]] = [
    ("Aarav Mehta", False),
    ("Rohan Deshmukh", False),
    ("Kabir Kulkarni", False),
    ("Vikram Sawant", False),
    ("Devansh Joshi", False),
    ("Siddharth Nair", True),
    ("Pranav Patil", True),
    ("Harshvardhan Rao", True),
    ("Nikhil Chavan", True),
    ("Tejas Gokhale", True),
    ("Ishaan More", True),
]

TEAM_B_PLAYERS: list[tuple[str, bool]] = [
    ("Karthik Shetty", False),
    ("Arjun Reddy", False),
    ("Surya Prakash", False),
    ("Varun Menon", False),
    ("Manish Gowda", False),
    ("Deepak Verma", True),
    ("Raghav Bhat", True),
    ("Kiran Hegde", True),
    ("Akash Iyer", True),
    ("Sandeep Kulkarni", True),
    ("Pavan Murthy", True),
]


async def seed_admin(session: AsyncSession) -> User:
    settings = get_settings()
    email = settings.admin_email.strip().lower()
    result = await session.execute(select(User).where(func.lower(User.email) == email))
    existing = result.scalar_one_or_none()
    if existing is not None:
        logger.info("Admin user already exists: %s", email)
        return existing

    admin = User(
        email=email,
        name=settings.admin_name.strip(),
        password_hash=hash_password(settings.admin_password),
        role="admin",
    )
    session.add(admin)
    await session.flush()
    logger.info("Seeded admin user: %s", email)
    return admin


async def seed_demo_match(session: AsyncSession) -> Match:
    settings = get_settings()
    match_id = settings.demo_match_id

    result = await session.execute(select(Match).where(Match.id == match_id))
    match = result.scalar_one_or_none()
    if match is None:
        match = Match(
            id=match_id,
            title=DEMO_TITLE,
            team_a=TEAM_A,
            team_b=TEAM_B,
            status="live",
        )
        session.add(match)
        await session.flush()
        logger.info("Seeded match: %s", match_id)

    players_result = await session.execute(
        select(Player)
        .where(Player.match_id == match_id)
        .order_by(Player.team, Player.batting_order)
    )
    players = list(players_result.scalars().all())
    if not players:
        for order, (name, is_bowler) in enumerate(TEAM_A_PLAYERS, start=1):
            session.add(
                Player(
                    match_id=match_id,
                    team=TEAM_A,
                    name=name,
                    batting_order=order,
                    is_bowler=is_bowler,
                )
            )
        for order, (name, is_bowler) in enumerate(TEAM_B_PLAYERS, start=1):
            session.add(
                Player(
                    match_id=match_id,
                    team=TEAM_B,
                    name=name,
                    batting_order=order,
                    is_bowler=is_bowler,
                )
            )
        await session.flush()
        players_result = await session.execute(
            select(Player)
            .where(Player.match_id == match_id)
            .order_by(Player.team, Player.batting_order)
        )
        players = list(players_result.scalars().all())
        logger.info("Seeded %d players for match %s", len(players), match_id)

    state_result = await session.execute(select(MatchState).where(MatchState.match_id == match_id))
    state = state_result.scalar_one_or_none()
    if state is None:
        batting = sorted(
            [p for p in players if p.team == TEAM_A],
            key=lambda p: p.batting_order,
        )
        bowling = sorted(
            [p for p in players if p.team == TEAM_B and p.is_bowler],
            key=lambda p: p.batting_order,
        )
        state = MatchState(
            match_id=match_id,
            cycle=1,
            innings=1,
            over=1,
            legal_balls=0,
            runs=0,
            wickets=0,
            striker_id=batting[0].id if len(batting) > 0 else None,
            non_striker_id=batting[1].id if len(batting) > 1 else None,
            bowler_id=bowling[0].id if len(bowling) > 0 else None,
            next_seq=1,
            target=None,
            paused=False,
        )
        session.add(state)
        await session.flush()
        logger.info("Seeded match_state for match %s", match_id)

    return match


async def run_seed() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    factory = get_session_factory()
    async with factory() as session, session.begin():
        await seed_admin(session)
        await seed_demo_match(session)
    await dispose_engine()
    logger.info("Seed complete")


if __name__ == "__main__":
    asyncio.run(run_seed())
