from datetime import date
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

ASSIGNMENT_REFERENCE_DATE = date(2026, 6, 19)
DEFAULT_OPENAI_MODEL = "gpt-4.1-mini"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://retail:retail@localhost:5432/retail_agent"
    openai_api_key: str = ""
    openai_model: str = DEFAULT_OPENAI_MODEL


@lru_cache
def get_settings() -> Settings:
    return Settings()
