"""Application settings, read from environment variables (and `.env` files in dev)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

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

    # Default chat model ("provider:model"). Prefer the cheapest capable model you have a key for.
    # With OpenAI + Gemini: Luna for chat/directing, OpenAI for images, Gemini Omni for video.
    model: str = "openai:gpt-6-luna"
    model_max_tokens: int = 16000
    scripted_delay: float = 0.015  # offline test model only (not offered in the picker)

    # Provider keys. A provider shows up as selectable only when its key is set.
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    gemini_api_key: str | None = None
    deepseek_api_key: str | None = None

    # Reasoning / thinking per provider. Default low to keep chat spend down.
    anthropic_thinking: Literal["off", "adaptive", "enabled"] = "adaptive"
    anthropic_thinking_budget: int = 4000
    openai_reasoning_effort: Literal["minimal", "low", "medium", "high"] = "low"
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

    # Image/video directors plan on DIRECTOR_MODEL (vision). Luna is cheap and sufficient for directing.
    director_model: str = "openai:gpt-6-luna"
    director_reasoning_effort: Literal["minimal", "low", "medium", "high"] = "low"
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
    #   fly:   one Fly Machine per conversation in its own app (production; app/sandbox/fly_sandbox.py)
    #   local: temp folder + subprocess on this machine. NOT isolated: development and tests only.
    #   off:   no sandbox; the agent has file tools only.
    sandbox_mode: Literal["fly", "local", "off"] = "off"
    sandbox_exec_timeout: int = 180
    # local mode: how code reaches the data proxy (this backend), and where conversation folders go.
    sandbox_proxy_url: str = "http://127.0.0.1:8000"
    sandbox_local_root: str = ""  # default: system temp dir
    # fly mode. The token should be a deploy token for the sandbox app only (README, "Sandbox").
    sandbox_fly_app: str = "roarr-sandbox"
    sandbox_fly_api_token: str = ""
    sandbox_fly_image: str = ""  # registry.fly.io/roarr-sandbox:<label>, set by scripts/deploy-sandbox.sh
    sandbox_fly_region: str = ""  # default: this backend machine's region
    sandbox_fly_proxy_url: str = ""  # default: this backend machine over Fly's private network
    sandbox_cpus: int = 1
    sandbox_memory_mb: int = 1024
    sandbox_idle_minutes: int = 30  # then the Machine is suspended (keeps /workspace)
    sandbox_retention_days: int = 7  # then it is destroyed

    agent_recursion_limit: int = 250
    run_event_ttl_seconds: int = 24 * 3600

    # Separate /admin login (not a merchant user). Set both, or admin login is disabled.
    platform_admin_email: str = ""
    platform_admin_password: str = ""
    admin_session_cookie_name: str = "roarr_admin_session"
    admin_session_ttl_days: int = 14

    @property
    def checkpoint_db_url(self) -> str:
        """LangGraph's Postgres checkpointer uses psycopg, not asyncpg.

        asyncpg accepts `?ssl=require`; psycopg needs `?sslmode=require`. With neither, SSL is
        required for a remote host (Supabase) but not for a local one: localhost, or a private
        service name with no dot (such as `postgres`). Those Postgres servers (dev, CI) usually have
        no SSL, and requiring it there leaves the checkpointer unable to connect.
        """
        url = self.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
        if "sslmode=" in url:
            return url
        if "ssl=require" in url:
            return url.replace("ssl=require", "sslmode=require")
        host = urlsplit(url).hostname or ""
        if host in ("localhost", "127.0.0.1", "::1") or "." not in host:
            return url
        return f"{url}{'&' if '?' in url else '?'}sslmode=require"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
