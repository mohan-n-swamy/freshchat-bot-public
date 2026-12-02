"""Application settings loaded from environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """All configuration for the chatwoot-bot service.

    Required vars have no default. Optional vars have sensible defaults.
    Loaded from .env file or environment.
    """

    # --- Chatwoot ---
    chatwoot_api_url: str
    chatwoot_bot_token: str
    chatwoot_account_id: int
    hmac_secret: str

    # --- Redis ---
    redis_url: str = "redis://localhost:6379/1"

    # --- NorthstarOps APIs ---
    crm_api_key: str
    crm_api_base: str = "https://crm.ops.example.org/api"
    oms_api_base: str = "https://oms.ops.example.org/api"
    catalog_api_base: str = "https://catalog.ops.example.org/api"

    # --- LLM ---
    anthropic_api_key: str
    llm_model: str = "claude-haiku-4-5"
    openai_api_key: str = ""
    google_api_key: str = ""

    # --- Groq (STT) ---
    groq_api_key: str = ""

    # --- Observability ---
    sentry_dsn: str = ""
    log_level: str = "INFO"

    # --- Feature flags ---
    shadow_mode: bool = False

    # --- Team IDs ---
    inside_sales_team_id: int = 2
    central_support_team_id: int = 1

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
    }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings factory — returns the same instance on every call."""
    return Settings()  # type: ignore[call-arg]
