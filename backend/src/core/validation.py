"""
core/validation.py — request validation helpers shared by the HTTP handlers.

Every helper raises :class:`BadRequest`, which handlers turn into an HTTP 400.
"""

from __future__ import annotations

import math
import re
from typing import Any

# Max sizes for client-supplied fields (keeps DynamoDB keys small and LLM cost bounded).
MAX_MESSAGE_CHARS = 2000
MAX_ID_CHARS = 128
MAX_MEMORY_CONTENT_CHARS = 500
MAX_SOURCE_CHARS = 32

# Conversation / user / memory ids: LINE "U<hex>", Meta numeric ids, "CONV-…", "MEM-…".
_ID_PATTERN = re.compile(rf"^[A-Za-z0-9_.:\-]{{1,{MAX_ID_CHARS}}}$")


class BadRequest(ValueError):
    """Client error — reported as HTTP 400 with this message."""


def require_object(value: Any, what: str = "JSON body") -> dict:
    if not isinstance(value, dict):
        raise BadRequest(f"{what} must be a JSON object")
    return value


def text_field(body: dict, name: str, *, max_chars: int, required: bool = True, default: str = "") -> str:
    """Return a stripped string field, enforcing type and length."""
    value = body.get(name)
    if value is None or value == "":
        if required:
            raise BadRequest(f"{name} is required")
        return default
    if not isinstance(value, str):
        raise BadRequest(f"{name} must be a string")
    value = value.strip()
    if required and not value:
        raise BadRequest(f"{name} is required")
    if len(value) > max_chars:
        raise BadRequest(f"{name} must be at most {max_chars} characters")
    return value


def id_field(body: dict, name: str, *, required: bool = True) -> str | None:
    """Return an identifier matching ``[A-Za-z0-9_.:-]{1,128}``, or ``None`` when optional and absent."""
    value = body.get(name)
    if value is None or value == "":
        if required:
            raise BadRequest(f"{name} is required")
        return None
    if not isinstance(value, str) or not _ID_PATTERN.match(value):
        raise BadRequest(f"{name} must be 1-{MAX_ID_CHARS} characters of letters, digits, '_', '.', ':' or '-'")
    return value


def bool_field(body: dict, name: str) -> bool:
    """Strict boolean — the string "false" is rejected instead of being truthy."""
    value = body.get(name)
    if not isinstance(value, bool):
        raise BadRequest(f"{name} must be a boolean (true or false)")
    return value


def score_field(body: dict, name: str = "score", default: float = 1.0) -> float:
    """A confidence score in [0, 1]."""
    value = body.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise BadRequest(f"{name} must be a number between 0 and 1")
    if not 0.0 <= float(value) <= 1.0:
        raise BadRequest(f"{name} must be a number between 0 and 1")
    return float(value)
