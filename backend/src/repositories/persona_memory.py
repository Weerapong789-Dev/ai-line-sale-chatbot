"""
repositories/persona_memory.py — long-term facts about a customer.

Table ``user-memories-store-<stage>``: PK ``user_id`` · SK ``memory_id``.
Memories are injected into the system prompt on every turn; allergies are pinned first.

To keep the prompt from growing without bound, :meth:`PersonaMemory.save` upserts:

* single-value categories (``skin_type``, ``budget``) use a deterministic
  ``memory_id`` per user, so a new value replaces the old one;
* other categories are de-duplicated on normalised content — saving the same
  fact twice returns the existing ``memory_id`` (keeping the higher score).
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from decimal import Decimal

from boto3.dynamodb.conditions import Attr, Key

from core.config import TIMEZONE, get_settings
from repositories.dynamodb import query_all, table

CATEGORIES = [
    "skin_type",  # oily, dry, sensitive
    "allergy",  # retinol, fragrance, latex
    "treatment",  # treatments tried or of interest
    "goal",  # reduce dark spots, anti-aging
    "preference",  # likes / dislikes, persona tag
    "budget",  # e.g. 3,000–5,000 THB
]

# Categories where only the latest value is meaningful.
SINGLE_VALUE_CATEGORIES = ("skin_type", "budget")


def single_value_memory_id(category: str) -> str:
    return f"MEM-{category.upper().replace('_', '-')}"


def normalise_content(content: str) -> str:
    return re.sub(r"\s+", " ", content).strip().casefold()


def _table():
    return table(get_settings().memory_table)


def _now() -> str:
    return datetime.now(TIMEZONE).strftime("%Y-%m-%dT%H:%M:%S")


class PersonaMemory:
    def __init__(self, user_id: str):
        self.user_id = user_id

    @staticmethod
    def new_memory_id() -> str:
        return f"MEM-{uuid.uuid4().hex[:12].upper()}"

    # ── Write ────────────────────────────────────────────────────────────────
    def save(
        self,
        category: str,
        content: str,
        score: float = 1.0,
        source: str = "chat",
        agent_id: str | None = None,
    ) -> str:
        """Upsert a memory (see module docstring) and return its ``memory_id``."""
        timestamp = _now()
        score_dec = Decimal(str(round(score, 4)))

        if category in SINGLE_VALUE_CATEGORIES:
            memory_id = single_value_memory_id(category)
            _table().update_item(
                Key={"user_id": self.user_id, "memory_id": memory_id},
                UpdateExpression=(
                    "SET category = :cat, content = :c, #src = :src, score = :s, agent_id = :a, "
                    "updated_at = :u, created_at = if_not_exists(created_at, :u)"
                ),
                ExpressionAttributeNames={"#src": "source"},
                ExpressionAttributeValues={
                    ":cat": category,
                    ":c": content,
                    ":src": source,
                    ":s": score_dec,
                    ":a": agent_id,
                    ":u": timestamp,
                },
            )
            return memory_id

        wanted = normalise_content(content)
        for existing in self.get_by_category(category):
            if normalise_content(str(existing.get("content", ""))) == wanted:
                if score_dec > Decimal(str(existing.get("score", 0))):
                    self.update(existing["memory_id"], existing["content"], score=score)
                return existing["memory_id"]

        memory_id = self.new_memory_id()
        _table().put_item(
            Item={
                "user_id": self.user_id,
                "memory_id": memory_id,
                "category": category,
                "content": content,
                "source": source,
                "score": score_dec,
                "created_at": timestamp,
                "updated_at": timestamp,
                "agent_id": agent_id,
            }
        )
        return memory_id

    def update(
        self,
        memory_id: str,
        content: str,
        score: float = 1.0,
        source: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        """Update content/score; optional fields are only overwritten when given."""
        expr = "SET content = :c, score = :s, updated_at = :u"
        values: dict = {":c": content, ":s": Decimal(str(round(score, 4))), ":u": _now()}
        names: dict = {}
        if agent_id is not None:
            expr += ", agent_id = :a"
            values[":a"] = agent_id
        if source is not None:
            expr += ", #src = :src"
            values[":src"] = source
            names["#src"] = "source"

        kwargs: dict = {
            "Key": {"user_id": self.user_id, "memory_id": memory_id},
            "UpdateExpression": expr,
            "ExpressionAttributeValues": values,
        }
        if names:
            kwargs["ExpressionAttributeNames"] = names
        _table().update_item(**kwargs)

    # ── Read ─────────────────────────────────────────────────────────────────
    def get_all(self) -> list[dict]:
        return query_all(_table(), KeyConditionExpression=Key("user_id").eq(self.user_id))

    def get_by_category(self, category: str) -> list[dict]:
        return query_all(
            _table(),
            KeyConditionExpression=Key("user_id").eq(self.user_id),
            FilterExpression=Attr("category").eq(category),
        )

    # ── Delete ───────────────────────────────────────────────────────────────
    def forget(self, memory_id: str) -> None:
        _table().delete_item(Key={"user_id": self.user_id, "memory_id": memory_id})

    def forget_all(self) -> None:
        """Erase every memory of this user (right-to-be-forgotten requests)."""
        with _table().batch_writer() as batch:
            for m in self.get_all():
                batch.delete_item(Key={"user_id": m["user_id"], "memory_id": m["memory_id"]})

    # ── Prompt helper ────────────────────────────────────────────────────────
    @staticmethod
    def as_system_block(recalled: list[dict]) -> str:
        """Format memories for the system prompt: allergies first, then by score."""
        allergies = [m for m in recalled if m["category"] == "allergy"]
        others = sorted(
            (m for m in recalled if m["category"] != "allergy"),
            key=lambda m: float(m.get("score", 0)),
            reverse=True,
        )
        lines: list[str] = []
        if allergies:
            lines.append("CRITICAL — do not recommend the following:")
            lines += [f"  - {m['content']}" for m in allergies]
            lines.append("")
        if others:
            lines.append("Customer profile:")
            lines += [f"  - [{m['category']}] {m['content']}" for m in others]
        return "\n".join(lines)
