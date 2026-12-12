"""Application settings loaded from environment variables or .env file."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_path: str = "outreach.db"
    discovery_interval_minutes: int = 15
    enable_background_scheduler: bool = True
    enable_demo_fallback: bool = True

    # Muse Meta AI / OpenAI-compatible LLM
    llm_base_url: str = "https://api.llama.com/compat/v1"
    llm_api_key: str = ""
    llm_model: str = "Llama-3.3-70B-Instruct"
    muse_webhook_url: str = ""

    # Google Discovery
    google_places_api_key: str = ""
    google_cse_api_key: str = ""
    google_cse_cx: str = ""
    serper_api_key: str = ""

    # Meta Graph API (Instagram, Facebook, Threads)
    meta_access_token: str = ""
    meta_ig_business_id: str = ""
    threads_access_token: str = ""

    # X (Twitter) API v2
    x_bearer_token: str = ""

    # Remote MCP Server Auth (optional Bearer token for /mcp)
    mcp_auth_token: str = ""


def get_settings() -> Settings:
    return Settings()
