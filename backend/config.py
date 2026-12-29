"""Settings from environment variables or .env. Importing this needs no API keys."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    openrouter_api_key: str | None = None
    research_model: str = "anthropic/claude-opus-5.6"
    summary_model: str = "anthropic/claude-opus-5.6"
    # Three different vendors, comma separated, so accuracy can be compared.
    council_models: str = "anthropic/claude-opus-5.6,openai/gpt-6.3-astra,google/gemini-4-carbon"

    database_url: str = "sqlite:///./db/kalshi_council.db"
    kalshi_base_url: str = "https://api.elections.kalshi.com/trade-api/v2"
    cors_origins: str = "http://localhost:5173"

    stake_usd: float = 5.0
    min_edge: float = 0.05
    min_confidence: float = 0.5
    max_run_cost_usd: float = 10.0

    @property
    def council_model_list(self) -> list[str]:
        return [m.strip() for m in self.council_models.split(",") if m.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
