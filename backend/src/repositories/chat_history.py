"""
repositories/chat_history.py — conversation messages in DynamoDB.

Table ``chat-conversations-store-<stage>``
  PK ``conversation_id`` · SK ``message_id`` (``MSG-<yyyymmddHHMMSSffffff>``, sorts chronologically)
  GSI ``UserIdIndex`` (``user_id`` + ``timestamp``, for ad-hoc per-user queries) · TTL ``ttl`` (90 days)
"""

from __future__ import annotations

import uuid
from datetime import datetime

from boto3.dynamodb.conditions import Key

from core.config import TIMEZONE, get_settings
from repositories.dynamodb import query_all, table

TTL_DAYS = 90


def _table():
    return table(get_settings().chat_table)


class ChatHistory:
    def __init__(
        self,
        conversation_id: str,
        user_id: str | None = None,
        agent_id: str | None = None,
        source: str | None = None,
    ):
        self.conversation_id = conversation_id
        # Explicit values win; otherwise reuse what the conversation was started with.
        meta = self._load_metadata() if not (user_id and agent_id and source) else {}
        self.user_id = user_id or meta.get("user_id", "unknown")
        self.agent_id = agent_id or meta.get("agent_id", "unknown")
        self.source = source or meta.get("source", "unknown")

    def _load_metadata(self) -> dict:
        """Fetch the latest item of this conversation to recover user/agent/source."""
        try:
            resp = _table().query(
                KeyConditionExpression=Key("conversation_id").eq(self.conversation_id),
                ScanIndexForward=False,
                Limit=1,
            )
            items = resp.get("Items", [])
            return items[0] if items else {}
        except Exception as e:  # noqa: BLE001 — history is best-effort
            print(f"[ChatHistory] Error loading metadata: {e}")
            return {}

    @staticmethod
    def new_conversation_id() -> str:
        return f"CONV-{uuid.uuid4().hex[:12].upper()}"

    def append(self, role: str, message: str) -> None:
        """Persist one message."""
        now = datetime.now(TIMEZONE)
        _table().put_item(
            Item={
                "conversation_id": self.conversation_id,
                "message_id": f"MSG-{now.strftime('%Y%m%d%H%M%S%f')}",
                "timestamp": now.strftime("%Y-%m-%dT%H:%M:%S"),
                "role": role,
                "user_id": self.user_id,
                "agent_id": self.agent_id,
                "source": self.source,
                "message": message,
                "ttl": int(now.timestamp()) + TTL_DAYS * 86_400,
            }
        )

    def get_window(self, limit: int = 10) -> list[dict]:
        """Return the ``limit`` most recent messages, oldest → newest (LLM input format)."""
        try:
            resp = _table().query(
                KeyConditionExpression=Key("conversation_id").eq(self.conversation_id)
                & Key("message_id").begins_with("MSG-"),
                ScanIndexForward=False,
                Limit=limit,
                ProjectionExpression="#r, message",
                ExpressionAttributeNames={"#r": "role"},  # 'role' is a reserved word
            )
            items = resp.get("Items", [])
            return [{"role": i["role"], "content": i["message"]} for i in reversed(items)]
        except Exception as e:  # noqa: BLE001
            print(f"[ChatHistory] Error loading window: {e}")
            return []

    def get_all_messages(self, limit: int = 200) -> list[dict]:
        """
        Return the ``limit`` most recent messages, oldest first (input for insight detection).

        Reads newest-first so long conversations are analysed on their latest
        messages, then reverses into chronological order. Control records such as
        ``#SETTINGS`` are excluded by the ``MSG-`` key prefix.
        """
        items = query_all(
            _table(),
            KeyConditionExpression=Key("conversation_id").eq(self.conversation_id)
            & Key("message_id").begins_with("MSG-"),
            ScanIndexForward=False,
            Limit=limit,
            max_items=limit,
        )
        return list(reversed(items))
