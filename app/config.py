from functools import lru_cache
from typing import Literal

from pydantic import Field, HttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

class AISettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
    )

    app_env: Literal["dev", "test", "prod"] = "dev"
    llm_base_url: HttpUrl
    llm_api_key: SecretStr
    llm_model: str
    request_timeout_s: float = Field(default=30.0, gt=0, le=300)
    max_retries: int = Field(default=2, ge=0, le=10)

    @property
    def base_url_str(self) -> str:
        return str(self.llm_base_url).rstrip("/")


@lru_cache
def get_settings() -> AISettings:
    return AISettings()