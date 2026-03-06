"""Configuration management for Jarvis using pydantic-settings."""

from __future__ import annotations

from enum import Enum

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class LogLevel(str, Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class JarvisSettings(BaseSettings):
    """Top-level Jarvis configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="JARVIS_",
        case_sensitive=False,
    )

    # ── Notion ────────────────────────────────────────────────────────────────
    notion_api_key: SecretStr = Field(..., description="Notion integration API key")
    notion_active_specs_db_id: str = Field(
        ..., description="Notion 'Jarvis: Active Specs' database ID"
    )
    notion_agent_handoff_db_id: str = Field(
        ..., description="Notion 'Jarvis: Agent Handoff' database ID"
    )
    notion_development_log_db_id: str = Field(
        ..., description="Notion 'Jarvis: Development Log' database ID"
    )

    # ── Linear ────────────────────────────────────────────────────────────────
    linear_api_key: SecretStr = Field(..., description="Linear API key")
    linear_team_id: str = Field(..., description="Linear team ID for repo-skeletor")
    linear_project_id: str = Field(
        default="", description="Linear project ID for Jarvis Pipeline"
    )

    # ── Anthropic (for Custom Agents) ─────────────────────────────────────────
    anthropic_api_key: SecretStr = Field(..., description="Anthropic API key for Custom Agents")
    anthropic_agent_model: str = Field(
        default="claude-opus-4-5", description="Claude model used by Jarvis agents"
    )

    # ── mem0 ──────────────────────────────────────────────────────────────────
    mem0_api_key: SecretStr = Field(default=SecretStr(""), description="mem0 API key")
    mem0_enabled: bool = Field(default=True, description="Enable cross-session memory via mem0")

    # ── GitHub ────────────────────────────────────────────────────────────────
    github_token: SecretStr = Field(default=SecretStr(""), description="GitHub PAT")
    target_repo: str = Field(default="repo-skeletor", description="Primary target repository")

    # ── General ───────────────────────────────────────────────────────────────
    log_level: LogLevel = Field(default=LogLevel.INFO, description="Log verbosity")
    notion_rate_limit_rpm: int = Field(
        default=170,
        description="Notion API rate limit (requests per minute). Stay below 180.",
    )
    status_poll_interval_hours: int = Field(
        default=2, description="How often the Status Compiler polls Linear (hours)"
    )
    stall_threshold_hours: int = Field(
        default=24, description="Hours before a Linear issue is considered stalled"
    )
    handoff_stale_hours: int = Field(
        default=24, description="Hours before a Pending Pickup handoff is considered stale"
    )


def get_settings() -> JarvisSettings:
    """Return a JarvisSettings instance loaded from the environment."""
    return JarvisSettings()  # type: ignore[call-arg]
