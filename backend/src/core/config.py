"""
core/config.py — single source of truth for runtime configuration.

Every environment variable the backend reads is declared here, together with
its default. Defaults for table names follow the naming used by template.yaml
(``<name>-<stage>``), so a function deployed by SAM works without overrides,
and local scripts / notebooks fall back to the ``dev`` stage.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from zoneinfo import ZoneInfo

# All timestamps written by the bot use Bangkok time (the LINE market it serves).
TIMEZONE = ZoneInfo("Asia/Bangkok")

DEFAULT_CHAT_MODEL = "claude-sonnet-4-5"
DEFAULT_INSIGHT_MODEL = "claude-haiku-4-5-20251001"
DEFAULT_AGENT_ID = "demo-agent"

# Claude client limits. API Gateway HTTP APIs time out at ~30 s and LINE reply
# tokens expire quickly, so calls must fail fast instead of using the SDK
# defaults (600 s read timeout, 2 retries).
DEFAULT_CHAT_TIMEOUT_SECONDS = 25.0
DEFAULT_INSIGHT_TIMEOUT_SECONDS = 45.0
DEFAULT_LLM_MAX_RETRIES = 1
DEFAULT_CHAT_MAX_TOKENS = 1024


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _flag(name: str, default: bool = False) -> bool:
    return _env(name, "true" if default else "false").strip().lower() == "true"


def _int(name: str, default: int, minimum: int = 0) -> int:
    """Integer env var; invalid or too-small values fall back to the default instead of crashing."""
    try:
        value = int(_env(name, str(default)))
    except ValueError:
        print(f"[config] {name} is not an integer — using default {default}")
        return default
    return value if value >= minimum else default


def _float(name: str, default: float, minimum: float = 0.0) -> float:
    try:
        value = float(_env(name, str(default)))
    except ValueError:
        print(f"[config] {name} is not a number — using default {default}")
        return default
    return value if value > minimum else default


@dataclass(frozen=True)
class Settings:
    stage: str

    # ── Agent / LLM ──────────────────────────────────────────────────────────
    agent_id: str
    chat_model: str
    insight_model: str
    history_window: int
    enable_insight_detection: bool
    chat_timeout_seconds: float
    insight_timeout_seconds: float
    llm_max_retries: int
    chat_max_tokens: int

    # ── DynamoDB ─────────────────────────────────────────────────────────────
    chat_table: str
    memory_table: str
    prompt_table: str
    prompt_agent_index: str
    insight_conv_table: str
    insight_msg_table: str

    # ── LINE ─────────────────────────────────────────────────────────────────
    line_channel_secret: str
    line_channel_access_token: str
    skip_signature_check: bool

    # ── Meta (Facebook Messenger / Instagram) ────────────────────────────────
    meta_verify_token: str
    meta_app_secret: str
    fb_page_access_token: str
    ig_page_access_token: str


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Read settings once per Lambda container. Tests call ``get_settings.cache_clear()``."""
    stage = _env("STAGE", "dev")
    return Settings(
        stage=stage,
        agent_id=_env("AGENT_ID", DEFAULT_AGENT_ID),
        chat_model=_env("ANTHROPIC_MODEL", DEFAULT_CHAT_MODEL),
        insight_model=_env("ANTHROPIC_INSIGHT_MODEL", DEFAULT_INSIGHT_MODEL),
        history_window=_int("HISTORY_WINDOW", 20, minimum=1),
        enable_insight_detection=_flag("ENABLE_INSIGHT_DETECTION"),
        chat_timeout_seconds=_float("ANTHROPIC_TIMEOUT_SECONDS", DEFAULT_CHAT_TIMEOUT_SECONDS),
        insight_timeout_seconds=_float("ANTHROPIC_INSIGHT_TIMEOUT_SECONDS", DEFAULT_INSIGHT_TIMEOUT_SECONDS),
        llm_max_retries=_int("ANTHROPIC_MAX_RETRIES", DEFAULT_LLM_MAX_RETRIES),
        chat_max_tokens=_int("ANTHROPIC_MAX_TOKENS", DEFAULT_CHAT_MAX_TOKENS, minimum=1),
        chat_table=_env("DYNAMODB_TABLE", f"chat-conversations-store-{stage}"),
        memory_table=_env("DYNAMODB_MEMORY_TABLE", f"user-memories-store-{stage}"),
        prompt_table=_env("DYNAMODB_PROMPT_TABLE", f"prompts-setup-{stage}"),
        prompt_agent_index=_env("DYNAMODB_PROMPT_AGENT_INDEX", "AgentIdIndex"),
        insight_conv_table=_env("DYNAMODB_INSIGHT_CONV_TABLE", f"chat-insights-conv-{stage}"),
        insight_msg_table=_env("DYNAMODB_INSIGHT_MSG_TABLE", f"chat-insights-msg-{stage}"),
        line_channel_secret=_env("LINE_CHANNEL_SECRET"),
        line_channel_access_token=_env("LINE_CHANNEL_ACCESS_TOKEN"),
        skip_signature_check=_flag("SKIP_SIGNATURE_CHECK"),
        meta_verify_token=_env("META_VERIFY_TOKEN"),
        meta_app_secret=_env("META_APP_SECRET"),
        fb_page_access_token=_env("FB_PAGE_ACCESS_TOKEN"),
        ig_page_access_token=_env("IG_PAGE_ACCESS_TOKEN"),
    )
