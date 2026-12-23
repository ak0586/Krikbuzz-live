from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost,http://127.0.0.1,http://localhost:3000"

    jwt_secret: str = "change-me-to-a-long-random-secret-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    database_url: str = "postgresql+asyncpg://krikbuzz:krikbuzz@postgres:5432/krikbuzz"
    redis_url: str = "redis://redis:6379/0"

    demo_match_id: str = "demo"
    simulator_interval_seconds: float = 2.5
    simulator_innings_pause_seconds: float = 15.0

    admin_email: str = "admin@krikbuzz.local"
    admin_password: str = "change-me-admin-password"
    admin_name: str = "Match Admin"

    llm_provider: str = "fake"
    llm_timeout_seconds: float = 4.0
    moderation_timeout_seconds: float = 2.0
    commentary_mode: str = "big_moments"  # big_moments | non_dot | all

    cerebras_api_key: str = ""
    cerebras_model: str = "llama3.1-8b"

    groq_api_key: str = ""
    groq_model: str = "llama-3.1-8b-instant"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"

    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:admin@krikbuzz.local"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
