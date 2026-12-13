"""
agent/prompt_store.py — prompts and business data loaded from DynamoDB.

All clinic-specific content (persona, clinic info, product catalog, promotions,
preparation tips) lives in the ``prompts-setup-<stage>`` table, keyed by agent id,
so it can be edited from the admin dashboard without a redeploy. Items are cached
for ``CACHE_TTL_SECONDS`` per Lambda container.

Titles must match ``backend/scripts/setup_dynamodb.py`` and
``frontend/src/features/prompt-admin/serializers.ts``.
"""

from __future__ import annotations

import json
import time
from typing import Any

from boto3.dynamodb.conditions import Key

from core.config import get_settings
from repositories.dynamodb import query_all, table

TITLE_BASE_SYSTEM = "Base System Prompt"
TITLE_CLINIC_INFO = "Clinic Info"
TITLE_PRODUCTS = "Products Catalog"
TITLE_PROMOTIONS = "Promotions"
TITLE_PREP_TIPS = "Preparation Tips"

CACHE_TTL_SECONDS = 30

# Used when the "Base System Prompt" item cannot be loaded (DynamoDB error, missing
# seed, wrong AGENT_ID). Keeps the bot's safety rules in force instead of letting
# the model run with no system prompt at all.
FALLBACK_SYSTEM_PROMPT = """
You are the customer-service assistant of an aesthetic clinic. Reply in Thai, politely and briefly.
Our detailed service information is temporarily unavailable, so:
• Do NOT state prices, promotions, medical claims or availability from memory.
• Never take payments or confirm bookings yourself.
• Collect the customer's name, phone number and the service they are interested in,
  then tell them a staff member will contact them shortly.
• If the customer mentions an allergy or a health condition, call save_customer_detail.
""".strip()

_cache: dict[str, str] = {}
_cache_loaded_at: float = 0.0


def clear_cache() -> None:
    global _cache, _cache_loaded_at
    _cache = {}
    _cache_loaded_at = 0.0


def load_prompts() -> dict[str, str]:
    """Return ``{title: content}`` for the active prompts of the configured agent.

    On a DynamoDB error the previous cache (possibly empty) is returned so a
    transient failure does not take the bot down.
    """
    global _cache, _cache_loaded_at
    if _cache and time.monotonic() - _cache_loaded_at < CACHE_TTL_SECONDS:
        return _cache

    settings = get_settings()
    try:
        items = query_all(
            table(settings.prompt_table),
            IndexName=settings.prompt_agent_index,
            KeyConditionExpression=Key("agent_id").eq(settings.agent_id) & Key("is_active").eq("true"),
        )
        _cache = {item["title"]: item["content"] for item in items}
        _cache_loaded_at = time.monotonic()
    except Exception as e:  # noqa: BLE001
        print(f"[prompts] Load error for agent '{settings.agent_id}': {e}")
    return _cache


def get_text(title: str, fallback: str = "") -> str:
    return load_prompts().get(title) or fallback


def get_json(title: str, fallback: Any) -> Any:
    raw = load_prompts().get(title)
    if raw:
        try:
            return json.loads(raw)
        except json.JSONDecodeError as e:
            print(f"[prompts] JSON decode error for '{title}': {e}")
    return fallback


# ── Typed accessors ──────────────────────────────────────────────────────────
def base_system() -> str:
    """Persona prompt from DynamoDB, or :data:`FALLBACK_SYSTEM_PROMPT` if it is missing/empty."""
    prompt = get_text(TITLE_BASE_SYSTEM).strip()
    if not prompt:
        print(f"[prompts] '{TITLE_BASE_SYSTEM}' unavailable for agent '{get_settings().agent_id}' — using fallback")
        return FALLBACK_SYSTEM_PROMPT
    return prompt


def clinic_info() -> str:
    return get_text(TITLE_CLINIC_INFO)


def products() -> dict:
    data = get_json(TITLE_PRODUCTS, {})
    return data if isinstance(data, dict) else {}


def promotions() -> list:
    data = get_json(TITLE_PROMOTIONS, [])
    return data if isinstance(data, list) else []


def prep_tips() -> dict[str, tuple[str, str]]:
    """``{product_key: (display_name, tips)}``."""
    data = get_json(TITLE_PREP_TIPS, {})
    if not isinstance(data, dict):
        return {}
    return {k: tuple(v) if isinstance(v, list) else (k, str(v)) for k, v in data.items()}
