"""
repositories/bot_settings.py — per-conversation bot on/off switch.

The flag is stored in two places:

* a control item ``{conversation_id, message_id: "#SETTINGS"}`` in the chat-history
  table — read by the LINE / Meta webhooks, keyed by the channel's native user id;
* the ``bot_enabled`` attribute of the conversation's CRM insight item — read by
  the dashboard.

All writers go through :func:`set_bot_enabled` so the two copies never drift.
"""

from __future__ import annotations

from core.config import get_settings
from repositories.dynamodb import table

SETTINGS_MESSAGE_ID = "#SETTINGS"


def is_bot_enabled(conversation_id: str) -> bool:
    """Return ``False`` only when an admin (or a handoff) explicitly disabled the bot."""
    item = (
        table(get_settings().chat_table)
        .get_item(Key={"conversation_id": conversation_id, "message_id": SETTINGS_MESSAGE_ID})
        .get("Item", {})
    )
    return bool(item.get("bot_enabled", True))


def set_bot_enabled(conversation_id: str, enabled: bool, *, handoff: bool = False) -> None:
    """
    Enable or disable the bot for one conversation.

    ``handoff=True`` additionally flags the conversation as waiting for a human
    (``is_agent_ghosting``), which the dashboard surfaces as "needs follow-up".
    """
    settings = get_settings()

    update = "SET bot_enabled = :v"
    values: dict = {":v": bool(enabled)}
    if handoff:
        update += ", is_agent_ghosting = :t"
        values[":t"] = True

    table(settings.insight_conv_table).update_item(
        Key={"conversation_id": conversation_id},
        UpdateExpression=update,
        ExpressionAttributeValues=values,
    )
    table(settings.chat_table).update_item(
        Key={"conversation_id": conversation_id, "message_id": SETTINGS_MESSAGE_ID},
        UpdateExpression="SET bot_enabled = :v",
        ExpressionAttributeValues={":v": bool(enabled)},
    )
