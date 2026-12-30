"""Mimir configuration loaded from environment variables.

Pydantic-settings reads from MIMIR_* env vars and from a .env file
in the working directory. Keep secrets (auth tokens, API keys) in
.env with file mode 0600; never commit them.
"""

from __future__ import annotations

import secrets
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Mimir runtime configuration."""

    model_config = SettingsConfigDict(
        env_prefix="MIMIR_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Server
    host: str = Field(default="localhost", description="Local bind address.")
    port: int = Field(
        default=7001,
        description="Listen port. Default 7001 to avoid LMStudio (1234) and Ollama (11434).",
    )

    # Auth
    auth_token: str = Field(
        default_factory=lambda: secrets.token_urlsafe(32),
        description="Set MIMIR_AUTH_TOKEN to a private value before starting.",
    )
    auth_required: bool = Field(
        default=True,
        description="When False, /v1/* is open. Useful for local dev only.",
    )

    # Logging
    log_level: str = Field(
        default="INFO", description="DEBUG / INFO / WARNING / ERROR."
    )
    log_dir: Path = Field(
        default=Path("./logs"), description="JSONL request/response logs land here."
    )

    # Provider endpoints
    lmstudio_url: str = Field(
        default="http://localhost:1234/v1",
        description="LMStudio OpenAI-compatible endpoint.",
    )
    ollama_url: str = Field(
        default="http://localhost:11434/v1",
        description="Ollama OpenAI-compatible endpoint.",
    )

    failover_route: str | None = Field(
        default=None,
        description="Optional backup provider/model for non-streaming chat.",
    )
    # Routing
    router_enabled: bool = Field(
        default=False,
        description="Enable model-based intent classification for the 'auto' model.",
    )
    router_model: str = Field(
        default="classifier",
        description="Native model id of the classifier on its provider.",
    )
    router_provider: str = Field(
        default="lmstudio", description="Provider name that serves the router model."
    )
    router_trigger: str = Field(
        default="auto",
        description="Incoming model id that activates routing (e.g. client requests model='auto').",
    )
    router_default_route: str = Field(
        default="lmstudio/code-demo",
        description="Fallback target 'provider/model' when classification is unsure or the router is unreachable.",
    )
    router_routes_json: str = Field(
        default='{"code":"lmstudio/code-demo","chat":"ollama/chat-demo","reasoning":"lmstudio/code-demo"}',
        description="JSON object mapping intent category -> target 'provider/model'.",
    )

    # Sub-agent
    coder_agent_url: str | None = Field(
        default=None,
        description="Aider HTTP endpoint for code delegation. When unset, the 'aider/' prefix returns 400.",
    )
    aider_timeout: float = Field(
        default=600.0,
        description="Per-request timeout in seconds for the Aider provider. Higher than chat models because Aider reads and edits files.",
    )


_settings: Settings | None = None


def get_settings() -> Settings:
    """Singleton accessor — Settings() reads .env on first call only."""
    global _settings
    if _settings is None:
        _settings = Settings()
        _settings.log_dir.mkdir(parents=True, exist_ok=True)
    return _settings
