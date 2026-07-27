from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"
    app_name: str = "Video Knowledge Production"
    public_base_url: str = "http://localhost:8000"
    secret_key: str = Field(min_length=24)
    action_api_key: str = Field(min_length=24)
    action_user_email: str = ""
    database_url: str
    redis_url: str
    celery_broker_url: str = ""
    celery_result_backend: str = ""
    database_pool_size: int = 10
    database_max_overflow: int = 20
    database_pool_timeout_seconds: int = 30
    youtube_api_key: str = ""
    openai_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    enable_unofficial_transcripts: bool = True
    max_playlist_videos: int = 500
    max_upload_bytes: int = 10_485_760
    allowed_origins: str = "http://localhost:8000"
    log_level: str = "INFO"
    rate_limit_per_minute: int = 60
    access_token_minutes: int = 480
    transcript_retry_base_seconds: int = 21_600
    transcript_retry_max_seconds: int = 86_400
    transcript_retry_max_attempts: int = 4
    transcript_block_cooldown_seconds: int = 21_600
    transcript_delay_min_seconds: float = 30
    transcript_delay_max_seconds: float = 60
    transcript_batch_size: int = 5
    transcript_batch_break_min_seconds: float = 300
    transcript_batch_break_max_seconds: float = 600
    discovery_cache_seconds: int = 300
    search_cache_seconds: int = 60

    @property
    def origins(self) -> list[str]:
        return [x.strip() for x in self.allowed_origins.split(",") if x.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
