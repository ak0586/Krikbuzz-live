import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.api.ask import router as ask_router
from app.api.auth import router as auth_router
from app.api.balls import router as balls_router
from app.api.chat import router as chat_router
from app.api.health import router as health_router
from app.api.matches import router as matches_router
from app.api.predictions import router as predictions_router
from app.api.push import router as push_router
from app.api.scorecard import router as scorecard_router
from app.api.simulate import router as simulate_router
from app.api.ws import router as ws_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import dispose_engine
from app.realtime.hub import get_hub
from app.realtime.redis_client import close_redis_client

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info("Krikbuzz Live API starting (env=%s)", settings.app_env)
    hub = get_hub()
    await hub.start()
    yield
    await hub.stop()
    await close_redis_client()
    await dispose_engine()
    logger.info("Krikbuzz Live API shutting down")


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title="Krikbuzz Live API",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.add_middleware(GZipMiddleware, minimum_size=500)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(health_router, prefix="/api")
    application.include_router(auth_router, prefix="/api")
    application.include_router(matches_router, prefix="/api")
    application.include_router(balls_router, prefix="/api")
    application.include_router(predictions_router, prefix="/api")
    application.include_router(chat_router, prefix="/api")
    application.include_router(ask_router, prefix="/api")
    application.include_router(push_router, prefix="/api")
    application.include_router(scorecard_router, prefix="/api")
    application.include_router(simulate_router, prefix="/api")
    application.include_router(ws_router)
    return application


app = create_app()
