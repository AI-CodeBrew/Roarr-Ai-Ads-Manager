"""Application settings, read from environment variables (and `.env` files in dev)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_ENV = Path(__file__).resolve().parents[1] / ".env"  # backend/.env


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_BACKEND_ENV, extra="ignore")

    app_env: Literal["dev", "test", "prod"] = "dev"

    database_url: str = "postgresql+asyncpg://roarr:roarr@localhost:5434/roarr_ai"

    session_cookie_name: str = "roarr_session"
    session_ttl_days: int = 30
    cookie_secure: bool = False
    cors_origins: list[str] = ["http://localhost:5180"]

    # Default model for new chats, as "provider:model" (see app/agent/catalog.py).
    # Used when the merchant hasn't picked one; falls back to the first provider with a key.
    model: str = "openai:gpt-6-luna"
    model_max_tokens: int = 16000
    scripted_delay: float = 0.015  # seconds per streamed token for the offline demo model

    # Provider keys. A provider shows up as selectable only when its key is set.
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    gemini_api_key: str | None = None
    deepseek_api_key: str | None = None

    # Reasoning / thinking per provider.
    anthropic_thinking: Literal["off", "adaptive", "enabled"] = "adaptive"
    anthropic_thinking_budget: int = 4000
    openai_reasoning_effort: Literal["minimal", "low", "medium", "high"] = "medium"
    openai_reasoning_summary: bool = True  # stream reasoning summaries (may need a verified OpenAI org)
    gemini_include_thoughts: bool = True
    deepseek_thinking: bool = True

    # Check each key against the provider's model list (cached), so the picker only
    # offers models the key can use and a rejected key is reported clearly.
    model_catalog_verify: bool = True
    # Check Shopify/Meta tokens with the platform when they're saved (what they can do, missing permissions).
    connector_verify: bool = True

    # Web search (Exa). The web tools are offered to the agent only when this is set.
    exa_api_key: str | None = None

    # The image and video directors plan on DIRECTOR_MODEL (a vision model: it looks at the product
    # photos) and, with REVIEW_RENDERS, check each render before the merchant sees it.
    director_model: str = "openai:gpt-6-luna"
    director_reasoning_effort: Literal["minimal", "low", "medium", "high"] = "medium"
    review_renders: bool = True

    # Images (OpenAI; offered when OPENAI_API_KEY is set): rendered with IMAGE_MODEL at IMAGE_QUALITY.
    image_model: str = "gpt-image-2.5-flare"
    image_quality: Literal["low", "medium", "high"] = "medium"

    # Videos (Google Gemini Omni; offered when GEMINI_API_KEY is set): clips of up to 10 s, chained
    # into longer videos.
    video_model: str = "gemini-omni-1.1-flash"

    # Where generated files live. Local folder by default; S3 when S3_BUCKET is set
    # (credentials from the usual AWS_* variables).
    media_dir: str = ""  # default: <project>/var/media
    s3_bucket: str | None = None
    s3_prefix: str = "roarr-v2/"
    aws_region: str | None = None

    # Platform APIs
    shopify_api_version: str = "2026-10"
    meta_api_version: str = "v24.0"
    # Facebook Login / Marketing API app (for OAuth + Meta callbacks).
    meta_app_id: str | None = None
    meta_app_secret: str | None = None
    # Login for Business configuration id (system-user / assets setup).
    meta_config_id: str | None = None
    # When true, OAuth uses config_id (Login for Business). Default false: classic
    # Facebook Login with explicit ads scopes — required for Standard Access / testing,
    # because L4B system-user configs often return only pages_* scopes until Advanced Access.
    meta_oauth_use_config: bool = False
    # Public site origin (status links in Meta data-deletion responses).
    public_app_url: str = "https://roarr.fynktech.com"

    # Code sandbox where the agent runs Python against Shopify/Meta data.
    #   docker: one locked-down container per conversation (needs Docker + `docker compose up -d sandbox-gateway`)
    #   local:  temp folder + subprocess on this machine. NOT isolated; tests only.
    #   off:    no sandbox; agent has file tools only.
    sandbox_mode: Literal["docker", "local", "off"] = "docker"
    sandbox_image: str = "roarr-sandbox"  # tag is a hash of the sandbox/ folder
    sandbox_network: str = "roarr-sandbox"
    # How code inside the sandbox reaches the data proxy (docker: via the gateway container).
    sandbox_proxy_url: str = "http://sandbox-gateway:8080"
    sandbox_exec_timeout: int = 180
    sandbox_idle_minutes: int = 30
    sandbox_memory: str = "1g"
    sandbox_local_root: str = ""  # local mode only; default: system temp dir

    agent_recursion_limit: int = 250
    run_event_ttl_seconds: int = 24 * 3600

    # Comma-separated emails that can open /admin and approve signups.
    # Matching emails are auto-approved on signup so you are never locked out.
    platform_admin_emails: str = ""

    def platform_admin_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.platform_admin_emails.split(",") if e.strip()}

    @property
    def checkpoint_db_url(self) -> str:
        """LangGraph's Postgres checkpointer uses psycopg, not asyncpg.

        asyncpg accepts `?ssl=require`; psycopg needs `?sslmode=require`.
        """
        url = self.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
        # Normalize SSL query params for psycopg (Supabase pooler URIs use ssl=require).
        if "sslmode=" not in url:
            if "ssl=require" in url:
                url = url.replace("ssl=require", "sslmode=require")
            elif "?" in url:
                url = f"{url}&sslmode=require"
            else:
                url = f"{url}?sslmode=require"
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
